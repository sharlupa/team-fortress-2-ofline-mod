@echo off
cd /d "%~dp0"
py -3 -m offline_casual gui
if errorlevel 1 pause
