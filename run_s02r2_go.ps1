# WillItFit: reconstruct site S02 scenes on the GPU. Safe to re-run: finished scenes are skipped.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Start-Transcript -Path "run_s02r2_log.txt" -Force | Out-Null
$py = ".venv\Scripts\python.exe"
nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv
foreach ($name in "p0","p1","p2","p3","s0","s1","s2","s3","s4","s5") {
    $frames = "data\S02r2\${name}_frames"; $out = "data\S02r2\$name"
    if (-not (Test-Path "$frames\.done")) { Write-Host "MISSING $frames - skipping" -ForegroundColor Yellow; continue }
    if (Test-Path "$out\scene.npz") { Write-Host "$name already done"; continue }
    Write-Host "`n=== S02 round 2 $name : reconstruction on the GPU ===" -ForegroundColor Cyan
    & $py -m willitfit.recon.run_mapanything $frames $out
}
Write-Host "S02 reconstruction finished." -ForegroundColor Green
"FINISHED" | Out-File "data\S02r2\recon_finished.txt"
Stop-Transcript | Out-Null
