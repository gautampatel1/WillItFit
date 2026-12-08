# Will It Fit: one-click install + H01 reconstruction on the Windows GPU PC.
# Put long.mp4 and short.mp4 in data\H01\ first, then double-click run_h01.bat.
# Needs Python 3.10-3.12 and Git installed. Safe to re-run: finished steps are skipped.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
Start-Transcript -Path "run_h01_log.txt" -Force | Out-Null
function Step($m) { Write-Host "`n=== $m ===" -ForegroundColor Cyan }

Step "GPU check"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv

Step "Python environment (.venv)"
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    $made = $false
    foreach ($v in "3.12", "3.11", "3.10") {
        try { py "-$v" -m venv .venv; if (Test-Path ".venv\Scripts\python.exe") { $made = $true; break } } catch {}
    }
    if (-not $made) { python -m venv .venv }
}
$py = ".venv\Scripts\python.exe"
& $py --version
& $py -m pip install --upgrade pip --quiet

Step "PyTorch with CUDA 12.8 (needed for RTX 50-series)"
& $py -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
& $py -c "import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NO GPU')"

Step "MapAnything + project requirements (first run downloads several GB)"
& $py -m pip install "git+https://github.com/facebookresearch/map-anything.git"
& $py -m pip install -r requirements.txt opencv-contrib-python

foreach ($cap in @(@("long", "video", 60), @("short", "short", 30))) {
    $src = "data\H01\$($cap[0]).mp4"; $name = $cap[1]; $n = $cap[2]
    if (-not (Test-Path $src)) { Write-Host "MISSING $src - skipping" -ForegroundColor Yellow; continue }
    Step "H01 $name : keyframes"
    & $py -m willitfit.recon.frames $src "data\H01\${name}_frames" --n $n
    Step "H01 $name : reconstruction on the GPU"
    & $py -m willitfit.recon.run_mapanything "data\H01\${name}_frames" "data\H01\$name"
}

Step "Done"
Write-Host "Reconstruction finished. Results are in data\H01\video and data\H01\short." -ForegroundColor Green
Stop-Transcript | Out-Null
