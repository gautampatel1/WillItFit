@echo off
cd /d "%~dp0"
set WIF_PHONE=1
".venv\Scripts\python.exe" -m willitfit.app
pause
