# WillItFit: reconstruct every data\walk*\frames folder that has no scene yet.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Start-Transcript -Path "run_walk_log.txt" -Force | Out-Null
$py = ".venv\Scripts\python.exe"
Get-ChildItem "data" -Directory -Filter "walk*" | ForEach-Object {
    if ((Test-Path "$($_.FullName)\frames\.done") -and -not (Test-Path "$($_.FullName)\scene.npz")) {
        Write-Host "=== $($_.Name) ===" -ForegroundColor Cyan
        & $py -m willitfit.recon.run_mapanything "$($_.FullName)\frames" $_.FullName
    }
}
Stop-Transcript | Out-Null
