@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Python 3，请先安装 Python 3 并勾选 "Add Python to PATH"。
    pause
    exit /b 1
)
echo 开始执行一轮自动获客（导入 data\inbox -^> 搜索 -^> 抓官网邮箱 -^> 评分 -^> 生成草稿）...
python engine\acquire.py run
if exist "output\latest.html" (
    echo 正在打开今日待发清单 output\latest.html ...
    start "" "output\latest.html"
)
pause
