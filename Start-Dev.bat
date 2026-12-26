@echo off
setlocal EnableExtensions
title ROADGUARD AI - Dev launcher
set "ROOT=%~dp0"
cd /d "%ROOT%"

set "PY=%ROOT%backend\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

if not exist "frontend\node_modules" goto :no_modules

echo Checking ML model artifacts for this Python environment ...
pushd "backend"
"%PY%" -c "from app.ml.registry import ensure_models_trained; ensure_models_trained()"
if errorlevel 1 (
  popd
  goto :no_artifacts
)
popd

echo Starting backend with auto-reload on http://127.0.0.1:8000 ...
start "ROADGUARD backend (dev)" /d "%ROOT%backend" cmd /k ""%PY%" -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
echo Starting frontend dev server on http://localhost:5173 ...
start "ROADGUARD frontend (dev)" /d "%ROOT%frontend" cmd /k "call npm run dev"
start "" /min powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 4; Start-Process 'http://localhost:5173'"
echo.
echo Both servers are launching in separate windows. Close those windows to stop them.
echo The frontend proxies /api requests to the backend on port 8000.
timeout /t 3 /nobreak >nul
exit /b 0

:no_modules
echo [ERROR] frontend\node_modules is missing. Run Setup.bat first.
pause
exit /b 1

:no_artifacts
echo [ERROR] Could not prepare ML model artifacts. Run Setup.bat first.
pause
exit /b 1
