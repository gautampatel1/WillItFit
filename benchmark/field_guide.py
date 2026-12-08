"""Field guide (instructions + diagrams) bound in front of the path field sheet.

Builds benchmark/WillItFit_field_packet.pdf:
    pages 1-3  field guide: kit, rules, what to measure and where (with diagrams)
    pages 4-5  path field sheet (print one copy per path)

Usage:  python -m benchmark.field_guide
"""

from pathlib import Path

from pypdf import PdfReader, PdfWriter
from reportlab.graphics.shapes import Drawing, Line, PolyLine, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (KeepTogether, ListFlowable, ListItem, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

from . import path_sheet

HERE = Path(__file__).parent
GUIDE = HERE / "_field_guide.pdf"
PACKET = HERE / "WillItFit_field_packet.pdf"

pdfmetrics.registerFont(TTFont("DV", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("DVB", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("DVI", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"))
pdfmetrics.registerFontFamily("DV", normal="DV", bold="DVB", italic="DVI", boldItalic="DVB")

INK = colors.HexColor("#1d2733")
ACCENT = colors.HexColor("#b4372d")
WALL = colors.HexColor("#c9c4bb")
DOOR = colors.HexColor("#8a6a43")

S = {
    "title": ParagraphStyle("t", fontName="DVB", fontSize=16, leading=20, textColor=INK, spaceAfter=4),
    "sub": ParagraphStyle("s", fontName="DV", fontSize=8.5, leading=11, textColor=colors.HexColor("#555555"),
                          spaceAfter=8),
    "h": ParagraphStyle("h", fontName="DVB", fontSize=11, leading=14, textColor=INK, spaceBefore=8, spaceAfter=3,
                        keepWithNext=1),
    "b": ParagraphStyle("b", fontName="DV", fontSize=8.6, leading=11.6, textColor=INK),
    "cap": ParagraphStyle("c", fontName="DVI", fontSize=7.5, leading=9.5, textColor=colors.HexColor("#555555"),
                          spaceBefore=2, spaceAfter=4),
}


def P(text, style="b"):
    return Paragraph(text, S[style])


def bullets(items, numbered=False):
    return ListFlowable([ListItem(P(t), leftIndent=12, value=i + 1 if numbered else None)
                         for i, t in enumerate(items)],
                        bulletType="1" if numbered else "bullet", start=1 if numbered else None,
                        bulletFontName="DV", bulletFontSize=8, leftIndent=12, spaceBefore=1)


# ------------------------------------------------------------------ diagrams


def arrow(d, x1, y1, x2, y2, color=ACCENT, w=1.2, head=4):
    d.add(Line(x1, y1, x2, y2, strokeColor=color, strokeWidth=w))
    import math
    ang = math.atan2(y2 - y1, x2 - x1)
    for (x, y, a) in ((x2, y2, ang), (x1, y1, ang + math.pi)):
        for s in (+0.45, -0.45):
            d.add(Line(x, y, x - head * math.cos(a + s), y - head * math.sin(a + s),
                       strokeColor=color, strokeWidth=w))


def label(d, x, y, text, size=7, color=INK, anchor="start", font="DV"):
    d.add(String(x, y, text, fontName=font, fontSize=size, fillColor=color, textAnchor=anchor))


def doorway_diagram():
    d = Drawing(500, 150)
    for ox, removed in ((0, False), (265, True)):
        # wall (plan view), opening between x=70 and x=160
        d.add(Rect(ox + 5, 50, 65, 26, fillColor=WALL, strokeColor=None))
        d.add(Rect(ox + 160, 50, 65, 26, fillColor=WALL, strokeColor=None))
        d.add(Rect(ox + 70, 59, 4, 8, fillColor=INK, strokeColor=None))   # left stop
        d.add(Rect(ox + 156, 59, 4, 8, fillColor=INK, strokeColor=None))  # right stop
        if not removed:
            d.add(Rect(ox + 74, 76, 6, 66, fillColor=DOOR, strokeColor=None))  # open slab
            label(d, ox + 84, 128, "door opened fully", 6.5, DOOR)
            arrow(d, ox + 80, 84, ox + 156, 84)
            d.add(Line(ox + 156, 67, ox + 156, 88, strokeColor=ACCENT, strokeWidth=0.6, strokeDashArray=[2, 2]))
            label(d, ox + 118, 90, "CLEAR WIDTH", 7, ACCENT, "middle", "DVB")
            label(d, ox + 118, 99, "door face to stop", 6.5, ACCENT, "middle")
        else:
            arrow(d, ox + 74, 84, ox + 156, 84)
            for x in (ox + 74, ox + 156):
                d.add(Line(x, 67, x, 88, strokeColor=ACCENT, strokeWidth=0.6, strokeDashArray=[2, 2]))
            label(d, ox + 115, 90, "CLEAR WIDTH", 7, ACCENT, "middle", "DVB")
            label(d, ox + 115, 99, "stop to stop", 6.5, ACCENT, "middle")
        arrow(d, ox + 232, 50, ox + 232, 76, colors.HexColor("#2f6db5"))
        label(d, ox + 236, 66, "JAMB", 6.5, colors.HexColor("#2f6db5"), font="DVB")
        label(d, ox + 236, 58, "DEPTH", 6.5, colors.HexColor("#2f6db5"), font="DVB")
        label(d, ox + 115, 38, "hallway side (you come from here)", 6.5, colors.grey, "middle")
        label(d, ox + 200, 112, "room side", 6.5, colors.grey, "middle")
        label(d, ox + 115, 12, "DOOR ON HINGES" if not removed else "DOOR REMOVED (or archway)", 8,
              INK, "middle", "DVB")
        label(d, ox + 115, 2, "plan view, looking down from the ceiling", 6, colors.grey, "middle")
    return d


def hallway_diagram():
    d = Drawing(500, 150)
    # hallway along x from 60 to 470, width 50 (y 40..90); door into room at top-left
    d.add(Rect(60, 20, 410, 20, fillColor=WALL, strokeColor=None))            # bottom wall
    d.add(Rect(60, 90, 40, 18, fillColor=WALL, strokeColor=None))             # top wall left of door
    d.add(Rect(170, 90, 300, 18, fillColor=WALL, strokeColor=None))           # top wall right of door
    d.add(Rect(40, 20, 20, 88, fillColor=WALL, strokeColor=None))             # end wall
    d.add(Rect(100, 90, 4, 6, fillColor=INK, strokeColor=None))
    d.add(Rect(166, 90, 4, 6, fillColor=INK, strokeColor=None))
    d.add(Rect(104, 108, 6, 40, fillColor=DOOR, strokeColor=None))           # open door into room
    arrow(d, 210, 40, 210, 90)
    label(d, 216, 68, "P2  HALLWAY WIDTH AT THE TURN", 7.2, ACCENT, font="DVB")
    label(d, 216, 58, "narrowest point near the turn, wall to wall,", 6.5, ACCENT)
    label(d, 216, 49, "skirting boards, radiators and handrails count", 6.5, ACCENT)
    label(d, 178, 130, "P3  bedroom door", 7.2, INK, "start", "DVB")
    label(d, 178, 121, "(its own entry, door fields only)", 6.5, INK, "start")
    d.add(PolyLine([440, 65, 150, 65, 138, 76, 136, 112], strokeColor=colors.HexColor("#2f6db5"),
                   strokeWidth=1.1, strokeDashArray=[4, 3]))
    d.add(Polygon([132, 108, 140, 108, 136, 116], fillColor=colors.HexColor("#2f6db5"), strokeColor=None))
    label(d, 445, 62, "route", 6.5, colors.HexColor("#2f6db5"))
    label(d, 255, 4, "plan view: the hallway is P2 (hallway fields only); the door you turn into is P3",
          6.5, colors.grey, "middle")
    return d


def stair_diagram():
    d = Drawing(500, 205)
    x0, y0, r, t, n = 40, 25, 15, 24, 8
    pts = [0, y0, x0, y0]
    x, y = x0, y0
    for _ in range(n - 1):
        y += r
        pts += [x, y]
        x += t
        pts += [x, y]
    y += r
    pts += [x, y, x + 120, y]
    top_y, x_end = y, x + 120
    d.add(PolyLine(pts, strokeColor=INK, strokeWidth=1.4))
    # nosing line
    d.add(Line(x0, y0 + r, x0 + (n - 2) * t, y0 + (n - 1) * r, strokeColor=colors.grey,
               strokeWidth=0.6, strokeDashArray=[3, 2]))
    # ceilings: lower ceiling ends at a bulkhead, upper ceiling above the top floor
    ceil_lo, bulk_x = y0 + 160, x0 + 4 * t
    d.add(Line(0, ceil_lo, bulk_x, ceil_lo, strokeColor=INK, strokeWidth=1.4))
    d.add(Line(bulk_x, ceil_lo, bulk_x, ceil_lo + 18, strokeColor=INK, strokeWidth=1.4))
    d.add(Rect(0, ceil_lo, bulk_x, 18, fillColor=WALL, strokeColor=None))
    # riser and tread on steps 2 and 3
    arrow(d, x0 + t + 6, y0 + r, x0 + t + 6, y0 + 2 * r)
    label(d, x0 + t + 10, y0 + 1.35 * r, "RISER", 6.8, ACCENT, font="DVB")
    arrow(d, x0 + 2 * t, y0 + 3 * r - 5, x0 + 3 * t, y0 + 3 * r - 5, colors.HexColor("#2f6db5"))
    label(d, x0 + 3 * t + 6, y0 + 3 * r - 9, "TREAD", 6.8, colors.HexColor("#2f6db5"), font="DVB")
    label(d, x0 + 3 * t + 6, y0 + 3 * r - 17, "(nosing to nosing)", 6.2, colors.HexColor("#2f6db5"))
    # headroom at the bulkhead: vertical from the nosing below the bulkhead edge
    hx = bulk_x - 2
    nose_y = y0 + r + (hx - x0) * r / t
    arrow(d, hx, nose_y, hx, ceil_lo, colors.HexColor("#2c8a4b"))
    label(d, hx - 6, (nose_y + ceil_lo) / 2 + 6, "LOWEST", 6.8, colors.HexColor("#2c8a4b"), "end", "DVB")
    label(d, hx - 6, (nose_y + ceil_lo) / 2 - 3, "HEADROOM", 6.8, colors.HexColor("#2c8a4b"), "end", "DVB")
    label(d, hx - 6, (nose_y + ceil_lo) / 2 - 12, "(vertical, from the", 6.2, colors.HexColor("#2c8a4b"), "end")
    label(d, hx - 6, (nose_y + ceil_lo) / 2 - 20, "step's front edge)", 6.2, colors.HexColor("#2c8a4b"), "end")
    # total rise
    arrow(d, x_end - 20, y0, x_end - 20, top_y, colors.HexColor("#7a4fb0"))
    d.add(Line(x0, y0, x_end - 10, y0, strokeColor=colors.HexColor("#7a4fb0"), strokeWidth=0.5,
               strokeDashArray=[2, 2]))
    label(d, x_end - 16, (y0 + top_y) / 2, "TOTAL RISE", 6.8, colors.HexColor("#7a4fb0"), font="DVB")
    label(d, x_end - 16, (y0 + top_y) / 2 - 9, "floor to floor", 6.2, colors.HexColor("#7a4fb0"))
    for i in range(1, n):  # step numbering from the bottom, on each tread
        label(d, x0 + (i - 1) * t + t / 2, y0 + i * r + 2, str(i), 6, colors.grey, "middle")
    label(d, x0 + (n - 2) * t + 30, top_y + 6, "top floor", 6.5, colors.grey)
    label(d, 4, y0 - 10, "bottom floor", 6.5, colors.grey)
    label(d, 250, 2, f"side view of a straight flight ({n} risers shown); step 1 is the lowest", 6.5,
          colors.grey, "middle")
    return d


# ------------------------------------------------------------------ content


def story():
    st = []
    st.append(P("Will It Fit? Field guide", "title"))
    st.append(P("How to measure a delivery path and fill in the path field sheet (pages 4–5). "
                "Print pages 1–3 once; print pages 4–5 once per path.", "sub"))
    st.append(P("We test whether furniture can be carried along real delivery paths. Each path needs "
                "three things: tape measurements of every tight spot (a <b>pinch point</b>), two phone "
                "videos, and carry trials with cardboard boxes. Furniture often clears a door by only "
                "1–3 cm, so <b>a 2 cm mistake can flip the answer</b>. Measure carefully and write down "
                "exactly what you read."))

    st.append(P("What to bring", "h"))
    st.append(bullets([
        "A <b>metal tape measure with a centimetre scale</b>. A laser distance meter helps for stairs and ceilings.",
        "The field sheet (one copy per path), a pen and masking tape.",
        "Two printed <b>ArUco markers</b> (scale markers): print at 100% / “actual size”, glue to cardboard, "
        "measure the black square with the tape and write the value on the back.",
        "Phone set to <b>Most Compatible</b> video (iPhone: Settings › Camera › Formats), 1080p at 30 fps.",
        "Permission from the home owner or building manager.",
    ]))

    st.append(P("Rules for every number", "h"))
    st.append(bullets([
        "<b>Centimetres, one decimal place</b> (for example 78.6). If your tape only has inches, write "
        "inches and mark them “in”; do not convert on site.",
        "<b>Take every measurement twice</b>, lifting the tape and placing it again each time. If the two "
        "readings differ by more than 1 cm, take a third and write it beside them.",
        "<b>Measure the narrowest point.</b> Check at knee, waist and head height and write the smallest.",
        "<b>Measure what the furniture will actually meet:</b> door stops, hinges, handles, skirting boards, "
        "handrails and radiators all count.",
        "Do not round, and do not “fix” a reading that looks odd: write it and add a note.",
    ], numbered=True))

    st.append(P("Top of page 4: path ID and walking order", "h"))
    st.append(bullets([
        "<b>Path ID:</b> H01, H02 … for homes, B01 … for shared buildings, C01 … for campus. Use the same ID "
        "on the sheet, the videos and the photos.",
        "<b>Walking order:</b> follow the route the furniture would take, from outside (street or truck) to "
        "the final room, and number every pinch point in that order: P1, P2, P3 … Write the route in the "
        "box with its turns, for example: <i>P1 front door → P2 hallway (turn left) → P3 bedroom door (door removed)</i>.",
        "A <b>pinch point</b> is any place narrower or lower than the space around it: every door, every "
        "hallway section where you turn, every stair flight, any low beam.",
    ]))

    st.append(KeepTogether([
        P("Doorways: one P number each, door fields only", "h"),
        bullets([
            "<b>Door state:</b> circle how the door will be during the delivery: <i>on hinges</i> (opened "
            "fully), <i>removed</i> (taken off its hinges) or <i>none</i> (archway).",
            "<b>Clear width (as carried):</b> door on hinges: open it fully and measure from the <b>face of "
            "the open door</b> to the <b>door stop</b> on the other side (the thin strip the door closes "
            "against). If the handle sticks into the opening, measure to the handle. Door removed: stop to "
            "stop. Archway: wall to wall.",
            "<b>Frame height:</b> from the floor (top of any threshold strip) to the underside of the top of the frame.",
            "<b>Jamb depth:</b> the thickness of the wall at the door frame, across the frame from one edge to the other.",
        ]),
        Spacer(1, 4), doorway_diagram(),
        P("Red: clear width. Blue: jamb depth. The door stop is the small dark block on each side.", "cap"),
    ]))

    st.append(KeepTogether([
        P("Hallway turns: one P number each, hallway fields only", "h"),
        bullets([
            "Give each hallway section where the furniture turns its own P number. Fill only <b>Hallway "
            "width at the turn</b> and, if needed, <b>Lowest ceiling in the turn</b>.",
            "<b>Hallway width:</b> wall to wall at the narrowest point near the turn, including skirting "
            "boards, radiators and handrails.",
            "<b>Lowest ceiling:</b> only if something in the turn is lower than the door heads (a beam, a "
            "soffit, a hanging light). Measure from the floor to its lowest point.",
            "Turning from a hallway into a door is <b>two</b> pinch points: the hallway, then the door. "
            "Turning from one hallway into another is two hallway entries.",
        ]),
        Spacer(1, 4), hallway_diagram(),
    ]))

    st.append(KeepTogether([
        P("Stairs: page 5, one block per straight flight", "h"),
        bullets([
            "<b>Number of risers:</b> count the vertical steps you climb from the bottom floor to the top "
            "floor, including the last step up onto the top floor.",
            "<b>Open or enclosed:</b> <i>open</i> if the ceiling over the stairs opens up to the floor above "
            "at some point (as in the drawing); <i>enclosed</i> if a sloped ceiling runs above the stairs "
            "the whole way (typical walk-up stairwell).",
            "<b>Riser height:</b> vertical, top of one step to top of the next. Measure <b>steps 2, 6 and "
            "10</b> counting from the bottom (the first and last steps are often different). Fewer than 10 "
            "steps: use step 2, the middle step and the second-to-last, and write which ones.",
            "<b>Tread depth:</b> horizontal, from the front edge (nosing) of one step to the front edge of "
            "the next, on the same steps.",
            "<b>Total rise:</b> vertical, bottom floor to top floor (a laser is easiest, or tape held plumb "
            "beside the flight).",
            "<b>Width between handrails:</b> the narrowest clear width across the stairs, handrail to "
            "handrail or handrail to wall, measured at handrail height.",
            "<b>Lowest headroom:</b> vertical, from the front edge of a step up to the ceiling above it, "
            "where it is lowest (usually where the ceiling of the floor above begins).",
            "<b>Landing or turn in the middle:</b> fill one block per straight flight (use a second copy of "
            "page 5) and sketch the landing with its length and width in Notes.",
        ]),
        Spacer(1, 4), stair_diagram(),
    ]))

    st.append(P("Captures: tick each on page 5 when done", "h"))
    st.append(bullets([
        "<b>Markers:</b> tape a marker flat on a wall next to each pinch point, at chest height, facing the "
        "direction you walk. Move them along as you go if you only have two.",
        "<b>Photos:</b> one of every pinch point, straight on, whole opening in frame, with the tape "
        "stretched across it if you can.",
        "<b>Plain video:</b> start outside P1 and walk the route slowly (about one step per second), phone at "
        "chest height, held sideways. <b>Stop for 2 seconds facing each pinch point</b> with the whole "
        "opening, the floor and the top in view. Before starting, press and hold on the screen to lock "
        "focus and exposure. Keep people out of the shot.",
        "<b>Short video:</b> the same route at a normal walk, under 30 seconds.",
        "<b>LiDAR scan</b> (Light Detection and Ranging; iPhone Pro only): scan the route in a "
        "room-scanning app and export the file.",
        "<b>File names:</b> H01_video, H01_short, H01_P1 photo, and so on.",
    ]))

    st.append(P("Proxy trials: after you get the box sizes for this path", "h"))
    st.append(bullets([
        "Send Gautam photos of the filled sheet. He replies with 2–3 box sizes chosen for this path: one "
        "right at the limit, one just under, one just over.",
        "Cut the boxes from cardboard, tape every edge and add a brace inside so they cannot flex. "
        "<b>Measure each box once it is built</b> and write its real size: the trial is compared with the box "
        "you actually carried.",
        "Carry each box along the whole route, outside to the final room. Allowed: tilting, standing it on "
        "end, pivoting. Not allowed: bending or squashing the box, removing anything except doors.",
        "<b>Pass:</b> it reaches the final room with no more than light brushing contact. <b>Fail:</b> it "
        "cannot get past a pinch point after 3 tries or 5 minutes.",
        "Write the maneuver that worked (<i>flat, on side, on end, tilted, hook</i>), the tightest pinch "
        "point (or where it failed), the number of attempts and the photo number of the tightest moment.",
    ]))

    st.append(P("Common mistakes", "h"))
    tbl = Table([
        [P("<b>Mistake</b>"), P("<b>Do this instead</b>")],
        [P("Measuring the door frame with the door closed"), P("Open the door fully and measure door face to stop")],
        [P("Measuring a hallway at one height"), P("Check knee, waist and head height; skirting boards and handrails narrow it")],
        [P("Rounding to whole centimetres or inches"), P("Write one decimal place, exactly as read")],
        [P("No marker in the video, or no pause at pinch points"), P("Marker next to every pinch point; stop 2 s facing each one")],
        [P("Pinch points out of order"), P("Number them in walking order and write the route at the top")],
        [P("Writing the planned box size in the trial table"), P("Measure and write the box as built")],
    ], colWidths=[2.6 * inch, 4.4 * inch])
    tbl.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b9b9b9")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeae4")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    st.append(tbl)

    st.append(P("When you are done", "h"))
    st.append(bullets([
        "Photograph both sheet pages flat, in good light, with every number readable, and send them with the "
        "pinch-point photos to Gautam.",
        "Send the videos to Gautam directly (AirDrop or a shared folder). They are large and go straight to "
        "the computer that builds the 3D models.",
        "Keep the project within the team for now: no posting photos or results publicly.",
    ]))
    return st


def footer(canv, doc):
    canv.saveState()
    canv.setFont("DV", 7)
    canv.setFillColor(colors.grey)
    canv.drawString(0.6 * inch, 0.4 * inch, "Will It Fit? field guide · CS 5330 term project")
    canv.drawRightString(letter[0] - 0.6 * inch, 0.4 * inch, f"page {doc.page}")
    canv.restoreState()


def main():
    doc = SimpleDocTemplate(str(GUIDE), pagesize=letter, leftMargin=0.6 * inch, rightMargin=0.6 * inch,
                            topMargin=0.55 * inch, bottomMargin=0.65 * inch,
                            title="Will It Fit? field guide")
    doc.build(story(), onFirstPage=footer, onLaterPages=footer)
    path_sheet.main()
    w = PdfWriter()
    for f in (GUIDE, path_sheet.OUT):
        for page in PdfReader(str(f)).pages:
            w.add_page(page)
    w.add_metadata({"/Title": "Will It Fit? field packet"})
    with open(PACKET, "wb") as fh:
        w.write(fh)
    GUIDE.unlink()
    n = len(PdfReader(str(PACKET)).pages)
    print(f"-> {PACKET} ({n} pages)")


if __name__ == "__main__":
    main()
