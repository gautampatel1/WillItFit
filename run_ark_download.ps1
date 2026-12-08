# WillItFit: download ARKitScenes captures (video, depth-sensor mesh, camera path) from Apple.
# Licence: data\arkitscenes\apple_repo\LICENSE (non-commercial use). Safe to re-run: existing files are skipped.
param([int]$Count = 1)
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Start-Transcript -Path "run_ark_download_log.txt" -Force | Out-Null
$base = "https://docs-assets.developer.apple.com/ml-research/datasets/arkitscenes/v1/raw/Validation"
$ids = Get-Content "data\arkitscenes\ids.txt" | Where-Object { $_ } | Select-Object -First $Count
foreach ($id in $ids) {
    $d = "data\arkitscenes\raw\$id"; New-Item -ItemType Directory -Force -Path $d | Out-Null
    foreach ($f in "$id.mov", "${id}_3dod_mesh.ply", "lowres_wide.traj") {
        if (Test-Path "$d\$f") { continue }
        Write-Host "downloading $id / $f"
        curl.exe -sS --fail -o "$d\$f.tmp" "$base/$id/$f"
        if ($LASTEXITCODE -eq 0) { Move-Item -Force "$d\$f.tmp" "$d\$f" } else { Write-Host "FAILED $id / $f" }
    }
}
"FINISHED $Count" | Out-File "data\arkitscenes\download_finished_$Count.txt"
Stop-Transcript | Out-Null
