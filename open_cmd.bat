@echo off
REM Windows Server 2012 R2 has no "Open in Terminal". Double-click this file
REM to get a cmd window already sitting in this folder.
cd /d "%~dp0"
echo Current directory:
cd
echo.
echo Next steps:
echo   1. Double-click setup.bat  (recommended, one-click deploy)
echo   2. Or edit config.json and run: python infini_launcher.py --force
echo   3. Register task: double-click register_task.bat
echo.
cmd /k
