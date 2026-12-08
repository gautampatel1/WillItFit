"""Standard sizes in United States homes, used as a reference for a reconstruction.

Two uses:
  1. Scale. A video has no ruler in it, so its real-world size is set from things whose size is
     standard. Each standard gives a range the scale must lie in; the more ranges agree, the more the
     size can be trusted.
  2. Plausibility. A doorway 45 cm wide or a hallway 60 cm wide is not something a US home contains,
     so a reconstruction that shows one is flagged for a tape measure rather than believed.

Sources: International Residential Code (IRC), which most US states adopt with local changes
(hallway and stair width at least 36 in, ceilings at least 7 ft, stair risers at most 7 3/4 in, treads at
least 10 in, stair headroom at least 6 ft 8 in), and the standard sizes interior doors are sold in
(80 in tall; 24, 28, 30, 32, 34 and 36 in wide). These are limits and catalogue sizes, not
measurements of the user's home: they can catch a gross error, not a 2 cm one.
"""
from __future__ import annotations

IN = 2.54
DOOR_HEIGHT_CM = 80 * IN                    # 203.2: the standard door, and the height the scale is set from
DOOR_HEIGHT_RANGE = (78 * IN, 82 * IN)      # clear opening under the head, allowing for the stop and flooring
DOOR_LEAVES_IN = (24, 28, 30, 32, 34, 36)   # widths interior and entry doors are sold in
HALL_MIN_CM = 36 * IN                       # 91.4 (IRC)
CEILING_RANGE = (7 * 12 * IN, 10.8 * 12 * IN)   # 213 (IRC minimum) to about 330
COMMON_CEILINGS_CM = (8 * 12 * IN, 9 * 12 * IN, 10 * 12 * IN)
PHONE_HEIGHT_RANGE = (105.0, 175.0)         # a phone held by a walking adult
RISER_MAX_CM, TREAD_MIN_CM = 7.75 * IN, 10 * IN
STAIR_HEADROOM_CM = 80 * IN
MODEL_SCALE_RANGE = (0.88, 1.12)            # the reconstruction's own size estimate is usually within 12%


def measured():
    """Sizes measured in real US homes (benchmark/us_home_stats.json, made by zind_stats.py), or None.
    Used only when it covers enough homes to mean something."""
    import json
    from pathlib import Path
    f = Path(__file__).resolve().parents[2] / "benchmark" / "us_home_stats.json"
    try:
        j = json.loads(f.read_text())
        return j if j.get("homes", 0) >= 100 and j.get("sizes_cm") else None
    except Exception:
        return None


def source_text() -> str:
    m = measured()
    code = "the International Residential Code (hallways at least 36 inches wide, ceilings at least 7 feet) and the sizes doors are sold in (80 inches tall; 24 to 36 inches wide)"
    return code + (f", plus doors, ceilings and hallways measured in {m['homes']:,} real US homes (Zillow Indoor Dataset; academic use only)" if m else "")


def door_clear_range(leaf_in: float):
    """Clear opening of a door of this nominal width: with the door still hanging and open at a right
    angle (narrowest), to taken off its hinges (widest)."""
    return leaf_in * IN - 7.0, leaf_in * IN - 1.5


def nearest_door(width_cm: float):
    """The standard door a measured clear opening most likely is. Returns (leaf_in, (lo, hi), inside)."""
    best = min(DOOR_LEAVES_IN, key=lambda L: abs(width_cm - sum(door_clear_range(L)) / 2))
    lo, hi = door_clear_range(best)
    return best, (lo, hi), bool(lo - 1.0 <= width_cm <= hi + 1.0)


def scale_checks(scale: float, door_head_raw=None, ceiling_raw=None, camera_height_raw=None) -> list:
    """Every reference that can say something about the scale: the range of scales it allows and
    whether the chosen scale is inside it. Raw values are in the reconstruction's own units."""
    out = []

    def add(cue, raw, lo_cm, hi_cm, what):
        if raw is None or not raw > 0: return
        lo, hi = lo_cm / raw, hi_cm / raw; val = raw * scale
        out.append(dict(cue=cue, low=round(lo, 3), high=round(hi, 3), value_cm=round(val, 1), ok=bool(lo <= scale <= hi),
                        text=f"{what} comes out at {val:.0f} cm; expected {lo_cm:.0f} to {hi_cm:.0f} cm"))

    add("door height", door_head_raw, *DOOR_HEIGHT_RANGE, "the door openings' height")
    m = measured(); c = (m or {}).get("sizes_cm", {}).get("ceiling")
    add("ceiling height", ceiling_raw, *((c["p1"], c["p99"]) if c else CEILING_RANGE), "the ceiling height")
    add("phone height", camera_height_raw, *PHONE_HEIGHT_RANGE, "the height the phone was held at")
    out.append(dict(cue="reconstruction's own size", low=MODEL_SCALE_RANGE[0], high=MODEL_SCALE_RANGE[1], value_cm=None,
                    ok=bool(MODEL_SCALE_RANGE[0] <= scale <= MODEL_SCALE_RANGE[1]),
                    text=f"sizes were multiplied by {scale:.2f}; the reconstruction's own estimate is usually within 12%"))
    return out


