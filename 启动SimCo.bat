@echo off
setlocal
title SimCo
set STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    echo Python 3.11+ is required. Install Python and enable Add to PATH.
    pause
    exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
    echo First run: creating an isolated environment...
    python -m venv .venv
    if errorlevel 1 goto :failed
)
".venv\Scripts\python.exe" -c "import streamlit, langgraph, pydantic, yaml, pandas" >nul 2>nul
if errorlevel 1 (
    echo Installing dependencies. Keep the network connection available...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto :failed
)
echo Starting SimCo. Your browser will open automatically.
echo Close this window to stop the server.
start "" powershell -WindowStyle Hidden -Command "Start-Sleep -Seconds 3; Start-Process 'http://localhost:8501'"
".venv\Scripts\python.exe" -m streamlit run app.py --server.headless true --server.port 8501 --browser.gatherUsageStats false
goto :eof
:failed
echo Startup failed. Check Python and the network connection, then retry.
pause
exit /b 1
