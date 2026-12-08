@echo off
rem ===================================================================
rem  AvaKetab Studio - launcher (double-click to start)
rem  Finds Python (bundled runtime > env > .venv > system), checks the
rem  dependencies and starts the local server. Extra args are passed on,
rem  e.g.  AvaKetab.bat --lan   or   AvaKetab.bat --check
rem ===================================================================
setlocal EnableExtensions
cd /d "%~dp0"
title AvaKetab Studio
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"

set "PY="
if exist "%~dp0runtime\python.exe" set "PY=%~dp0runtime\python.exe"
if not defined PY if exist "%~dp0env\Scripts\python.exe" set "PY=%~dp0env\Scripts\python.exe"
if not defined PY if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if not defined PY (
    where py >nul 2>nul && set "PY=py -3"
)
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY goto :nopython

%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if errorlevel 1 goto :badpython

%PY% -c "import fastapi, uvicorn, onnxruntime, numpy, scipy, sentencepiece, soundfile" >nul 2>nul
if errorlevel 1 goto :nodeps

chcp 65001 >nul
%PY% "%~dp0avaketab_server.py" %*
if errorlevel 1 (
    echo.
    echo [ERROR] AvaKetab stopped with an error. Details: logs\avaketab.log
    echo         Run "AvaKetab.bat --check" to diagnose the installation.
    pause
)
exit /b %errorlevel%

:nopython
echo.
echo [ERROR] Python was not found.
echo   - Installed/portable package: the "runtime" folder is missing. Reinstall AvaKetab.
echo   - Source version: install Python 3.11 (64-bit) and run install_dependencies.bat
echo   See docs\ADMIN_GUIDE.fa.md
pause
exit /b 9009

:badpython
echo.
echo [ERROR] Python 3.11 or newer (64-bit) is required. Found:
%PY% --version
echo   Use the packaged version (with "runtime" folder) or install Python 3.11.
pause
exit /b 1

:nodeps
echo.
echo [ERROR] Required Python packages are missing.
echo   Run install_dependencies.bat (works offline if offline\wheels exists),
echo   or reinstall the packaged version. Details:
%PY% "%~dp0avaketab_server.py" --check
pause
exit /b 1
