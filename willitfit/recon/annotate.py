"""Click the two facing surfaces of each pinch point on the reconstructed views.

For each measurement (e.g. P2 door clear width) find views that show it, then outline
surface A (e.g. left jamb) and surface B (right jamb). Repeat in 2 to 4 different views of
the same pinch point: more views = an honest between-view uncertainty.

Keys:   left click   add a polygon vertex to the current surface
        a / b        make surface A or B the current one
        u            undo last vertex       c   clear both surfaces
        s            save this view's pair (asks for pinch id and measure in the console)
        n / p        next / previous view   q   save file and quit

Usage:
    python -m willitfit.recon.annotate SCENE.npz
Writes annotations.json next to the scene file (appends if it exists).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

COLORS = {"a": (0, 200, 255), "b": (255, 120, 0)}
MEASURES = ["clear_width", "frame_height", "arm_width", "clear_height", "stair_width", "headroom"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene")
    a = ap.parse_args()
    s = np.load(a.scene, allow_pickle=True)
    images, valid = s["images"], s["valid"]
    out = Path(a.scene).with_name("annotations.json")
    ann = json.loads(out.read_text()) if out.exists() else []

    state = {"v": 0, "cur": "a", "a": [], "b": []}

    def on_mouse(event, x, y, flags, _):
        if event == cv2.EVENT_LBUTTONDOWN:
            state[state["cur"]].append([int(x), int(y)])

    win = "WillItFit annotate"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    cv2.setMouseCallback(win, on_mouse)
    print(__doc__)
    while True:
        img = cv2.cvtColor(images[state["v"]], cv2.COLOR_RGB2BGR).copy()
        img[~valid[state["v"]]] = (img[~valid[state["v"]]] * 0.4).astype(np.uint8)  # dim invalid
        for k in ("a", "b"):
            pts = state[k]
            for p in pts:
                cv2.circle(img, tuple(p), 3, COLORS[k], -1)
            if len(pts) > 1:
                cv2.polylines(img, [np.array(pts, np.int32)], len(pts) > 2, COLORS[k], 2)
        done = sum(1 for x in ann if x["view"] == state["v"])
        cv2.putText(img, f"view {state['v']+1}/{len(images)}  surface {state['cur'].upper()}  "
                    f"saved here: {done}", (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.imshow(win, img)
        key = cv2.waitKey(30) & 0xFF
        if key in (ord("a"), ord("b")):
            state["cur"] = chr(key)
        elif key == ord("u") and state[state["cur"]]:
            state[state["cur"]].pop()
        elif key == ord("c"):
            state["a"], state["b"] = [], []
        elif key in (ord("n"), ord("p")):
            state["v"] = (state["v"] + (1 if key == ord("n") else -1)) % len(images)
            state["a"], state["b"] = [], []
        elif key == ord("s"):
            if len(state["a"]) < 3 or len(state["b"]) < 3:
                print("Each surface needs at least 3 vertices.")
                continue
            pid = input("Pinch id (e.g. P2): ").strip()
            print("Measures:", ", ".join(MEASURES))
            meas = input("Measure: ").strip()
            ann.append({"pinch_id": pid, "measure": meas, "view": int(state["v"]),
                        "poly_a": state["a"], "poly_b": state["b"]})
            out.write_text(json.dumps(ann, indent=1))
            print(f"Saved {pid}/{meas} on view {state['v']}  ({len(ann)} total)")
            state["a"], state["b"] = [], []
        elif key == ord("q"):
            break
    out.write_text(json.dumps(ann, indent=1))
    cv2.destroyAllWindows()
    print(f"{len(ann)} annotations in {out}")


if __name__ == "__main__":
    main()
