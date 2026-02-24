@echo off
chcp 65001 >nul
setlocal

:: 【关键】切换到脚本所在目录
cd /d "%~dp0"

title SafeIntel 安全生产情报中心 - 启动器

echo ========================================================
echo        🛡️ SafeIntel 安全生产情报中心 - 自动部署工具
echo ========================================================
echo.

:: 1. 检查 Python
python --version >nul 2>&1
if %errorlevel% neq 0 goto ERROR_NO_PYTHON

:: 2. 检查是否需要初始化环境
if exist "venv\Scripts\activate.bat" goto SKIP_INSTALL

:INSTALL_ENV
echo [1/4] 检测到首次运行，正在创建独立运行环境...
python -m venv venv
if %errorlevel% neq 0 goto ERROR_VENV

echo [2/4] 正在激活环境并安装依赖...
call "venv\Scripts\activate.bat"

:: 升级 pip
python -m pip install --upgrade pip -i https://pypi.tuna.tsinghua.edu.cn/simple

:: 安装依赖库 (注意：requirements.txt 必须存在)
if not exist "requirements.txt" goto ERROR_NO_REQ
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

echo [3/4] 正在安装浏览器内核...
set PLAYWRIGHT_DOWNLOAD_HOST=https://npmmirror.com/mirrors/playwright
playwright install chromium

echo.
echo ✅ 环境部署完成！
echo.
goto CHECK_CONFIG

:SKIP_INSTALL
echo [1/4] 检测到已有环境，正在加载...
call "venv\Scripts\activate.bat"

:CHECK_CONFIG
:: 3. 检查配置
if not exist ".env" (
    echo [提示] 正在生成默认配置文件 .env ...
    echo DIFY_API_KEY=> .env
    echo DIFY_DATASET_ID=> .env
)

:: 4. 启动 Streamlit
echo [4/4] 正在启动控制台...
echo.
echo ========================================================
echo    应用已启动！请在自动弹出的浏览器中操作。
echo    访问地址: http://localhost:8501
echo    [关闭此黑色窗口即可退出程序]
echo ========================================================
echo.

:: 启动
streamlit run app.py
if %errorlevel% neq 0 goto ERROR_RUN

pause
exit

:: ================= 错误处理区 =================

:ERROR_NO_PYTHON
echo.
echo [错误] 未检测到 Python 环境！
echo 请先下载并安装 Python 3.10 或以上版本。
echo 下载地址: https://www.python.org/downloads/
echo *注意：安装时请务必勾选 "Add Python to PATH"*
pause
exit /b

:ERROR_VENV
echo.
echo [错误] 虚拟环境创建失败。
echo 请检查文件夹权限，或尝试以管理员身份运行。
pause
exit /b

:ERROR_NO_REQ
echo.
echo [错误] 找不到 requirements.txt 文件！
echo 请确保该文件与本脚本在同一目录下。
pause
exit /b

:ERROR_RUN
echo.
echo [错误] 程序异常退出。请检查上方报错信息。
pause
exit /b