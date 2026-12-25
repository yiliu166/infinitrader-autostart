@echo off
REM Manual full test. Uses --force so it runs even on Saturday/Sunday.
REM No pause here — window closes when done (same as scheduled task).
cd /d "%~dp0"
call "%~dp0start_v2.bat" --force
exit /b %ERRORLEVEL%
