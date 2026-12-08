"""What the video file itself says about how it was filmed. iPhone videos record the lens that was used
(for example "iPhone 17 Pro back camera 2.22mm f/2.2"); other phones may not, in which case this returns None.
No extra software needed: the text is found by scanning the file.
"""
from __future__ import annotations

import re

_PAT = re.compile(rb"([A-Za-z0-9 ]{0,40}?)\s?back[A-Za-z0-9 ]{0,30}camera ([0-9.]+)mm f/([0-9.]+)")
# The file also gives the "35 mm equivalent" focal length, which already includes any zoom. From it:
#   focal length in pixels = FX_PER_MM x (35 mm equivalent) x (short side of the frame in pixels)
# FX_PER_MM measured on our own videos against reconstructions that matched the depth-sensor scan:
#   14 mm (0.5x lens) -> 0.709, i.e. 0.0506 per mm;   25 mm (1x lens) -> 1.357, i.e. 0.0543 per mm.   Mean used; about 4% unsure.
FX_PER_MM = 0.0525


def _per_mm(eq):      # the two measured points, joined by a straight line and held flat outside them
    return float(min(0.0543, max(0.0506, 0.0506 + (eq - 14) * (0.0543 - 0.0506) / 11)))
FX_FRACTION = {"wide": 0.71, "normal": 1.36}      # only if the file names the lens but not the 35 mm equivalent
_EQ = re.compile(rb"data\x00\x00\x00\x01.{4}([0-9]{1,3})\x00", re.S)


def lens(video) -> dict | None:
    hit = None; eq = None
    try:
        with open(video, "rb") as fh:
            prev = b""
            while True:
                b = fh.read(8 << 20)
                if not b: break
                buf = prev[-300:] + b; m = _PAT.search(buf)
                if m:
                    hit = m; e = _EQ.search(buf[m.end():m.end() + 80]); eq = int(e.group(1)) if e else None; break
                prev = b
    except OSError:
        return None
    if not hit: return None
    mm = float(hit.group(2))
    kind = "wide" if mm < 3.5 else "normal" if mm < 9.0 else "zoom"
    return {"text": hit.group(0).decode("latin1").strip(), "phone": hit.group(1).decode("latin1").strip() or None, "focal_mm": mm, "kind": kind,
            "equivalent_mm": eq, "fx_fraction": round(_per_mm(eq) * eq, 3) if eq and 8 <= eq <= 200 else FX_FRACTION.get(kind)}
