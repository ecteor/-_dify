@echo off
chcp 65001 >nul
title SafeIntel - 关闭自动更新

:: 切换路径
cd /d "%~dp0"

echo =================================================
echo      🛡️ SafeIntel 自动任务管理
echo =================================================
echo.
echo 正在移除自动更新任务...

:: 删除任务
:: >nul 2>&1 用于屏蔽系统原本的报错信息，由我们自己来提示
schtasks /delete /tn "SafeIntel_AutoUpdate" /f >nul 2>&1

if %errorlevel% equ 0 goto SUCCESS
goto ERROR_HANDLER

:SUCCESS
echo.
echo =================================================
echo ✅ 成功！自动任务已取消。
echo =================================================
echo.
pause
exit

:ERROR_HANDLER
echo.
echo =================================================
echo ⚠️ 操作未完成
echo =================================================
echo.
echo 可能原因：
echo 1. 任务本来就不存在（您可能从未开启过，或者已经删除了）。
echo 2. 权限不足（请尝试：右键 -> 以管理员身份运行）。
echo.
pause
exit