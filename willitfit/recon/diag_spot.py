"""Save what the app sees at the tightest spot of each section, to look at by eye.
    python -m willitfit.recon.diag_spot ROUTE W D H      ->  data/eval/diag/ROUTE_secN_{map,plan,tight}.jpg/png + .json
"""
import base64, json, sys
from pathlib import Path


def main():
    from .. import app_video as av
    rid = sys.argv[1]; dims = [float(x) for x in sys.argv[2:5]]; out = Path("data/eval/diag"); out.mkdir(parents=True, exist_ok=True)
    for s in sorted((av.DATA / rid).glob("sec*")):
        sid = f"{rid}/{s.name}"; tag = rid.replace("/", "_") + "_" + s.name
        try:
            c = av.check(sid, dims, "Item", True)
            for k in ("map_png", "map_jpg"):
                v = c.get(k)
                if isinstance(v, str) and len(v) > 200: (out / f"{tag}_{k}.png").write_bytes(base64.b64decode(v))
            for i, card in enumerate(c.get("walk") or []):
                if card.get("jpg") and (card.get("tight") or i < 1): (out / f"{tag}_{'tight' if card.get('tight') else 'card' + str(i)}.jpg").write_bytes(base64.b64decode(card["jpg"]))
            slim = {k: c.get(k) for k in ("verdict", "margin", "limited_by", "scale", "route_m", "capture_warnings", "steps", "two_models")}; slim["keys"] = sorted(c.keys())
            slim["cards"] = [{k: x.get(k) for k in ("title", "text", "at_m", "tight")} for x in (c.get("walk") or [])]
            (out / f"{tag}.json").write_text(json.dumps(slim, indent=1, default=float)); print(tag, slim["verdict"], slim["margin"], flush=True)
        except Exception as e:
            print(tag, "failed", type(e).__name__, e, flush=True)
    (out / "finished.txt").write_text("done")


if __name__ == "__main__":
    main()
