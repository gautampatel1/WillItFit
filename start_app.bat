@echo off
cd /d "%~dp0"
title WillItFit
".venv\Scripts\python.exe" -m willitfit.app
pause
