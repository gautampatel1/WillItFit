@echo off
cd /d "%~dp0"
title WillItFit - US home sizes from the Zillow Indoor Dataset
echo This fetches the Zillow Indoor Dataset annotation file (no photos) with YOUR access token
echo and turns it into benchmark\us_home_stats.json. The token is not saved.
echo.
".venv\Scripts\python.exe" -m willitfit.recon.zind_stats --download
echo.
pause
