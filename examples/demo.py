"""Demo: a borderline sofa delivery, judged by each baseline and by the uncertainty-aware check.

Scenario (numbers are illustrative, typical US sizes):
  Sofa 200 x 76 x 86 cm (length x depth x height), dimensions from the product listing.
  1. Front door: 36 x 80 in frame (91.4 x 203.2 cm), door left on its hinges.
  2. Hallway (105 cm wide) turning into a bedroom door: 32 in frame with the door taken
     off (78.7 cm clear width), door head at 203.2 cm. The sofa must stand on end to turn.

Measurement uncertainty (1-sigma) per capture method. These are ASSUMPTIONS until the
benchmark measures real reconstruction error at pinch points:
  tape measure 0.3 cm, phone LiDAR 1.0 cm, plain phone video 3.0 cm, listing 0.7 cm.

Run:  python -m examples.demo
"""

from willitfit import Box, Doorway, HallwayTurn, Measurement, Path
from willitfit import baselines, clearance_margin, probability_of_fit, rank_measurements

LISTING_SD = 0.7
CAPTURE_SD = {"tape measure": 0.3, "phone LiDAR": 1.0, "plain video": 3.0}


def build(sd: float):
    M = lambda name, mean: Measurement(mean, sd, name)  # noqa: E731 (path measurements)
    sofa = Box(Measurement(200.0, LISTING_SD, "sofa_length"),
               Measurement(76.0, LISTING_SD, "sofa_depth"),
               Measurement(86.0, LISTING_SD, "sofa_height"), name="sofa")
    path = Path([
        Doorway(M("front_door_frame_width", 91.4), M("front_door_frame_height", 203.2),
                name="front door"),
        HallwayTurn(M("hallway_width", 105.0), M("bedroom_door_clear_width", 78.7),
                    M("bedroom_door_head_height", 203.2), name="hallway into bedroom"),
    ], name="front door to bedroom")
    return sofa, path


def main():
    sofa, path = build(0.0)
    print("=" * 72)
    print(f"Object: {sofa.name}   Path: {path.name}")
    print("=" * 72)
    print(f"Rule of thumb (measuring guides): {'FITS' if baselines.rule_of_thumb(path, sofa) else 'WILL NOT FIT'}")
    print(f"Deterministic geometry:           {'FITS' if baselines.deterministic(path, sofa) else 'WILL NOT FIT'}"
          f"   (clearance margin {clearance_margin(path, sofa):+.1f} cm)")
    print()
    print("Uncertainty-aware verdict by capture method:")
    for method, sd in CAPTURE_SD.items():
        s, p = build(sd)
        r = probability_of_fit(p, s)
        segs = "  ".join(f"{k}={v:.2f}" for k, v in r.items() if k != "P(fit)")
        print(f"  {method:<13} sd={sd:.1f} cm   P(fit)={r['P(fit)']:.2f}   [{segs}]")
    print()
    s, p = build(CAPTURE_SD["plain video"])
    print("Plain video: which measurement to re-take first (share of verdict uncertainty):")
    for row in rank_measurements(p, s, n=8000)[:5]:
        print(f"  {row['measurement']:<28} {row['share']*100:5.1f}%")
    print("=" * 72)


if __name__ == "__main__":
    main()
