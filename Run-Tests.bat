@echo off
setlocal EnableExtensions
title ROADGUARD AI - Tests
set "ROOT=%~dp0"
cd /d "%ROOT%"
set "FAILED="

echo === Backend tests: pytest ===
set "PY=%ROOT%backend\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
pushd "backend"
"%PY%" -m pytest -q
if errorlevel 1 set "FAILED=1"
popd

echo.
echo === Frontend: typecheck + unit tests + production build ===
pushd "frontend"
call npm run typecheck
if errorlevel 1 set "FAILED=1"
call npm test
if errorlevel 1 set "FAILED=1"
call npm run build
if errorlevel 1 set "FAILED=1"
popd

echo.
if defined FAILED goto :failed
echo ALL CHECKS PASSED.
pause
exit /b 0

:failed
echo SOME CHECKS FAILED - review the output above.
pause
exit /b 1
