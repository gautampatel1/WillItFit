@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" run_routecheck.py > run_routecheck_log.txt 2>&1
timeout /t 5
