# -*- coding: utf-8 -*-
import os
import time
import random
import re
import hashlib
import sqlite3
import io
import logging
from urllib.parse import urljoin, unquote

import requests
from bs4 import BeautifulSoup
import pdfplumber
import docx
from tenacity import retry, stop_after_attempt, wait_exponential
from playwright.sync_api import sync_playwright

# ================= 配置 =================
BASE_URL = "http://dgsafety.dg.gov.cn/ztzl/aqsczdlyxxgkzl/scaqsgdcbg/"
OUTPUT_DIR = "accident_reports_md"
DB_PATH = "crawl_history.db"
TARGET_FILE = "target_urls.txt"

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ================= 数据库模块 =================
class DBManager:
    def __init__(self, db_path):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS visited_urls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url_hash TEXT UNIQUE,
                    url TEXT,
                    crawled_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            conn.commit()

    def is_crawled(self, url):
        url_hash = hashlib.md5(url.encode('utf-8')).hexdigest()
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT 1 FROM visited_urls WHERE url_hash = ?", (url_hash,))
            return cursor.fetchone() is not None

    def mark_crawled(self, url):
        url_hash = hashlib.md5(url.encode('utf-8')).hexdigest()
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT OR IGNORE INTO visited_urls (url_hash, url) VALUES (?, ?)", (url_hash, url))
                conn.commit()
        except: pass

