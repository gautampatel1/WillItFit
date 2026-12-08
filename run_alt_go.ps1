# WillItFit: second 3D reconstruction (second model) for every video scene, so verdicts are cross-checked.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Remove-Item "data\alt_finished.txt" -ErrorAction SilentlyContinue
Start-Transcript -Path "run_alt_log.txt" -Force | Out-Null
& ".venv\Scripts\python.exe" -m willitfit.recon.make_alt
"FINISHED" | Out-File "data\alt_finished.txt"
Stop-Transcript | Out-Null
