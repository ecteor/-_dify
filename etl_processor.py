# -*- coding: utf-8 -*-
import os
import re
import json
import yaml
import io
import logging
import requests
from typing import Dict, Tuple

import pdfplumber

# ================= OCR 配置调整 =================
#由于 Python 3.13 与 PaddleOCR 暂不兼容，我们直接注释掉导入代码
# 这样 VS Code 就不会报 "ImportError" 的红线了
# try:
#     from paddleocr import PaddleOCR
#     HAS_OCR = True
# except ImportError:
#     HAS_OCR = False

# 强制设置为 False，关闭 OCR 功能
HAS_OCR = False
# ===============================================

# ================= 配置 =================
INPUT_DIR = "accident_reports_md"
OUTPUT_DIR = "processed_knowledge_base"
MIN_TEXT_LENGTH = 100 

logging.basicConfig(level=logging.INFO, format='%(asctime)s - [ETL] - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class ReportETLProcessor:
    def __init__(self):
        if not os.path.exists(OUTPUT_DIR): os.makedirs(OUTPUT_DIR)
        self.ocr_engine = None

    def _get_ocr_engine(self):
        # 即使这里代码保留，因为 HAS_OCR 是 False，永远不会执行到 PaddleOCR 调用
        if self.ocr_engine is None and HAS_OCR:
            # self.ocr_engine = PaddleOCR(use_angle_cls=True, lang="ch", show_log=False)
            pass
        return self.ocr_engine

    def normalize_structure(self, text):
        """
        【核心修复】结构化重整
        将中文公文的 "一、"、"（一）" 等转换为 Markdown 标题，辅助 Dify 进行语义切分。
        """
        lines = text.split('\n')
        new_lines = []
        
        # 常见的一级标题模式： "一、事故基本情况"
        p1 = re.compile(r'^\s*[一二三四五六七八九十]+、(.+)')
        # 常见的二级标题模式： "（一）直接原因"
        p2 = re.compile(r'^\s*[（(][一二三四五六七八九十]+[）)](.+)')
        # 常见的数字标题： "1. 事故经过"
        p3 = re.compile(r'^\s*\d+\.\s*(.+)')

        for line in lines:
            stripped = line.strip()
            if not stripped:
                new_lines.append("")
                continue

            # 匹配一级标题 -> ## 标题
            m1 = p1.match(stripped)
            if m1:
                new_lines.append(f"\n\n## {m1.group(0)}\n") # 增加换行符明确分段
                continue
            
            # 匹配二级标题 -> ### 标题
            m2 = p2.match(stripped)
            if m2:
                new_lines.append(f"\n### {m2.group(0)}\n")
                continue

            # 匹配数字标题 -> ### 标题
            m3 = p3.match(stripped)
            # 排除掉简单的数字列表，只转换看起来像标题的（长度小于30）
            if m3 and len(stripped) < 30:
                new_lines.append(f"\n### {stripped}\n")
                continue
            
            new_lines.append(line)

        return "\n".join(new_lines)

    def extract_pdf_content(self, pdf_bytes) -> Tuple[str, str]:
        text_buffer = []
        tables_markdown = []
        try:
            with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
                for i, page in enumerate(pdf.pages):
                    page_text = page.extract_text()
                    if page_text: text_buffer.append(page_text)
                    
                    tables = page.extract_tables()
                    for table in tables:
                        if not table: continue
                        cleaned = [[(cell.replace('\n', ' ') if cell else "") for cell in row] for row in table]
                        if len(cleaned) > 0:
                            header = cleaned[0]
                            # 表格前加特殊标识，防止被切碎
                            md_table = f"\n\n**[表格数据-第{i+1}页]**\n| " + " | ".join(header) + " |\n| " + " | ".join(["---"]*len(header)) + " |\n"
                            for row in cleaned[1:]:
                                md_table += "| " + " | ".join(row) + " |\n"
                            tables_markdown.append(md_table)
            return "\n\n".join(text_buffer), "\n".join(tables_markdown)
        except Exception as e:
            logger.error(f"PDF解析失败: {e}")
            return "", ""

    def process_single_file(self, filename):
        file_path = os.path.join(INPUT_DIR, filename)
        with open(file_path, 'r', encoding='utf-8') as f:
            raw_content = f.read()

        # 1. 提取元数据
        metadata = {"title": filename.replace(".md", ""), "processed": True}
        
        # 2. 附件深度提取
        pdf_text = ""
        pdf_tables = ""
        attachment_match = re.search(r'\*\*附件地址\*\*:\s*(https?://\S+)', raw_content)
        
        if attachment_match:
            pdf_url = attachment_match.group(1)
            # 简单判断是否是常见附件类型
            if pdf_url and any(x in pdf_url.lower() for x in ['.pdf', '.doc', 'post_']): 
                try:
                    logger.info(f"下载附件: {pdf_url}")
                    resp = requests.get(pdf_url, timeout=30, verify=False)
                    if resp.status_code == 200:
                        # 这里如果是 PDF 就解析，如果是其他暂略
                        if pdf_url.lower().endswith('.pdf') or b'%PDF' in resp.content[:10]:
                            pdf_text, pdf_tables = self.extract_pdf_content(resp.content)
                except Exception as e:
                    logger.warning(f"附件下载失败: {e}")

        # 3. 组装内容
        # 如果 PDF 提取出了大量文字，优先使用 PDF 文字（通常比网页摘要全）
        source_text = raw_content
        if len(pdf_text) > len(raw_content):
             # 附件内容更全，用附件内容，保留原文件头部的链接信息
             header_info = raw_content.split('---')[-1].split('\n\n')[0] # 简单截取头部信息
             source_text = header_info + "\n\n" + pdf_text

        # 4. 【关键步骤】结构化重整
        structured_text = self.normalize_structure(source_text)

        # 5. 拼接表格
        if pdf_tables:
            structured_text += "\n\n## 📊 关键数据表\n" + pdf_tables

        # 6. 生成 Front Matter
        front_matter = yaml.dump(metadata, allow_unicode=True, sort_keys=False)
        new_content = f"---\n{front_matter}---\n\n{structured_text}"
        
        with open(os.path.join(OUTPUT_DIR, filename), 'w', encoding='utf-8') as f:
            f.write(new_content)
        logger.info(f"清洗并重整结构: {filename}")

    def run(self):
        logger.info("开始结构化 ETL...")
        if not os.path.exists(INPUT_DIR): return
        files = [f for f in os.listdir(INPUT_DIR) if f.endswith('.md')]
        for f in files: self.process_single_file(f)
        logger.info("ETL 完成")

if __name__ == "__main__":
    processor = ReportETLProcessor()
    processor.run()