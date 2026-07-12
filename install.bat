@echo off
setlocal
title DDNS Installer - Windows Scheduled Task

REM Force switch to script directory
%~d0
cd "%~dp0"

set "VENV_DIR=%CD%\.venv"
set "TASK_NAME=DDNS-Watch"

echo ============================================
echo   DDNS Installer - Windows Scheduled Task
echo ============================================
echo.

REM ------ Check Python ------
echo [1/6] Checking Python environment...
where python >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [FAIL] Python not found. Please install Python 3.8+
    echo        Download: https://www.python.org/downloads/
    pause
    exit /b 1
)
python --version
echo.

REM ------ Create .venv ------
echo [2/6] Creating virtual environment...
if not exist "%VENV_DIR%" (
    python -m venv "%VENV_DIR%"
    if %ERRORLEVEL% NEQ 0 (
        echo [FAIL] Failed to create virtual environment
        pause
        exit /b 1
    )
    echo [OK] Virtual environment created at %VENV_DIR%
) else (
    echo [OK] Virtual environment already exists
)

set "VENV_PYTHON=%VENV_DIR%\Scripts\python.exe"
echo [INFO] Using venv python: %VENV_PYTHON%
echo.

REM ------ Install dependencies ------
echo [3/6] Installing Python dependencies...
"%VENV_PYTHON%" -m pip install -r requirements.txt
if %ERRORLEVEL% NEQ 0 (
    echo [FAIL] Dependency installation failed
    pause
    exit /b 1
)
echo.

REM ------ Check .env ------
echo [4/6] Checking configuration file...
if not exist "%CD%\.env" (
    echo [FAIL] .env not found at %CD%\.env
    echo [FAIL] Please create .env from .env.example and configure your AccessKey
    pause
    exit /b 1
)
echo [OK] .env found
echo.

REM ------ Probe ------
echo [5/6] Probing configuration and connectivity...
"%VENV_PYTHON%" probe.py
if %ERRORLEVEL% NEQ 0 (
    pause
    exit /b 1
)
echo.

REM ------ Register scheduled task (background, no console window) ------
echo [6/6] Registering scheduled task (startup)...
schtasks /Delete /TN "%TASK_NAME%" /F >nul 2>&1

set "VENV_PYTHONW=%VENV_DIR%\Scripts\pythonw.exe"

schtasks /Create /TN "%TASK_NAME%" /SC ONSTART /DELAY 0000:30 /TR "\"%VENV_PYTHONW%\" \"%CD%\watch.py\"" /F /IT /RL HIGHEST
if %ERRORLEVEL% NEQ 0 (
    echo [FAIL] Failed to create scheduled task. Try running as Administrator.
    pause
    exit /b 1
)
echo [OK] Task registered with pythonw (no console): %VENV_PYTHONW%
echo.

REM ------ Final verification ------
echo [6/6] Final verification (one-shot DDNS check)...
"%VENV_PYTHON%" watch.py --once
if %ERRORLEVEL% NEQ 0 (
    echo [WARN] One-shot check failed, please check the log above
) else (
    echo [OK] One-shot check passed
)
echo.

REM ------ Start the task now (background) ------
echo Starting background task...
schtasks /Run /TN "%TASK_NAME%"
echo.

echo ============================================
echo   [DONE] Installation complete!
echo.
echo   Task "%TASK_NAME%" registered and started
echo   Will auto-start 30 seconds after each boot
echo.
echo   Log file: %CD%\ddns.log
echo.
echo   Manual commands:
echo     schtasks /Run /TN "%TASK_NAME%"      - Start now
echo     schtasks /End /TN "%TASK_NAME%"      - Stop
echo     schtasks /Delete /TN "%TASK_NAME%" /F - Uninstall
echo ============================================
pause
