@echo off
setlocal enabledelayedexpansion
REM ===========================================================================
REM  InfiniTrader auto start v2 - Task Scheduler entry point
REM  This file is intentionally ASCII-only to avoid codepage problems when the
REM  scheduler runs it in a non-UTF8 console.
REM
REM  If Python lives somewhere else, set PY_OVERRIDE below to its full path.
REM ===========================================================================

set "PY_OVERRIDE="

set "SCRIPT_DIR=%~dp0"
set "SCRIPT=%SCRIPT_DIR%infini_launcher.py"
REM Separate log on purpose: cmd echoes in the OEM codepage while the Python
REM script writes UTF-8. Mixing both into one file makes it unreadable.
set "BATLOG=%SCRIPT_DIR%bat_v2.log"

REM --- locate python -------------------------------------------------------
REM PY holds the executable, PY_ARGS any interpreter switch (only used by "py").
set "PY="
set "PY_ARGS="
if defined PY_OVERRIDE if exist "%PY_OVERRIDE%" set "PY=%PY_OVERRIDE%"

if not defined PY (
    if exist "%~dp0python\python.exe" (
        set "PY=%~dp0python\python.exe"
    )
)
if not defined PY (
    if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
        set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    )
)
if not defined PY (
    if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
        set "PY=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    )
)
if not defined PY (
    if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" (
        set "PY=%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
    )
)
if not defined PY (
    if exist "C:\Python312\python.exe" set "PY=C:\Python312\python.exe"
)
if not defined PY (
    if exist "C:\Python311\python.exe" set "PY=C:\Python311\python.exe"
)
if not defined PY (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        if not defined PY set "PY=%%P"
    )
)
if not defined PY (
    for /f "delims=" %%P in ('where py 2^>nul') do (
        if not defined PY (
            set "PY=%%P"
            set "PY_ARGS=-3"
        )
    )
)

if not defined PY (
    echo [%date% %time%] [BAT] FATAL: python not found, set PY_OVERRIDE in start_v2.bat >> "%BATLOG%"
    exit /b 100
)

if not exist "%SCRIPT%" (
    echo [%date% %time%] [BAT] FATAL: missing %SCRIPT% >> "%BATLOG%"
    exit /b 101
)

REM --- run -----------------------------------------------------------------
echo [%date% %time%] [BAT] launch "%PY%" %PY_ARGS% "%SCRIPT%" %* >> "%BATLOG%"
pushd "%SCRIPT_DIR%"
"%PY%" %PY_ARGS% "%SCRIPT%" %*
set "RC=%ERRORLEVEL%"
popd
echo [%date% %time%] [BAT] exit code %RC% >> "%BATLOG%"

exit /b %RC%
