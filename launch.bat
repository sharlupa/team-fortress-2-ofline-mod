@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
    python -X utf8 -m offline_casual native %*
) else (
    py -3 -X utf8 -m offline_casual native %*
)
set "result=%errorlevel%"
if not "%result%"=="0" pause
exit /b %result%