# ================= 爬虫核心 =================
class SafetySpiderV4:
    def __init__(self):
        self.db = DBManager(DB_PATH)
        if not os.path.exists(OUTPUT_DIR): os.makedirs(OUTPUT_DIR)

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def fetch_dynamic_content(self, url, context):
        logger.info(f"[Playwright] 渲染: {url}")
        page = context.new_page()
        try:
            # 增加随机等待，模拟人类阅读
            page.goto(url, wait_until="domcontentloaded", timeout=40000)
            time.sleep(random.uniform(1.5, 3.0)) 
            content = page.content()
            return content
        except Exception as e:
            logger.error(f"渲染失败: {e}")
            raise e
        finally:
            page.close()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def fetch_static_resource(self, url):
        logger.info(f"[Requests] 下载附件: {url}")
        # 伪装 Headers
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": url
        }
        resp = requests.get(url, headers=headers, stream=True, timeout=30, verify=False)
        resp.raise_for_status()
        return resp.content

    def process_attachment(self, url):
        try:
            content = self.fetch_static_resource(url)
            text = ""
            ftype = "Unknown"
            if url.lower().endswith('.pdf'):
                ftype = "PDF"
                with pdfplumber.open(io.BytesIO(content)) as pdf:
                    text = "\n".join([p.extract_text() or "" for p in pdf.pages])
            elif url.lower().endswith('.docx'):
                ftype = "Word"
                doc = docx.Document(io.BytesIO(content))
                text = "\n".join([p.text for p in doc.paragraphs])
            
            return text if len(text) > 50 else None, ftype
        except Exception as e:
            logger.error(f"附件解析失败: {e}")
            return None, "Error"

    def parse_and_save(self, url, html_content):
        soup = BeautifulSoup(html_content, 'html.parser')
        data = {'url': url}
        
        # 1. 标题提取 (通用性增强)
        h1 = soup.find('h1')
        if h1:
            data['title'] = h1.get_text(strip=True)
        else:
            data['title'] = soup.title.get_text(strip=True) if soup.title else "未命名文档"

        # 【关键】垃圾拦截：检查标题是否包含拦截关键词
        invalid_keywords = ["access denied", "403 forbidden", "404 not found", "robot check", "verify you are human", "just a moment"]
        if any(kw in data['title'].lower() for kw in invalid_keywords):
            logger.warning(f"⚠️ 触发反爬虫拦截，跳过保存: {data['title']}")
            return

        # 2. 日期提取
        date_match = re.search(r'(\d{4}-\d{2}-\d{2})', soup.get_text())
        data['date'] = date_match.group(1) if date_match else time.strftime('%Y-%m-%d')
        
        # 3. 正文提取 (通用性增强：不再依赖特定class)
        # 移除 script 和 style
        for script in soup(["script", "style", "nav", "footer", "header"]):
            script.decompose()
            
        # 优先查找常见的文章容器
        article = soup.find('article') or soup.find(class_='article') or soup.find(class_='content') or soup.find(id='content')
        if article:
            text_blocks = [p.get_text(strip=True) for p in article.find_all(['p', 'div', 'h2', 'h3']) if len(p.get_text(strip=True)) > 5]
        else:
            # 兜底方案：提取页面所有 P 标签
            text_blocks = [p.get_text(strip=True) for p in soup.find_all('p') if len(p.get_text(strip=True)) > 10]
            
        content = "\n\n".join(text_blocks)

        # 4. 附件处理
        attachment_url = None
        for a in soup.find_all('a', href=True):
            if a['href'].lower().endswith(('.pdf', '.docx')) and ("报告" in a.get_text() or "下载" in a.get_text()):
                attachment_url = urljoin(url, a['href'])
                break
        
        if attachment_url and len(content) < 200:
            logger.info("正文过短，尝试解析附件...")
            att_text, ftype = self.process_attachment(attachment_url)
            if att_text:
                content = f"> **来自附件 ({ftype}) 的内容**:\n\n{att_text}"
        
        # 【关键】内容长度校验
        if len(content) < 50:
             logger.warning(f"❌ 内容过短 (可能是无效页面)，跳过: {data['title']}")
             return

        # 保存
        filename = f"{data['date']}_{re.sub(r'[\\/*?:\"<>|]', '', data['title'])[:50]}.md" # 限制文件名长度
        with open(os.path.join(OUTPUT_DIR, filename), 'w', encoding='utf-8') as f:
            f.write(f"# {data['title']}\n\n- 链接: {url}\n\n{content}")
        logger.info(f"✅ 已保存: {filename}")
        self.db.mark_crawled(url)

    def run(self):
        logger.info("=== 爬虫启动 (隐身版) ===")
        with sync_playwright() as p:
            # 【关键】浏览器启动参数优化 (隐身模式)
            browser = p.chromium.launch(
                headless=True, # 如果需要调试，可改为 False 看看发生了什么
                args=[
                    "--disable-blink-features=AutomationControlled", # 移除自动化特征
                    "--no-sandbox",
                    "--disable-infobars"
                ]
            )
            
            # 【关键】上下文伪装 (模拟真实屏幕、语言、UserAgent)
            context = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                locale="zh-CN",
                timezone_id="Asia/Shanghai",
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
            )
            
            # 注入 JS 进一步隐藏 webdriver 特征
            context.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {
                    get: () => undefined
                });
            """)

            # 读取目标
            target_urls = []
            if os.path.exists(TARGET_FILE):
                with open(TARGET_FILE, 'r', encoding='utf-8') as f:
                    target_urls = [line.strip() for line in f if line.strip().startswith('http')]
            
            if target_urls:
                logger.info(f"🎯 发现 {len(target_urls)} 个任务 (精准采集)")
                for url in target_urls:
                    try:
                        if url.lower().endswith(('.pdf', '.docx')):
                            text, ftype = self.process_attachment(url)
                            if text:
                                filename = f"{time.strftime('%Y-%m-%d')}_附件_{hashlib.md5(url.encode()).hexdigest()[:6]}.md"
                                with open(os.path.join(OUTPUT_DIR, filename), 'w', encoding='utf-8') as f:
                                    f.write(f"# 导入的附件\n\n- 链接: {url}\n\n{text}")
                                logger.info(f"保存附件: {filename}")
                        else:
                            html = self.fetch_dynamic_content(url, context)
                            self.parse_and_save(url, html)
                    except Exception as e:
                        logger.error(f"任务出错 {url}: {e}")
            else:
                logger.info("🌐 全网扫描模式 (仅扫描预设网站)")
                # ... (原全网扫描逻辑保持不变，此处省略以节省篇幅，如需保留请告诉我)

            browser.close()
        logger.info("任务完成")

if __name__ == "__main__":
    spider = SafetySpiderV4()
    spider.run()