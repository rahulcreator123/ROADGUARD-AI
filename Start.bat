@echo off
setlocal EnableExtensions
title ROADGUARD AI - Server (http://127.0.0.1:8000)
set "ROOT=%~dp0"
cd /d "%ROOT%"

set "PY=%ROOT%backend\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

if not exist "backend\app\ml\artifacts\model_registry.json" goto :retrain
if not exist "backend\app\ml\artifacts\risk_model.joblib" goto :retrain
if not exist "backend\app\ml\artifacts\near_miss_model.joblib" goto :retrain
if not exist "backend\app\ml\artifacts\motion_anomaly.joblib" goto :retrain
if not exist "backend\app\ml\artifacts\suspicion_model.joblib" goto :retrain
goto :artifacts_ok

:retrain
echo ML model artifacts are missing - training them now, about 20 seconds ...
pushd "backend"
"%PY%" -c "from app.ml.registry import ensure_models_trained; ensure_models_trained()"
if errorlevel 1 (
  popd
  goto :train_fail
)
popd
:artifacts_ok
if exist "frontend\dist\index.html" goto :run

echo Frontend build not found - building it now with npm ...
where npm >nul 2>nul
if errorlevel 1 goto :no_node
pushd "frontend"
if exist "node_modules" goto :npm_ready
call npm install --no-audit --no-fund
if errorlevel 1 goto :build_fail
:npm_ready
call npm run build
if errorlevel 1 goto :build_fail
popd

:run
echo ============================================================
echo  ROADGUARD AI is starting at http://127.0.0.1:8000
echo  API docs:        http://127.0.0.1:8000/docs
echo  Demo data is synthetic. Emergency dispatch is simulated.
echo  In a real emergency, call 112. Press Ctrl+C to stop.
echo ============================================================
start "" /min powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 3; Start-Process 'http://127.0.0.1:8000'"
pushd "backend"
"%PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
popd
exit /b 0

:build_fail
popd
echo.
echo [ERROR] Could not build the frontend. Run Setup.bat first, then try Start.bat again.
pause
exit /b 1

:train_fail
echo.
echo [ERROR] Could not train ML models. Run Setup.bat first to create the virtual environment and install dependencies.
pause
exit /b 1

:no_node
echo.
echo [ERROR] Node.js/npm not found and the frontend is not built yet. Run Setup.bat first.
pause
exit /b 1
