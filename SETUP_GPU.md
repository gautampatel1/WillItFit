# GPU PC setup and per-path workflow (Windows, RTX 5070 Ti)

Target: by **Wed 12 Nov**, one real doorway measured from video and checked against tape.

## One-time setup (about 30 minutes)

The RTX 5070 Ti is a Blackwell GPU, which needs a PyTorch build for CUDA 12.8 or newer.
Older CUDA 12.1/12.4 builds install fine but fail at runtime with "no kernel image".

```powershell
# 1. Update the NVIDIA driver (GeForce Experience or nvidia.com), then in Anaconda Prompt:
conda create -n mapanything python=3.12 -y
conda activate mapanything

# 2. PyTorch with CUDA 12.8+ (check pytorch.org "Get Started" for the newest CUDA option)
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"

# 3. MapAnything (Meta, Apache 2.0 weights)
git clone https://github.com/facebookresearch/map-anything.git
cd map-anything
pip install -e .
cd ..

# 4. This project
cd willitfit
pip install -r requirements.txt opencv-contrib-python
python -m pytest -q          # engine + synthetic reconstruction tests, about 1.5 min
```

The first model run downloads the weights from Hugging Face (several GB). If native
Windows install fails on a dependency, use WSL2 (Windows Subsystem for Linux) with
Ubuntu: same commands, and the GPU works there with a current driver.

## Phone settings (tell the team)
- iPhone: Settings > Camera > Formats > **Most Compatible** (H.264), 1080p 30 fps. HEVC
  (High Efficiency Video Coding) files may not decode in OpenCV on Windows.
- Lock exposure and focus (long-press on screen) and walk slowly; pause 2 s at each pinch point.

## Per-path workflow (about 15 minutes of your time per path)

```powershell
conda activate mapanything
# 1. Keyframes: 60 sharp frames spread over the video
python -m willitfit.recon.frames data\H01\H01_video.mp4 data\H01\video_frames --n 60

# 2. Reconstruction on the GPU (prints time and peak GPU memory)
python -m willitfit.recon.run_mapanything data\H01\video_frames data\H01\video
#    Out of memory? add --minibatch-size 1, or use --n 40 in step 1.

# 3. Scale check from the printed marker (enter the measured printed size)
python -m willitfit.recon.aruco_scale data\H01\video\scene.npz --marker-cm 18.0

# 4. Outline the two facing surfaces of each pinch point, in 2-4 views each
python -m willitfit.recon.annotate data\H01\video\scene.npz

# 5. Measurements with uncertainty -> data\H01\video\measurements.csv
python -m willitfit.recon.measure_scene data\H01\video\scene.npz --path-id H01 --method video
```

Open `scene_preview.ply` in MeshLab or CloudCompare to eyeball the reconstruction before annotating.

## What to check on the first real run (and tell me)
1. Inference time and peak GPU memory for 60 frames.
2. Whether `scale.json` is close to 1.0 (MapAnything's own metric scale) and its spread.
3. The door's clear width from step 5 against the tape value: this is the first data
   point for the error per capture method that replaces the assumed 3 cm.
4. If any step crashes on output shapes (the MapAnything README documents
   `(B, H, W, 3)` per view; the runner takes index 0), send me the traceback.

## Data layout and privacy
Keep raw videos and scenes in `data/` (ignored by Git) and in the team's private Drive
folder. Do not push captures of anyone's home to GitHub.

## No marker in the video? Use a tape-measured door height as the scale bar
Skip step 3. After step 4 (annotate, including the reference door's floor and door head as
the two surfaces of `P1 / frame_height`), run:

```powershell
python -m willitfit.recon.ref_scale data\H01\video\scene.npz --ref P1.frame_height --true-cm 203.2
```

Then run step 5 as usual. Leave the reference measurement out of the error statistics.
