@echo off
REM Remove InfiniAutoStartV2 scheduled task.
cd /d "%~dp0"

net session >nul 2>&1
if %errorLevel% neq 0 (
    echo Requesting administrator privileges...
    powershell -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

echo [*] Removing InfiniAutoStartV2 ...
schtasks /Delete /TN InfiniAutoStartV2 /F 2>nul
if %errorLevel% equ 0 (
    echo [OK] Task removed
) else (
    echo [--] Task not found or already removed
)
exit /b 0
