@echo off
chcp 65001 >nul
title AvaKetab Studio (LAN Mobile Access)
cd /d "%~dp0"
set PYTHON_EXE=python
if exist "env\Scripts\python.exe" set PYTHON_EXE=env\Scripts\python.exe
start "" /b cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000"
%PYTHON_EXE% avaketab_server.py --host 0.0.0.0 --port 8000
pause
