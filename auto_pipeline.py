# -*- coding: utf-8 -*-
import os
import sys
import logging
import datetime
import time
import subprocess  # 【核心：必须在文件最顶部导入】
from dotenv import load_dotenv

# 确保脚本在任何目录下运行时，都能找到当前目录的文件
os.chdir(os.path.dirname(os.path.abspath(__file__)))

# 加载环境
load_dotenv(".env")

# 配置日志：写入到 auto_run.log
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("auto_run.log", encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("AutoPipeline")

def run_task(module_name, task_desc):
    """通用任务执行器"""
    logger.info(f"--- 开始执行: {task_desc} ---")
    start_time = time.time()
    
    # 检查文件是否存在
    if not os.path.exists(module_name):
        logger.warning(f"⚠️ 跳过任务: 找不到脚本 {module_name}")
        return False

    try:
        # 使用当前虚拟环境的 python
        python_exe = sys.executable
        
        # 强制环境变量
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        
        # 使用 subprocess 调用外部脚本
        result = subprocess.run(
            [python_exe, module_name],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            env=env
        )
        
        duration = time.time() - start_time
        
        if result.returncode == 0:
            logger.info(f"✅ {task_desc} 成功 (耗时: {duration:.2f}s)")
            # 如果脚本有输出，可以选择性记录到日志，或者只记录错误
            # logger.info(result.stdout) 
            return True
        else:
            logger.error(f"❌ {task_desc} 失败:\n{result.stderr}")
            return False
            
    except Exception as e:
        logger.error(f"❌ {task_desc} 异常: {e}")
        return False

def main():
    logger.info("==========================================")
    logger.info(f"🚀 启动自动更新任务: {datetime.datetime.now()}")
    
    # 0. 预处理：清除手动导入的目标文件，强制爬虫进入自动模式
    if os.path.exists("target_urls.txt"):
        try:
            os.remove("target_urls.txt")
            logger.info("已清除旧的手动目标文件，切换至自动扫描模式")
        except: pass
        
    # ================= 1. 数据采集阶段 (双引擎) =================
    
    # 1.1 引擎 A：东莞应急局定向爬虫
    # 我们允许单个采集任务失败，只要有一个成功就有数据
    crawler_a_status = run_task("dongguan_safety_spider_v4.py", "采集引擎 A (东莞定向)")
    
    # 1.2 引擎 B：全网智能侦察兵 (新增集成)
    # 语法结构完全一致，只是换了文件名和描述
    crawler_b_status = run_task("intelligent_scout.py", "采集引擎 B (全网侦察)")

    # 如果两个都挂了，那就没必要继续清洗了
    if not crawler_a_status and not crawler_b_status:
        logger.error("🛑 所有采集引擎均失败，流程终止")
        return

    # ================= 2. 数据处理阶段 =================
    
    # 2.1 ETL 清洗
    if not run_task("etl_processor.py", "数据清洗 (ETL)"):
        logger.error("🛑 清洗失败，流程终止")
        return

    # ================= 3. 知识库同步阶段 =================
    
    logger.info("--- 开始执行: 知识库同步 ---")
    try:
        python_exe = sys.executable
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        
        # 调用同步守护进程，传入 --once 参数使其运行一次后退出
        res = subprocess.run(
            [python_exe, "dify_sync_daemon.py", "--once"],
            capture_output=True, 
            text=True, 
            encoding='utf-8', 
            errors='replace', 
            env=env
        )
        
        if res.returncode == 0:
            logger.info(f"✅ 知识库同步 成功:\n{res.stderr}") 
        else:
            logger.error(f"❌ 知识库同步 失败:\n{res.stderr}")
            
    except Exception as e:
        logger.error(f"❌ 同步过程异常: {e}")

    logger.info("🎉 所有自动任务执行完毕")
    logger.info("==========================================\n")

if __name__ == "__main__":
    main()