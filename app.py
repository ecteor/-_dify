# -*- coding: utf-8 -*-
import streamlit as st
import pandas as pd
import subprocess
import os
import time
import sqlite3
import re
import docx
import sys
import shutil
from dotenv import load_dotenv, set_key

# ================= 1. 页面基础配置 =================
st.set_page_config(
    page_title="SafeIntel | 安全生产情报中心",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded"
)

ENV_PATH = ".env"
if not os.path.exists(ENV_PATH): open(ENV_PATH, 'w').close()
# 强制重载环境变量，确保读取最新修改
load_dotenv(ENV_PATH, override=True) 

# ================= 2. 数据库与环境初始化 =================
def init_db_tables():
    """初始化数据库表结构，确保应用启动时不报错"""
    db_path = os.getenv("DB_PATH", "crawl_history.db")
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        # 爬虫记录表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS visited_urls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url_hash TEXT UNIQUE,
                url TEXT,
                crawled_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # 同步状态表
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
        conn.close()
    except Exception as e:
        st.error(f"数据库初始化失败: {e}")

# 启动时立即检查
init_db_tables()

# ================= 3. 核心工具函数 =================
def clear_all_local_data():
    """一键清空本地数据（用于重置环境）"""
    success = True
    status_msg = []
    
    # 1. 删除数据库
    db_path = os.getenv("DB_PATH", "crawl_history.db")
    if os.path.exists(db_path):
        try:
            os.remove(db_path)
            status_msg.append("✅ 数据库记录已清除")
        except: success = False
    
    # 2. 清空数据文件夹
    for d in ["accident_reports_md", "processed_knowledge_base"]:
        if os.path.exists(d):
            try:
                shutil.rmtree(d)
                os.makedirs(d)
                status_msg.append(f"✅ 目录 {d} 已清空")
            except: success = False
        else: os.makedirs(d)

    # 3. 删除任务文件
    if os.path.exists("target_urls.txt"): os.remove("target_urls.txt")
    
    # 4. 重建表结构
    init_db_tables()
    return success, "\n".join(status_msg)

def run_script(script_name, args=[]):
    """运行外部脚本，并实时显示日志"""
    if not os.path.exists(script_name):
        st.error(f"❌ 找不到脚本: {script_name}")
        return

    # 使用 sys.executable 确保使用当前虚拟环境的 Python
    cmd = [sys.executable, script_name] + args
    
    # 设置环境变量，强制 Python 子进程输出 UTF-8，防止 Windows 中文乱码
    my_env = os.environ.copy()
    my_env["PYTHONIOENCODING"] = "utf-8"

    log_container = st.empty()
    logs = []
    
    try:
        process = subprocess.Popen(
            cmd, 
            stdout=subprocess.PIPE, 
            stderr=subprocess.STDOUT,
            text=True, 
            bufsize=1, 
            encoding='utf-8', 
            errors='replace', # 关键：遇到无法解码的字符用 ? 代替，防止崩溃
            env=my_env
        )
        
        while True:
            line = process.stdout.readline()
            if not line and process.poll() is not None: break
            if line:
                logs.append(line.strip())
                # 只显示最后 15 行日志，避免页面过长
                log_container.code("\n".join(logs[-15:]), language="bash")
        
        if process.returncode == 0:
            st.success(f"✅ 执行完毕！")
            time.sleep(1)
            st.rerun()
        else:
            st.error("执行出错，请检查上方日志。")
    except Exception as e:
        st.error(f"启动失败: {e}")

def extract_urls(file_obj):
    """从上传的文件中提取链接"""
    content = ""
    try:
        if file_obj.name.endswith('.docx'):
            doc = docx.Document(file_obj)
            content = "\n".join([p.text for p in doc.paragraphs])
        else:
            content = file_obj.getvalue().decode('utf-8', errors='ignore')
    except: return []
    return list(set(re.findall(r'(https?://[^\s,;"\'\u4e00-\u9fa5]+)', content)))

# ================= 4. 侧边栏 (集成所有设置) =================
with st.sidebar:
    st.title("⚙️ 控制台设置")
    
    # --- 服务器切换 (支持本地化部署) ---
    st.subheader("🌐 服务器 API 地址")
    default_url = "https://api.dify.ai/v1"
    current_url = os.getenv("DIFY_API_URL", default_url)
    
    dify_url = st.text_input("API Base URL", value=current_url, help="云端填 https://api.dify.ai/v1，本地通常填 http://localhost/v1")
    
    col_u1, col_u2 = st.columns(2)
    if col_u1.button("☁️ 设为云端"):
        set_key(ENV_PATH, "DIFY_API_URL", "https://api.dify.ai/v1")
        st.toast("已切换至云端", icon="☁️")
        time.sleep(0.5)
        st.rerun()
        
    if col_u2.button("🏠 设为本地"):
        set_key(ENV_PATH, "DIFY_API_URL", "http://localhost/v1")
        st.toast("已切换至本地", icon="🏠")
        time.sleep(0.5)
        st.rerun()

    if dify_url != current_url:
        set_key(ENV_PATH, "DIFY_API_URL", dify_url)
        st.success("地址已保存")

    st.divider()

    # --- 凭证设置 ---
    st.subheader("🔑 知识库凭证")
    current_key = os.getenv("DIFY_API_KEY", "")
    dify_key = st.text_input("API Key", value=current_key, type="password", help="必须以 dataset- 开头")
    
    if dify_key != current_key:
        if dify_key.startswith("app-"): 
            st.error("❌ 错误：这是应用Key，请使用知识库Key")
        else:
            set_key(ENV_PATH, "DIFY_API_KEY", dify_key)
            st.success("已更新")

    current_id = os.getenv("DIFY_DATASET_ID", "")
    dify_id = st.text_input("Dataset ID (UUID)", value=current_id)
    if dify_id != current_id: set_key(ENV_PATH, "DIFY_DATASET_ID", dify_id)

    st.divider()
    
    # --- 自动化监控 ---
    st.subheader("🤖 自动化监控")
    log_file = "auto_run.log"
    if os.path.exists(log_file):
        mtime = os.path.getmtime(log_file)
        last_run = time.strftime('%m-%d %H:%M', time.localtime(mtime))
        st.caption(f"上次自动运行: {last_run}")
        with st.expander("查看后台日志"):
            try:
                with open(log_file, "r", encoding="utf-8") as f:
                    f.seek(0, 2)
                    size = f.tell()
                    f.seek(max(size - 5000, 0)) # 只读最后5000字符
                    content = f.read()
                    st.code(content, language="text")
            except: st.error("日志读取失败")
    else:
        st.caption("暂无自动运行记录")

    st.divider()

    # --- 数据维护 ---
    st.subheader("🗑️ 数据维护")
    if st.button("🚨 清空所有本地数据", type="primary", use_container_width=True):
        is_ok, msg = clear_all_local_data()
        if is_ok:
            st.toast("环境已重置", icon="✨")
            time.sleep(1)
            st.rerun()

