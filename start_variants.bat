@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_variants_go.ps1"
echo Finished.
timeout /t 15
