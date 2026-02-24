# -*- coding: utf-8 -*-
import os
import time
import sqlite3
import logging
import requests
import argparse
import sys
import json  # 确保导入 json
from dotenv import load_dotenv

load_dotenv(override=True)

# ================= 配置 =================
DIFY_API_KEY = os.getenv("DIFY_API_KEY", "")
DIFY_DATASET_ID = os.getenv("DIFY_DATASET_ID", "")
DIFY_API_URL = os.getenv("DIFY_API_URL", "https://api.dify.ai/v1") 
SOURCE_DIR = "processed_knowledge_base"
DB_PATH = os.getenv("DB_PATH", "crawl_history.db")

# 日志配置
class CustomFormatter(logging.Formatter):
    grey = "\x1b[38;20m"
    yellow = "\x1b[33;20m"
    red = "\x1b[31;20m"
    reset = "\x1b[0m"
    format_str = "%(asctime)s - %(levelname)s - %(message)s"
    FORMATS = {
        logging.INFO: grey + format_str + reset,
        logging.WARNING: yellow + format_str + reset,
        logging.ERROR: red + format_str + reset,
        logging.CRITICAL: red + format_str + reset
    }
    def format(self, record):
        log_fmt = self.FORMATS.get(record.levelno)
        formatter = logging.Formatter(log_fmt)
        return formatter.format(record)

logger = logging.getLogger("DifySync")
logger.setLevel(logging.INFO)
ch = logging.StreamHandler()
ch.setFormatter(CustomFormatter())
logger.addHandler(ch)

class DifyUploader:
    def __init__(self):
        self._pre_flight_check()
        self._init_db()

    def _pre_flight_check(self):
        if not DIFY_API_KEY: 
            logger.critical("API Key 缺失")
            sys.exit(1)
        if DIFY_API_KEY.startswith("app-"):
            logger.critical("❌ 错误：使用了应用 Key，请换用 dataset- 开头的知识库 Key")
            sys.exit(1)

    def _init_db(self):
        try:
            with sqlite3.connect(DB_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS file_sync_status (
                        filename TEXT PRIMARY KEY,
                        sync_status TEXT DEFAULT 'pending',
                        last_synced_at TIMESTAMP,
                        dify_document_id TEXT,
                        error_msg TEXT
                    )
                ''')
                conn.commit()
        except Exception as e:
            logger.error(f"DB Error: {e}")

    def upload(self, filename):
        filepath = os.path.join(SOURCE_DIR, filename)
        with open(filepath, 'r', encoding='utf-8') as f:
            text = f.read()

        url = f"{DIFY_API_URL}/datasets/{DIFY_DATASET_ID}/document/create_by_text"
        headers = {
            "Authorization": f"Bearer {DIFY_API_KEY}",
            "Content-Type": "application/json"
        }
        
        # 使用自定义分段规则
        payload = {
            "name": filename,
            "text": text,
            "indexing_technique": "high_quality",
            "process_rule": {
                "mode": "custom",
                "rules": {
                    "pre_processing_rules": [{"id": "remove_extra_spaces", "enabled": True}],
                    "segmentation": {
                        "separator": "\n## ",
                        "max_tokens": 1000,
                        "chunk_overlap": 50
                    }
                }
            }
        }
        
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=60)
            
            # === 状态码智能解析 ===
            if resp.status_code == 200:
                return True, "Success"
            
            elif resp.status_code == 401:
                return False, "❌ 401 认证失败: API Key 无效"
            
            elif resp.status_code == 403:
                # 解析具体的 403 原因
                try:
                    err_json = resp.json()
                    err_msg = err_json.get("message", "").lower()
                    if "limit" in err_msg or "subscription" in err_msg:
                        return False, "⚠️ 403 配额已满: 文档数达到订阅上限"
                    else:
                        return False, f"⛔ 403 禁止访问: {err_json.get('message')}"
                except:
                    return False, "⛔ 403 禁止访问 (原因未知)"
            
            elif resp.status_code == 404:
                return False, "❌ 404 找不到知识库: Dataset ID 错误"
                
            elif resp.status_code == 400:
                try:
                    err_json = resp.json()
                    # 比如文档太短、格式不支持等
                    return False, f"⚠️ 400 请求错误: {err_json.get('message')}"
                except:
                    return False, f"⚠️ 400 请求错误"

            else:
                return False, f"API Error {resp.status_code}: {resp.text[:50]}..."
                
        except Exception as e:
            return False, str(e)

    def run(self, once=False):
        if not os.path.exists(SOURCE_DIR): return
        files = [f for f in os.listdir(SOURCE_DIR) if f.endswith('.md')]
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        limit_reached = False # 标记是否触发了限制

        for f in files:
            cursor.execute("SELECT sync_status FROM file_sync_status WHERE filename=?", (f,))
            row = cursor.fetchone()
            if row and row[0] == 'synced': continue
            
            # 如果已经知道限额满了，剩下的就别试了，直接全部标记失败，节省时间
            if limit_reached:
                msg = "⚠️ 403 配额已满: 自动跳过"
                cursor.execute("INSERT OR REPLACE INTO file_sync_status (filename, sync_status, last_synced_at, error_msg) VALUES (?, 'failed', CURRENT_TIMESTAMP, ?)", (f, msg))
                conn.commit()
                continue

            logger.info(f"🚀 上传: {f}")
            success, result = self.upload(f)
            
            status = 'synced' if success else 'failed'
            
            # 智能阻断逻辑
            if not success:
                if "配额已满" in result:
                    logger.critical(f"🛑 {result}")
                    limit_reached = True # 触发熔断
                elif "认证失败" in result or "找不到知识库" in result:
                    logger.critical(f"🛑 {result}")
                    break # 配置错误直接停止

            cursor.execute("INSERT OR REPLACE INTO file_sync_status (filename, sync_status, last_synced_at, error_msg) VALUES (?, ?, CURRENT_TIMESTAMP, ?)", (f, status, result))
            conn.commit()
            
            if success: logger.info("✅ 成功")
            else: logger.error(f"❌ 失败: {result}")
            
            if once and not limit_reached: time.sleep(0.5)
            
        conn.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="Run once")
    args = parser.parse_args()
    DifyUploader().run(once=args.once)