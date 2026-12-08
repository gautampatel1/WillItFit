"""Reconstruction front end: phone video -> keyframes -> metric 3D (MapAnything on GPU)
-> scale check (ArUco) -> pinch-point measurements with uncertainty -> geometry engine.

Only `run_mapanything.py` needs a GPU and the MapAnything package; everything else
runs on any machine with numpy and OpenCV.
"""
