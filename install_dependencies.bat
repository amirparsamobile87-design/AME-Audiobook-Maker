@echo off
rem ===================================================================
rem  AvaKetab Studio - install dependencies for the SOURCE version
rem  (not needed for the installer / portable package, which already
rem  contains a private Python in the "runtime" folder).
rem  Creates .\env and installs requirements-lock.txt.
rem  Offline: if offline\wheels exists, packages are installed from there
rem  without internet (prepare it with packaging\prepare_offline.ps1).
rem ===================================================================
setlocal EnableExtensions
cd /d "%~dp0"

set "SYSPY="
where py >nul 2>nul && set "SYSPY=py -3.11"
if not defined SYSPY (
    where python >nul 2>nul && set "SYSPY=python"
)
if not defined SYSPY (
    echo [ERROR] Python 3.11 64-bit is not installed. Install it first ^(tick "Add to PATH"^).
    pause
    exit /b 1
)

if not exist "env\Scripts\python.exe" (
    echo Creating virtual environment in .\env ...
    %SYSPY% -m venv env
    if errorlevel 1 (
        echo [ERROR] Could not create the virtual environment.
        pause
        exit /b 1
    )
)

set "PIPARGS=--disable-pip-version-check --no-warn-script-location"
if exist "offline\wheels\*.whl" (
    echo Installing from offline\wheels ^(no internet needed^) ...
    set "PIPARGS=%PIPARGS% --no-index --find-links offline\wheels"
) else (
    echo Installing from the internet ^(PyPI^) ...
)

env\Scripts\python.exe -m pip install %PIPARGS% -r requirements-lock.txt
if errorlevel 1 (
    echo.
    echo [ERROR] Installing packages failed. Check the internet connection or the offline\wheels folder.
    pause
    exit /b 1
)

echo.
env\Scripts\python.exe avaketab_server.py --check
echo.
echo Done. Start the program with AvaKetab.bat
pause
