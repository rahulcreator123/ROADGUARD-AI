@echo off
setlocal EnableExtensions
title ROADGUARD AI - Setup
set "ROOT=%~dp0"
cd /d "%ROOT%"

echo ============================================================
echo  ROADGUARD AI - one-time setup
echo  Backend venv + Python deps + synthetic ML models + frontend
echo ============================================================
echo.

set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY goto :no_python
where node >nul 2>nul
if errorlevel 1 goto :no_node
where npm >nul 2>nul
if errorlevel 1 goto :no_node

echo [1/5] Preparing Python virtual environment in backend\.venv ...
if exist "backend\.venv\Scripts\python.exe" goto :venv_ok
%PY% -m venv "backend\.venv"
if errorlevel 1 goto :fail
echo       Virtual environment created.
goto :venv_done
:venv_ok
echo       Virtual environment already exists.
:venv_done
set "VENV_PY=%ROOT%backend\.venv\Scripts\python.exe"

echo [2/5] Installing backend dependencies ...
"%VENV_PY%" -m pip install --upgrade pip --quiet
if errorlevel 1 goto :fail
"%VENV_PY%" -m pip install -r "backend\requirements.txt"
if errorlevel 1 goto :fail

echo [3/5] Checking synthetic-data ML models - auto-train if missing or incompatible ...
pushd "backend"
"%VENV_PY%" -c "from app.ml.registry import ensure_models_trained; ran = ensure_models_trained(); print('       Models trained for this environment.' if ran else '       Model artifacts are present and compatible.')"
if errorlevel 1 (
  popd
  goto :fail
)
popd

echo [4/5] Installing frontend dependencies ...
pushd "frontend"
call npm install --no-audit --no-fund
if errorlevel 1 goto :fail_frontend

echo [5/5] Building frontend production bundle ...
call npm run build
if errorlevel 1 goto :fail_frontend
popd

echo.
echo Setup complete.
echo   1. Run Start.bat to launch ROADGUARD AI at http://127.0.0.1:8000
echo   2. Optional: run Run-Tests.bat to verify backend + frontend.
echo.
pause
exit /b 0

:fail_frontend
popd
:fail
echo.
echo [ERROR] Setup failed. Read the messages above and re-run Setup.bat.
echo.
pause
exit /b 1

:no_python
echo [ERROR] Python 3.11+ was not found in PATH. Install it from https://www.python.org/downloads/ and re-run.
pause
exit /b 1

:no_node
echo [ERROR] Node.js 18+ and npm were not found in PATH. Install Node.js LTS and re-run.
pause
exit /b 1
