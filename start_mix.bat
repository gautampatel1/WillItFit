@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_mix_go.ps1"
echo.
echo Finished. Log: run_mix_log.txt
timeout /t 20
