@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_h01_go.ps1"
echo.
echo Finished. Log: run_h01_log.txt
pause
