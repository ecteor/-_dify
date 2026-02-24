@echo off
chcp 65001 >nul
title SafeIntel - 开启自动更新

cd /d "%~dp0"

echo =================================================
echo      🛡️ SafeIntel 自动任务配置向导
echo =================================================
echo.

:: 1. 检查环境
if not exist "venv\Scripts\python.exe" (
    echo [错误] 未找到虚拟环境！
    echo 请先双击运行 "启动情报中心.bat"。
    pause
    exit
)

:: 2. 生成引导脚本
echo [1/2] 正在生成防错引导脚本 run_daily.bat...
(
echo @echo off
echo chcp 65001 ^^>nul
echo cd /d "%%~dp0"
echo "venv\Scripts\python.exe" "auto_pipeline.py"
) > run_daily.bat

:: 3. 注册任务
set "TASK_NAME=SafeIntel_AutoUpdate"
set "WRAPPER_PATH=%~dp0run_daily.bat"

echo [2/2] 正在注册 Windows 计划任务...
:: 删除旧任务
schtasks /delete /tn "%TASK_NAME%" /f >nul 2>&1

:: 创建新任务
schtasks /create /tn "%TASK_NAME%" /tr "\"%WRAPPER_PATH%\"" /sc daily /st 09:00 /f

if %errorlevel% neq 0 goto ERROR_HANDLER

:: === 成功分支 ===
echo.
echo =================================================
echo ✅ 成功！自动更新已开启。
echo.
echo [计划详情] 每天 09:00 自动运行
echo [运行脚本] run_daily.bat -- 请勿删除此文件
echo [日志文件] auto_run.log
echo =================================================
echo.
pause
exit

:: === 失败分支 ===
:ERROR_HANDLER
echo.
echo =================================================
echo ❌ 注册失败！
echo =================================================
echo.
echo 可能的原因：权限不足。
echo 请尝试：【右键本文件】 -> 选择【以管理员身份运行】。
echo.
pause