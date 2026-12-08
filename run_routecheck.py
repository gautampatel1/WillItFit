"""Run the long-route check on data/routes/parking_old and save the result."""
import json, time
from willitfit import app_video as av
out = {}
secs, scales, own, rel = av.route_scales("routes/parking_old")
out["door_scale_per_section"] = own; out["relative_scale_between_sections"] = rel
out["scale_used"] = [(s, h["detail"]) for s, h in scales]
for dims, label in (([165, 18, 99], "trial box"), ([160, 50, 96], "dresser")):
    t = time.time(); c = av.check_route("routes/parking_old", dims, label, True)
    c.pop("map_png", None); c["seconds"] = round(time.time() - t); out[label] = c
json.dump(out, open("data/routes/parking_old/check_result.json", "w"), indent=1, default=float)
print("done")
