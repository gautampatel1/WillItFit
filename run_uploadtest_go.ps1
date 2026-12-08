# WillItFit: runs the same two steps as the app's upload button, on IMG_9653, to test them.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Start-Transcript -Path "run_uploadtest_log.txt" -Force | Out-Null
$py = ".venv\Scripts\python.exe"
$d = "data\uploads\test_IMG_9653"
New-Item -ItemType Directory -Force -Path $d | Out-Null
Write-Host "=== step 1: frames ==="
& $py -m willitfit.recon.frames "data\IMG_9653.MOV.MOV" "$d\frames" --n 60
Write-Host "exit code $LASTEXITCODE"
Write-Host "=== step 2: reconstruction ==="
& $py -m willitfit.recon.run_mapanything "$d\frames" $d
Write-Host "exit code $LASTEXITCODE"
& $py -c "import scipy, cv2, numpy; print('scipy', scipy.__version__, 'cv2', cv2.__version__, 'numpy', numpy.__version__)"
"FINISHED" | Out-File "$d\finished.txt"
Stop-Transcript | Out-Null
