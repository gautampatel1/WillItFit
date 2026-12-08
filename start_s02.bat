@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_s02_go.ps1"
echo.
echo Finished. Log: run_s02_log.txt
timeout /t 20
