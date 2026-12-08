# WillItFit: reconstruct the test sets in several ways and score each. Downloads the full MapAnything model (facebook/map-anything) on first run.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Remove-Item "data\variants\wide_finished.txt" -ErrorAction SilentlyContinue
Start-Transcript -Path "run_variants_log.txt" -Force | Out-Null
$py = ".venv\Scripts\python.exe"
nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv
& $py -m willitfit.recon.try_variants wide
"FINISHED" | Out-File "data\variants\wide_finished.txt"
Stop-Transcript | Out-Null
