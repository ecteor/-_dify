# -*- coding: utf-8 -*-
import os
import time
import hashlib
import sqlite3
import logging
import re
from datetime import datetime
from urllib.parse import urlparse

# 第三方库
from duckduckgo_search import DDGS
from newspaper import Article, Config
from dotenv import load_dotenv

load_dotenv()

# ================= 配置 =================
OUTPUT_DIR = "accident_reports_md"
DB_PATH = "crawl_history.db"

# 搜索关键词组合 (利用 site:gov.cn 锁定政府网站)
SEARCH_KEYWORDS = [
    '事故调查报告 site:gov.cn filetype:html',  # 只要网页版
    '事故通报 "直接原因" site:gov.cn',
    '应急管理局 "事故调查报告" 2025',       # 搜当年的
    '化工爆炸 事故调查 site:gov.cn',
    '建筑坍塌 事故调查 site:gov.cn'
]

# 必须包含的关键词 (语义过滤)
REQUIRED_KEYWORDS = ["事故", "调查", "原因", "责任"]

# 排除的关键词 (垃圾过滤)
EXCLUDE_KEYWORDS = ["招标", "采购", "培训", "演练", "会议通知"]

# 日志配置
logging.basicConfig(level=logging.INFO, format='%(asctime)s - [SCOUT] - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class IntelligentScout:
    def __init__(self):
        self._init_db()
        if not os.path.exists(OUTPUT_DIR): os.makedirs(OUTPUT_DIR)

    def _init_db(self):
        with sqlite3.connect(DB_PATH) as conn:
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
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT 1 FROM visited_urls WHERE url_hash = ?", (url_hash,))
            return cursor.fetchone() is not None

    def mark_crawled(self, url):
        url_hash = hashlib.md5(url.encode('utf-8')).hexdigest()
        try:
            with sqlite3.connect(DB_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT OR IGNORE INTO visited_urls (url_hash, url) VALUES (?, ?)", (url_hash, url))
                conn.commit()
        except: pass

    def verify_content(self, text):
        """简单语义校验：确保是事故报告，而不是招标公告"""
        if len(text) < 200: return False # 太短
        
        # 必须包含核心词
        hit_count = sum(1 for k in REQUIRED_KEYWORDS if k in text)
        if hit_count < 2: return False 
        
        # 不能包含排除词
        for ex in EXCLUDE_KEYWORDS:
            if ex in text: return False
            
        return True

    def fetch_and_parse(self, url):
        """使用 newspaper3k 进行通用解析"""
        logger.info(f"🕵️ 正在侦察: {url}")
        
        try:
            # 配置 newspaper
            config = Config()
            config.browser_user_agent = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
            config.request_timeout = 20
            
            article = Article(url, config=config)
            article.download()
            article.parse()
            
            # 校验内容
            if not self.verify_content(article.text):
                logger.warning("   -> 内容校验不通过 (可能是无关信息)")
                return False

            # 提取日期 (如果提取不到，用今天)
            pub_date = article.publish_date
            date_str = pub_date.strftime('%Y-%m-%d') if pub_date else datetime.now().strftime('%Y-%m-%d')
            
            # 保存
            title_clean = re.sub(r'[\\/*?:\"<>|]', '', article.title)[:80]
            filename = f"{date_str}_{title_clean}.md"
            filepath = os.path.join(OUTPUT_DIR, filename)
            
            content = f"# {article.title}\n\n"
            content += f"- **来源**: {url}\n"
            content += f"- **自动发现时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            content += f"- **检测摘要**: {article.meta_description}\n"
            content += "---\n\n"
            content += article.text
            
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(content)
                
            self.mark_crawled(url)
            logger.info(f"   ✅ 捕获成功: {filename}")
            return True

        except Exception as e:
            logger.error(f"   ❌ 解析失败: {e}")
            return False

    def run(self):
        logger.info("=== 启动全网智能侦察兵 ===")
        total_new = 0
        
        with DDGS() as ddgs:
            for keyword in SEARCH_KEYWORDS:
                logger.info(f"🔎 正在搜索关键词: [{keyword}]")
                try:
                    # 搜索前 10 条结果 (region='cn-zh' 限制中国区)
                    results = ddgs.text(keyword, region='cn-zh', max_results=10)
                    
                    for r in results:
                        url = r['href']
                        title = r['title']
                        
                        if self.is_crawled(url):
                            continue # 已处理过
                            
                        logger.info(f"发现潜在目标: {title}")
                        if self.fetch_and_parse(url):
                            total_new += 1
                            time.sleep(2) # 礼貌间隔
                            
                except Exception as e:
                    logger.error(f"搜索引擎连接错误: {e}")
                    time.sleep(5)

        logger.info(f"=== 侦察结束，共捕获 {total_new} 份新情报 ===")

if __name__ == "__main__":
    scout = IntelligentScout()
    scout.run()