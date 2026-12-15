@echo off
setlocal EnableExtensions
title JIAJIA Auto-Acquire Runner
cd /d "%~dp0"
echo Running one auto-acquisition cycle: inbox, search, crawl, score, drafts ...

py -3 --version >nul 2>nul
if %errorlevel%==0 goto run_py

python --version >nul 2>nul
if %errorlevel%==0 goto run_python

set "PYEXE="
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*" "C:\Python3*") do (
    if exist "%%~D\python.exe" set "PYEXE=%%~D\python.exe"
)
if defined PYEXE goto run_exe

echo [ERROR] Python 3 not found. Install from https://www.python.org/downloads/ and check "Add Python to PATH".
pause
exit /b 1

:run_py
py -3 engine\acquire.py run
goto after

:run_python
python engine\acquire.py run
goto after

:run_exe
"%PYEXE%" engine\acquire.py run

:after
if exist "output\latest.html" (
    echo Opening report output\latest.html ...
    start "" "output\latest.html"
)
pause
