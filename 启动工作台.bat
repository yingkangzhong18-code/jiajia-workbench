@echo off
setlocal EnableExtensions
title JIAJIA Trade Workstation (8765)
cd /d "%~dp0"
echo Starting JIAJIA Trade Workstation on http://127.0.0.1:8765 ...
echo Keep this window open while using the app; press Ctrl+C to stop.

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
py -3 engine\server.py
goto end

:run_python
python engine\server.py
goto end

:run_exe
"%PYEXE%" engine\server.py

:end
pause
