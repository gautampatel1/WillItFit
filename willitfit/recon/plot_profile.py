"""Picture of a clearance profile: width along the route, choke points with their video frames."""
import json, os, sys
import numpy as np, cv2
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

def main(scene_dir, prof_dir, frames_dir, out, title):
    d = json.load(open(os.path.join(prof_dir, "clearance_profile.json")))
    P = [p for p in d["profile"] if p["width"] and p["width"] > 40]
    s = np.array([p["s"] for p in P]) / 100; w = np.array([p["width"] for p in P])
    ch = d["choke_points"]; names = [str(n) for n in np.load(os.path.join(scene_dir, "scene.npz"), allow_pickle=True)["names"]]
    fig = plt.figure(figsize=(12, 6.4), dpi=110)
    ax = fig.add_axes([0.06, 0.10, 0.92, 0.46])
    ax.fill_between(s, 0, w, color="#14213D", alpha=0.10); ax.plot(s, w, color="#14213D", lw=2)
    ax.set_xlabel("Distance walked (m)"); ax.set_ylabel("Free width (cm)"); ax.set_ylim(0, min(320, w.max() * 1.1)); ax.grid(alpha=0.3)
    for k, c in enumerate(ch):
        ax.plot(c["s"] / 100, c["width"], "o", color="#B4541A", ms=10)
        ax.annotate(f"{c['width']:.0f} cm", (c["s"] / 100, c["width"]), textcoords="offset points", xytext=(0, -20), ha="center", color="#B4541A", fontweight="bold")
        im = cv2.imread(os.path.join(frames_dir, names[int(round(c["view"]))]))
        if im is None: continue
        a2 = fig.add_axes([0.06 + k * 0.92 / max(len(ch), 4), 0.60, 0.92 / max(len(ch), 4) - 0.01, 0.33]); a2.imshow(im[:, :, ::-1]); a2.axis("off")
        a2.set_title(f"choke point {k + 1}: {c['width']:.0f} cm at {c['s'] / 100:.1f} m", fontsize=9, color="#B4541A")
    fig.suptitle(title, x=0.06, ha="left", fontsize=13, fontweight="bold", color="#14213D")
    fig.savefig(out); print("saved", out)

if __name__ == "__main__":
    main(*sys.argv[1:6])
