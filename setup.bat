@echo off
REM One-click setup: Python check, config, test run, register task.
cd /d "%~dp0"

echo.
echo ========================================
echo  InfiniTrader Auto Start v2 - Setup
echo ========================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" pause
exit /b %RC%