def fallback_scale(ceiling_raw=None, camera_height_raw=None):
    """With no door to measure from: the scale closest to the reconstruction's own that keeps the ceiling
    and the phone height inside what a US home and a walking adult allow. None if they cannot agree."""
    lo, hi = MODEL_SCALE_RANGE
    if ceiling_raw and ceiling_raw > 0: lo, hi = max(lo, CEILING_RANGE[0] / ceiling_raw), min(hi, CEILING_RANGE[1] / ceiling_raw)
    if camera_height_raw and camera_height_raw > 0: lo, hi = max(lo, PHONE_HEIGHT_RANGE[0] / camera_height_raw), min(hi, PHONE_HEIGHT_RANGE[1] / camera_height_raw)
    if lo > hi: return None
    return float(min(max(1.0, lo), hi))


def check_places(marks, tight_at_m=None) -> list:
    """Compare every doorway and corridor on the route with the standards. Each finding:
    kind, at_m, level ('ok', 'note' or 'check'), text, and for doors the nearest standard size."""
    out = []; M = (measured() or {}).get("sizes_cm", {}); n_homes = (measured() or {}).get("homes")
    doors_at = [mk["at_m"] for mk in marks if mk["kind"] == "doorway" and mk.get("at_m") is not None]
    for mk in marks:
        w = mk.get("width"); at = mk.get("at_m")
        if w is None or at is None: continue
        if mk["kind"] == "corridor" and any(abs(at - d) < 1.3 for d in doors_at): continue    # that narrowing is the doorway itself, not a hallway
        tight = tight_at_m is not None and abs(tight_at_m - at) < 1.1
        if mk["kind"] == "doorway" and mk.get("by") == "walls": continue      # a narrowing between walls or furniture, not necessarily a door
        if mk["kind"] == "doorway":
            leaf, (lo, hi), inside = nearest_door(w)
            f = dict(kind="doorway", at_m=round(at, 1), width=round(w), door_in=leaf, tight=tight)
            if w < door_clear_range(DOOR_LEAVES_IN[0])[0] - 2:
                f.update(level="check", text=f"Doorway at {at:.1f} m reads {w:.0f} cm wide, narrower than the smallest standard door (24 inch, about {door_clear_range(24)[0]:.0f} to {door_clear_range(24)[1]:.0f} cm clear). The video may be reading it too narrow, or something is standing in it.")
            elif w > door_clear_range(DOOR_LEAVES_IN[-1])[1] + 4:
                f.update(level="note", text=f"Opening at {at:.1f} m reads {w:.0f} cm wide, wider than a standard single door: probably a double door or an open archway.")
            else:
                f.update(level="ok", text=f"Doorway at {at:.1f} m reads {w:.0f} cm wide: within the range of standard doors (closest size: {leaf}-inch, {lo:.0f} to {hi:.0f} cm clear).")
            dw = M.get("door_width")
            if dw and f["level"] == "ok":       # where it sits among doors measured in real homes
                if w < dw["p5"]: f.update(level="note", text=f["text"][:-1] + f", but narrower than 95% of the doors measured in {n_homes:,} US homes (their median is {dw['p50']:.0f} cm).")
                else: f["text"] = f["text"][:-1] + f"; doors measured in {n_homes:,} US homes are mostly {dw['p5']:.0f} to {dw['p95']:.0f} cm."
            out.append(f)
        elif mk["kind"] == "corridor":
            f = dict(kind="corridor", at_m=round(at, 1), width=round(w), tight=tight)
            if w < HALL_MIN_CM - 6:
                f.update(level="check", text=f"Passage at {at:.1f} m reads {w:.0f} cm wide, under the {HALL_MIN_CM:.0f} cm (36 inch) minimum the building code sets for hallways. Furniture or boxes may be standing in it, or the video is reading it too narrow.")
            else:
                f.update(level="ok", text=f"Passage at {at:.1f} m reads {w:.0f} cm wide: at or above the {HALL_MIN_CM:.0f} cm (36 inch) code minimum.")
            hw = M.get("hallway_width")
            if hw: f["text"] = f["text"][:-1] + f"; hallways measured in {n_homes:,} US homes are mostly {hw['p5']:.0f} to {hw['p95']:.0f} cm wide."
            out.append(f)
    return out


def summary(checks, places) -> dict:
    """One plain verdict on how well the reconstruction agrees with standard home sizes."""
    bad_scale = [c for c in checks if not c["ok"]]; bad_place = [p for p in places if p["level"] == "check"]
    n = len(checks) + len(places); ok = n - len(bad_scale) - len(bad_place)
    if not bad_scale and not bad_place: level, text = "good", f"All {n} checks agree with standard US home sizes."
    elif any(p.get("tight") for p in bad_place) or len(bad_scale) >= 2: level, text = "poor", f"{ok} of {n} checks agree with standard US home sizes. Measure the flagged spot with a tape before relying on this verdict."
    else: level, text = "fair", f"{ok} of {n} checks agree with standard US home sizes."
    return dict(level=level, text=text, agree=ok, total=n)
