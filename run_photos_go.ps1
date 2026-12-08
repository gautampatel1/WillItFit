# WillItFit: one reconstruction per still photo of a labelled point (site S02, round 2).
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Start-Transcript -Path "run_photos_log.txt" -Force | Out-Null
$py = ".venv\Scripts\python.exe"
Get-ChildItem "data\S02r2\ph" -Directory -Filter "*_frames" | ForEach-Object {
    $out = $_.FullName -replace "_frames$", ""
    if (Test-Path "$out\scene.npz") { return }
    Write-Host "=== photo $($_.Name) ===" -ForegroundColor Cyan
    & $py -m willitfit.recon.run_mapanything $_.FullName $out
}
"FINISHED" | Out-File "data\S02r2\photos_finished.txt"
Stop-Transcript | Out-Null
