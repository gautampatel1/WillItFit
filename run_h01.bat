@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_h01.ps1"
echo.
echo Finished. If anything failed, send run_h01_log.txt.
pause
