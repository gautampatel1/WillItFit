# WillItFit: the two "Empty Apartment Simulation" videos through the whole pipeline, with a report for each.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Remove-Item "data\uploads\try_videos_finished.txt" -ErrorAction SilentlyContinue
Start-Transcript -Path "run_empty_log.txt" -Force | Out-Null
& ".venv\Scripts\python.exe" -m willitfit.recon.try_videos "empty_2476=data\H01\Empty Apartment Simulation\IMG_2476_2543.mov" "empty_9671=data\H01\Empty Apartment Simulation\IMG_9671_3257.MOV"
Stop-Transcript | Out-Null
