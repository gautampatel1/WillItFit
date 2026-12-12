# Packs walks for the presentation: meta, depth, confidence and pictures shrunk to 640 px, plus the Python code.
import os, sys, zipfile, cv2
root = os.path.expanduser("~/projects/WillItFit"); out = os.path.join(root, "data", "deck_pack.zip")
walks = ["cap_20261208_011758", "cap_20261208_123030", "cap_20261208_124750", "cap_20261208_004607"]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for dp, _, fs in os.walk(os.path.join(root, "willitfit")):
        for f in fs:
            if f.endswith(".py"): p = os.path.join(dp, f); z.write(p, os.path.relpath(p, root))
    for w in walks:
        d = os.path.join(root, "data", "captures", w)
        z.write(os.path.join(d, "meta.json"), f"captures/{w}/meta.json")
        for f in sorted(os.listdir(os.path.join(d, "depth"))):
            if f.endswith((".f32", ".conf")): z.write(os.path.join(d, "depth", f), f"captures/{w}/depth/{f}")
        for f in sorted(os.listdir(os.path.join(d, "frames"))):
            im = cv2.imread(os.path.join(d, "frames", f)); h, wd = im.shape[:2]; s = 640 / max(h, wd)
            ok, buf = cv2.imencode(".jpg", cv2.resize(im, (int(wd * s), int(h * s)), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 86])
            z.writestr(f"captures/{w}/frames/{f}", buf.tobytes())
print("PACKED", os.path.getsize(out))