# ================= 5. 主界面内容 =================
st.title("🛡️ SafeIntel 全链路情报中心")
st.markdown("---")

tab1, tab2, tab3 = st.tabs(["1️⃣ 数据采集 (Crawler)", "2️⃣ 数据清洗 (ETL)", "3️⃣ 知识库同步 (Sync)"])

# === Tab 1: 采集 ===
with tab1:
    col1, col2 = st.columns([1, 2])
    with col1:
        st.subheader("任务控制")
        uploaded_file = st.file_uploader("📂 导入任务文件 (Word/Txt)", type=['docx', 'txt'])
        
        if uploaded_file:
            urls = extract_urls(uploaded_file)
            st.success(f"已提取 {len(urls)} 个链接")
            if st.button("💾 保存为采集目标"):
                with open("target_urls.txt", "w", encoding='utf-8') as f:
                    f.write("\n".join(urls))
                st.toast("目标已保存", icon="🎯")
        
        mode = "精准采集" if os.path.exists("target_urls.txt") else "全网扫描"
        st.write(f"当前模式：**{mode}**")
        
        if st.button(f"🚀 启动爬虫", type="primary", use_container_width=True):
            run_script("dongguan_safety_spider_v4.py")
            
    with col2:
        st.subheader("实时运行日志")
        st.code("等待任务启动...\n(点击左侧按钮开始)", language="bash")

# === Tab 2: 清洗 ===
with tab2:
    col1, col2 = st.columns([1, 2])
    with col1:
        st.subheader("清洗控制")
        st.info("将原始数据转换为结构化 Markdown，提取表格与元数据。")
        if st.button("🧹 执行 ETL 清洗", type="primary", use_container_width=True):
            run_script("etl_processor.py")
    with col2:
        st.subheader("清洗结果概览")
        if os.path.exists("processed_knowledge_base"):
            files = [f for f in os.listdir("processed_knowledge_base") if f.endswith('.md')]
            st.metric("清洗后文档数", len(files))
        else:
            st.info("暂无清洗数据")

# === Tab 3: 同步 (智能告警版) ===
with tab3:
    col1, col2 = st.columns([1, 2])
    with col1:
        st.subheader("同步控制")
        
        # 显示当前连接
        current_api_url = os.getenv("DIFY_API_URL", "https://api.dify.ai/v1")
        if "api.dify.ai" in current_api_url:
            st.info(f"📡 当前连接：**Dify 云端版**")
        elif "localhost" in current_api_url or "127.0.0.1" in current_api_url:
            st.info(f"🏠 当前连接：**本地部署版** ({current_api_url})")
        else:
            st.warning(f"🔗 当前连接：自定义服务器 ({current_api_url})")

        if st.button("☁️ 立即同步到 Dify", type="primary", use_container_width=True):
            run_script("dify_sync_daemon.py", args=["--once"])
            
    with col2:
        st.subheader("入库状态")
        db_path = os.getenv("DB_PATH", "crawl_history.db")
        if os.path.exists(db_path):
            try:
                conn = sqlite3.connect(db_path)
                df = pd.read_sql_query("SELECT filename, sync_status, error_msg FROM file_sync_status", conn)
                conn.close()
                
                if not df.empty:
                    # 智能告警
                    quota_errors = df[df['error_msg'].str.contains("配额已满|limit", case=False, na=False)]
                    if not quota_errors.empty:
                        st.error(f"⚠️ 警告：{len(quota_errors)} 个文档因配额已满失败。")
                    
                    auth_errors = df[df['error_msg'].str.contains("认证失败|401", case=False, na=False)]
                    if not auth_errors.empty:
                        st.error("❌ 严重错误：API Key 无效，请检查左侧配置！")

                    synced = len(df[df['sync_status'] == 'synced'])
                    total = len(df)
                    st.metric("同步进度", f"{synced}/{total}")
                    st.progress(synced/total if total > 0 else 0)
                    
                    st.dataframe(
                        df, 
                        height=400,
                        column_config={
                            "filename": "文件名",
                            "sync_status": st.column_config.TextColumn("状态", width="small"),
                            "error_msg": st.column_config.TextColumn("详细日志", width="large")
                        }
                    )
                else:
                    st.info("暂无同步记录")
            except Exception as e: st.error(f"读取数据库失败: {e}")