"""Printable 2-page field sheet for one path: measurements, captures and trials.

Fill it in by hand on site, photograph both pages and send them; the numbers go into
pinch_points.csv and trials.csv from the photo.

Usage:  python -m benchmark.path_sheet   -> benchmark/WillItFit_path_sheet.pdf
"""

from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

OUT = Path(__file__).with_name("WillItFit_path_sheet.pdf")
W, H = letter
M = 0.55 * inch


def box_row(c, y, label, cells, hint="", h=17):
    """A label followed by empty boxes; returns the next y."""
    c.setFont("Helvetica", 8.5)
    c.drawString(M, y + 5, label)
    x = M + 2.3 * inch
    for cw, title in cells:
        c.rect(x, y, cw, h)
        if title:
            c.setFont("Helvetica", 6)
            c.setFillGray(0.45)
            c.drawString(x + 2, y + h - 7, title)
            c.setFillGray(0)
        x += cw + 4
    if hint:
        c.setFont("Helvetica-Oblique", 6.5)
        c.setFillGray(0.4)
        c.drawString(x + 2, y + 5, hint)
        c.setFillGray(0)
    return y - h - 4


def heading(c, y, text, sub=""):
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(M, y, text)
    if sub:
        c.setFont("Helvetica-Oblique", 7.5)
        c.setFillGray(0.35)
        c.drawString(M + c.stringWidth(text, "Helvetica-Bold", 10.5) + 8, y, sub)
        c.setFillGray(0)
    c.setLineWidth(0.6)
    c.line(M, y - 4, W - M, y - 4)
    c.setLineWidth(1)
    return y - 22


TWO = [(52, "reading 1"), (52, "reading 2")]


def page1(c):
    y = H - M
    c.setFont("Helvetica-Bold", 14)
    c.drawString(M, y, "Will It Fit?  Path field sheet")
    c.setFont("Helvetica", 8)
    c.drawRightString(W - M, y, "all lengths in cm  |  sheet page 1 of 2")
    y -= 22
    y = box_row(c, y, "Path ID / date / place", [(60, "path ID"), (70, "date"), (190, "place (home, building, campus)")])
    y = box_row(c, y, "Phone / marker size", [(130, "phone model"), (90, "marker black square cm")])
    c.setFont("Helvetica", 8.5)
    c.drawString(M, y + 4, "Walking order (e.g. P1 front door  ->  P2 hallway turn left  ->  P3 bedroom door, door removed):")
    y -= 4
    c.rect(M, y - 26, W - 2 * M, 26)
    y -= 46

    for pid in ("P1", "P2", "P3"):
        y = heading(c, y, f"{pid}  Doorway or hallway turn", "circle one; tape every value twice")
        y = box_row(c, y, "Door clear width (as carried)", TWO, "jamb to open slab, or jamb to jamb if door off")
        y = box_row(c, y, "Door state", [(110, "on hinges / removed / none")])
        y = box_row(c, y, "Frame height (floor to head)", TWO)
        y = box_row(c, y, "Jamb depth (wall thickness)", TWO)
        y = box_row(c, y, "Hallway width at the turn", TWO, "only for a turn; narrowest point, wall to wall")
        y = box_row(c, y, "Lowest ceiling in the turn", TWO, "only if lower than the door head")
        y -= 6

    c.setFont("Helvetica-Oblique", 7)
    c.setFillGray(0.4)
    c.drawString(M, M - 10, "More pinch points? Use a second copy of page 1 and number them P4, P5 ...")
    c.setFillGray(0)
    c.showPage()


def page2(c):
    y = H - M
    c.setFont("Helvetica-Bold", 12)
    c.drawString(M, y, "Stairs, captures and trials")
    c.setFont("Helvetica", 8)
    c.drawRightString(W - M, y, "sheet page 2 of 2")
    y -= 24
    y = heading(c, y, "Stairs (if any)", "straight flight; one sheet per flight")
    y = box_row(c, y, "Number of risers / type", [(60, "risers"), (130, "open or enclosed ceiling")])
    y = box_row(c, y, "Riser height: steps 2, 6, 10", [(52, "step 2"), (52, "step 6"), (52, "step 10")])
    y = box_row(c, y, "Tread depth: steps 2, 6, 10", [(52, "step 2"), (52, "step 6"), (52, "step 10")])
    y = box_row(c, y, "Total rise, floor to floor", TWO, "laser or tape down the stairwell")
    y = box_row(c, y, "Width between handrails", TWO)
    y = box_row(c, y, "Lowest headroom", TWO, "vertical, from a step's front edge to the ceiling")
    y -= 4
    y = heading(c, y, "Captures", "tick when done; marker taped up near each pinch point")
    for label in ("Photo of every pinch point", "Plain video, slow walk, 2 s pause per pinch point",
                  "Short video, under 30 s", "LiDAR scan (iPhone Pro only)"):
        c.rect(M, y, 11, 11)
        c.setFont("Helvetica", 8.5)
        c.drawString(M + 18, y + 2, label)
        y -= 17
    y -= 6
    y = heading(c, y, "Proxy trials", "box sizes come from Gautam after you send this sheet")
    cols = [("proxy", 52), ("built size L x D x H", 130), ("door on/off", 52), ("pass/fail", 48),
            ("maneuver", 78), ("tightest P#", 52), ("attempts", 46), ("photo#", 46)]
    x = M
    c.setFont("Helvetica-Bold", 7)
    for name, w in cols:
        c.drawString(x + 2, y + 3, name)
        x += w
    y -= 2
    for _ in range(8):
        x = M
        for _, w in cols:
            c.rect(x, y - 18, w, 18)
            x += w
        y -= 18
    y -= 12
    c.setFont("Helvetica", 8.5)
    c.drawString(M, y, "Notes (anything unusual: handrail, radiator, door closer, low light fixture):")
    c.rect(M, y - 52, W - 2 * M, 46)
    c.setFont("Helvetica-Oblique", 7)
    c.setFillGray(0.4)
    c.drawString(M, M - 10, "Maneuver words: flat, on side, on end, tilted, hook. Stop after 5 minutes or 3 failed tries.")
    c.setFillGray(0)
    c.showPage()


def main():
    c = canvas.Canvas(str(OUT), pagesize=letter)
    c.setTitle("Will It Fit? path field sheet")
    page1(c)
    page2(c)
    c.save()
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
