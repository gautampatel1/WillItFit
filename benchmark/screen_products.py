"""Screen the product list against standard US openings to choose borderline proxies.

For each product (as a box) and each standard opening, print the clearance margin in cm:
how much bigger the object could be on every dimension and still pass (negative = how
much too big). Products within about +/-3 cm of an opening that teammates actually have
are the borderline cases the benchmark needs. Also prints a cardboard cut list.

Usage:  python -m benchmark.screen_products
"""

import csv
from pathlib import Path

from willitfit import Box, Doorway, HallwayTurn, Path as Route, clearance_margin

IN = 2.54
OPENINGS = {
    "32in door, on hinges": Route([Doorway(32 * IN, 80 * IN)]),
    "32in door, removed": Route([Doorway(32 * IN, 80 * IN, door_removed=True)]),
    "36in door, on hinges": Route([Doorway(36 * IN, 80 * IN)]),
    "36in hall -> 32in door (off)": Route([HallwayTurn(36 * IN, (32 - 2 * 0.5) * IN, 80 * IN)]),
    "42in hall -> 36in door (off)": Route([HallwayTurn(42 * IN, (36 - 2 * 0.5) * IN, 80 * IN)]),
}


def main():
    rows = list(csv.DictReader(open(Path(__file__).with_name("products.csv"))))
    names = list(OPENINGS)
    print("Clearance margin in cm (positive = fits with that much to spare)\n")
    print(f"{'product':<38}" + "".join(f"{n[:16]:>18}" for n in names))
    for r in rows:
        obj = Box(float(r["length_cm"]), float(r["depth_cm"]), float(r["height_cm"]))
        m = [clearance_margin(OPENINGS[n], obj) for n in names]
        label = f"{r['product_id']} {r['product_name']}"[:37]
        print(f"{label:<38}" + "".join(f"{x:>+18.1f}" for x in m))
    print("\nCardboard cut list (box proxy = 6 panels; tape edges, brace the long faces)")
    for r in rows:
        L, D, H = (float(r[k]) for k in ("length_cm", "depth_cm", "height_cm"))
        print(f"  {r['product_id']}: 2 x {L:.0f}x{D:.0f}, 2 x {L:.0f}x{H:.0f}, 2 x {D:.0f}x{H:.0f} cm"
              f"   (cardboard area {2*(L*D+L*H+D*H)/1e4:.1f} m^2)")


if __name__ == "__main__":
    main()
