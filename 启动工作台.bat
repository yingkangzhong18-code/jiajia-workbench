@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Python 3，请先前往 https://www.python.org/downloads/ 下载安装，并在安装时勾选 "Add Python to PATH"。
    pause
    exit /b 1
)
echo 正在启动安加外贸全能工作台 Pro（本地获客引擎端口 8765）...
echo 保持本窗口开启即可使用自动获客功能；按 Ctrl+C 可随时退出。
python engine\server.py
pause
