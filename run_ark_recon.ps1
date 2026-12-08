# WillItFit: reconstruct every prepared ARKitScenes scene that has no result yet.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Start-Transcript -Path "run_ark_recon_log.txt" -Force | Out-Null
$py = ".venv\Scripts\python.exe"
Get-ChildItem "data\arkitscenes\scenes" -Directory | ForEach-Object {
    if ((Test-Path "$($_.FullName)\frames\.done") -and -not (Test-Path "$($_.FullName)\scene.npz")) {
        Write-Host "=== $($_.Name) ==="
        & $py -m willitfit.recon.run_mapanything "$($_.FullName)\frames" $_.FullName
    }
}
"FINISHED" | Out-File "data\arkitscenes\recon_finished.txt"
Stop-Transcript | Out-Null
