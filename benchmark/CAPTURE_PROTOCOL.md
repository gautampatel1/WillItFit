# Benchmark capture and trial protocol (v0.2)

The benchmark's value is ground truth from physically carrying objects through real paths.
Follow this protocol exactly so every path is comparable. One path takes about 75 minutes
for one person. Trials are SOLO with lightweight cardboard proxies, so they test geometry
only (no carrier bodies); say so in the report.

## Before you go
- Permission recorded in `paths.csv` (building contact or home owner, date granted).
- Proxies built (see "Proxies" below) and labelled with their `product_id`.
- Phone charged; for LiDAR captures use an iPhone Pro or iPad Pro.
- Tape measure (metal, cm), laser distance meter if available, masking tape, pen.
- Two printed ArUco markers (`aruco_marker_18cm_letter.pdf`, print at 100% / "actual
  size", glued to cardboard so they stay flat). Measure the printed black square with a
  ruler and write the value on the back; it is the `--marker-cm` value.
- iPhone video format set to Most Compatible (H.264), 1080p 30 fps.

## 0. Place the scale markers
Tape a marker flat on a wall or door next to each pinch point you will film, at chest
height, facing the walking direction. Move it along as you go if you only have two.

## 1. Mark the pinch points
Walk the path from entrance to target room. Put a numbered masking-tape tag at every
pinch point: each doorway, each turn, each stair section and landing, any low beam or
soffit. Tag IDs are `P1`, `P2`, ... in walking order.

## 2. Ground-truth measurements (tape / laser)
Record in `pinch_points.csv`, two readings each, by two different people where possible:
- Doorway: frame width (jamb to jamb), clear width with door open 90 deg, frame height,
  slab thickness, stop depth, hinge side.
- Turn: width of each arm at the corner, lowest overhead height in the turn.
- Stairs (for the stair model, next milestone): width between railings and between walls,
  riser height, tread depth, number of steps, landing length and width, headroom measured
  vertically from the nosing line at top, middle and bottom.

## 3. Phone captures (three per path)
1. **LiDAR scan** with a room-scanning app; export the mesh (.obj or .usdz).
2. **Plain video**, 1080p or higher, slow walk along the path, ~1 m/s, camera at chest
   height, pausing 2 s facing each tagged pinch point.
3. **Short video**: the same, but under 30 s total (the "casual user" condition).
Name files `<path_id>_<lidar|video|short>.<ext>`. Do not film people's faces; avoid
personal items or blur them before release.

## 4. Physical trials
Size the proxies for this path first: `python -m benchmark.size_proxies benchmark/paths/<ID>.json`
(after the tape values are in `pinch_points.csv`). Cut 2-3 boxes at margins -3, 0 and +3 cm.
For each proxy:
- Carry it through alone (it is cardboard; it is light). Allowed maneuvers: tilt, stand on end, pivot. Not allowed:
  removing building parts other than doors, forcing or bending a rigid proxy.
- Stop after 5 minutes or 3 failed attempts at the same pinch point.
- Record in `trials.csv`: outcome (pass / fail), the pinch point where it failed or was
  tightest, the maneuver used, whether the door was on or off, and a photo of the
  tightest moment.

## Proxies
- Cut from cardboard to the **published** dimensions of real products, as boxes
  (length x depth x height). Brace with tape so they do not flex.
- Pick products so each path has at least one **borderline** proxy: within about 3 cm of
  the limit by tape measurement. Easy cases make every method look good.
- For innovation 5, use one real foam mattress (record its compressed dimensions).

## Data handling
- Raw captures stay in the team's private Drive folder until the provisional patent
  filing; the released benchmark contains only de-identified meshes, measurements and
  trial labels.
- Every trial row has a date; keep photos in `photos/<path_id>/`.

## 5. Hook trial (profile proxy, one session, about 30 minutes)
This single trial tests the project's most surprising prediction, so run it carefully and
film it.

- **Proxy:** the PR03 loveseat profile proxy built from `proxies/PR03_proxy.pdf`
  (check its built dimensions against the sheet first).
- **Door:** an interior door with clear width between **70 and 80 cm** with the door open
  (a 32 in door left on its hinges is about 74 cm; a 30 in door taken off is about 73 cm).
  Measure the clear width and jamb depth with tape and record them in `pinch_points.csv`.
- **Prediction:** the rule of thumb (diagonal depth 82.5 cm > door) says it **will not fit**.
  Our planner says it **fits when stood on end and hooked**: back edge through first,
  then rotating the seat block around the latch-side jamb.
- **Procedure:**
  1. Attempt A, lengthwise (the way guides describe): carry it horizontally, rolled to
     its narrowest. Record pass or fail.
  2. Attempt B, on end: stand it on one side panel (length vertical), and hook it through.
     Up to 3 attempts, 5 minutes. Record pass or fail and film from inside the room.
  3. Repeat with a door 4 to 6 cm narrower if one is available, to bracket the limit.
- Record each attempt as a row in `trials.csv` with the maneuver ("lengthwise" or "hook").
