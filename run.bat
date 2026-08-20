@echo off
setlocal
cd /d "%~dp0"

set "PY=%~dp0.venv-app\Scripts\python.exe"
if not exist "%PY%" goto nosetup

set "PORT=5197"
if not "%SUMMARY2VS_PORT%"=="" set "PORT=%SUMMARY2VS_PORT%"

REM Windows QuickEdit: one click inside the window enters selection mode, which
REM blocks console output and HALTS the server. It looks like the app got slow,
REM but it is frozen (the title turns to 'Select ...'). Console settings are read
REM when the window is CREATED, so the key must be written before we open one.
reg add "HKCU\Console\Summary Lecture Agent" /v QuickEdit /t REG_DWORD /d 0 /f >nul 2>&1

REM ---------------------------------------------------------------------------
REM This script NEVER re-runs itself. It used to relaunch its own path
REM through cmd /k, guarded by an env var, and on 2026-08-21 that produced
REM an endless cascade of windows: cmd reads a .bat by byte offset; the file
REM changed while it ran, the guard line got mangled, and every child
REM spawned another child.
REM
REM The fresh window now runs PYTHON directly, not this file. Same benefit
REM (QuickEdit off, /k keeps a crash log readable), no recursion possible.
REM ---------------------------------------------------------------------------
set "SUMMARY2VS_OPEN_BROWSER=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUNBUFFERED=1"

echo Summary Lecture Agent  ^> http://localhost:%PORT%
echo Opening a console for the server. Press Ctrl+C there to stop.

start "Summary Lecture Agent" cmd /k ""%PY%" -m uvicorn server:app --host 127.0.0.1 --port %PORT% --no-access-log"
exit /b 0

:nosetup
echo [ERROR] Not set up yet. Run setup.bat first.
echo         (looked for %PY%)
echo.
pause
exit /b 1
