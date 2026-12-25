@echo off
REM Register InfiniAutoStartV2: weekdays 20:30. Double-click is enough.
cd /d "%~dp0"

net session >nul 2>&1
if %errorLevel% neq 0 (
    echo Requesting administrator privileges...
    powershell -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

echo [*] Registering InfiniAutoStartV2  weekdays 20:30
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0register_task_v2.ps1" -RemoveOld
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
    echo [FAIL] register_task_v2.ps1 exit %RC%
    echo Task was NOT registered. Do not ignore red errors above.
    pause
    exit /b %RC%
)

echo [OK] Task InfiniAutoStartV2 should now be in Task Scheduler Library root
echo     Open: Win+R  then  taskschd.msc
echo     Look for: InfiniAutoStartV2   (not InfiniAutoStart)
echo     Press F5 if the list looks empty
echo Immediate test:  schtasks /Query /TN InfiniAutoStartV2
echo                  schtasks /Run /TN InfiniAutoStartV2
if not "%RC%"=="0" pause
exit /b 0
