@echo off
setlocal
cd /d "%~dp0"

echo == Summary Lecture Agent - first-time setup ==
echo.

where python >nul 2>&1
if errorlevel 1 goto nopython

echo [1/3] console env (.venv-app)
if not exist ".venv-app\Scripts\python.exe" python -m venv .venv-app
if errorlevel 1 goto novenv
".venv-app\Scripts\python.exe" -m pip install --quiet --upgrade pip
".venv-app\Scripts\python.exe" -m pip install --quiet -e .
if errorlevel 1 goto nodeps

REM Playwright drives the b7-check stage: it opens the manuscript in a real
REM browser and measures every section against 944x507. Without it the
REM manuscript still builds - it just goes out unmeasured.
echo [2/3] headless browser (playwright, for the 944x507 measurement)
where npm >nul 2>&1
if errorlevel 1 goto nonpm
call npm install --silent --no-audit --no-fund
call npx --yes playwright install chromium
goto smoke

:nonpm
echo        [WARN] npm not on PATH - skipping. b7-check will be unavailable.

:smoke
REM This calls the claude CLI once (about $0.24). It fails loudly if the CLI
REM found on this PC is an npm batch shim (claude.cmd) instead of a native
REM claude.exe - see llm/claude_provider.py::find_cli.
echo [3/3] connection check
".venv-app\Scripts\python.exe" scripts\smoke_claude.py --only text
if errorlevel 1 goto nologin

echo.
echo Setup complete. Start with run.bat  ^(http://localhost:5197^)
echo.
pause
exit /b 0

:nologin
echo.
echo [WARN] Claude Code login needed, or no native claude.exe was found.
echo        Run "claude" once in a terminal to log in.
echo        If it says "Refusing to execute batch script", install natively:
echo          irm https://claude.ai/install.ps1 ^| iex
echo.
pause
exit /b 0

:nopython
echo [ERROR] Python 3.10+ is required and was not found on PATH.
goto fail

:novenv
echo [ERROR] venv creation failed.
goto fail

:nodeps
echo [ERROR] dependency install failed.
goto fail

:fail
echo.
echo Setup did not finish. The message above says why.
pause
exit /b 1
