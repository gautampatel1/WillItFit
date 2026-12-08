# WillItFit: cut long videos into sections and reconstruct each one. Safe to re-run.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Start-Transcript -Path "run_route_log.txt" -Force | Out-Null
$py = ".venv\Scripts\python.exe"
$jobs = @(
  @("data\IMG_9653.MOV.MOV", "data\routes\walk1_split", @("--n","35","--overlap","10","--single-if-under","0")),
  @("data\H01\Marking Simulation\Parking Path.MOV", "data\routes\parking_old", @())
)
foreach ($j in $jobs) {
    $src = $j[0]; $out = $j[1]
    if (-not (Test-Path "$out\route.json")) {
        Write-Host "=== sections: $out ==="
        & $py -m willitfit.recon.sections $src $out @($j[2])
    }
    Get-ChildItem $out -Directory -Filter "sec*" | ForEach-Object {
        if (-not (Test-Path "$($_.FullName)\scene.npz")) {
            Write-Host "=== reconstruct $($_.FullName) ==="
            & $py -m willitfit.recon.run_mapanything "$($_.FullName)\frames" $_.FullName
        }
    }
}
"FINISHED" | Out-File "data\routes\finished.txt"
Stop-Transcript | Out-Null
