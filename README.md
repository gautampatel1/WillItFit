# Will It Fit?

Uncertainty-aware furniture passability through real delivery paths.
CS 5330 Pattern Recognition and Computer Vision, Northeastern University, Fall 2026.
Team: Gautam Patel, Sanidhya Chimurkar, Ritik Mota, Ankita Samantaray. Instructor: Akram Bayat.

Given a delivery path (doors, hallway turns, and later stairs) and a product's dimensions,
predict whether the item can be carried through, with a probability that reflects how
precisely the path was measured, and say which measurement to re-take when unsure.

## Layout
```
willitfit/geometry.py      exact passability geometry (doorway, right-angle turn, paths)
willitfit/uncertainty.py   Monte Carlo P(fit), clearance margin, measurement ranking
willitfit/baselines.py     rule-of-thumb and deterministic baselines
willitfit/profile.py       sofa side-profile model calibrated to the listing's diagonal depth
willitfit/planner2d.py     general 2D motion planner (any polygon object, any free space)
willitfit/stairs.py        stairs: side-view scenes, building-code stair prior, StairFlight segment
willitfit/doorturn.py      hallway -> side door turn solved with a room behind the door
willitfit/runner.py        path spec + tape or reconstruction measurements -> verdicts CSV
willitfit/evaluate.py      failure study: false-fit rate, abstain-and-rescan, calibration
willitfit/simulate.py      simulation study: thousands of virtual deliveries, targeted rescan
willitfit/error_model.py   real capture error per method (video/LiDAR vs tape) -> simulation
willitfit/recon/           video -> keyframes -> MapAnything (GPU) -> ArUco scale check
                           -> click pinch surfaces -> measurements with uncertainty
examples/demo.py           borderline sofa delivery under three capture methods
tests/                     geometry vs brute force; synthetic doorway end to end (~1.5 min)
benchmark/                 capture protocol, CSV templates, printable 18 cm ArUco marker,
                           product list, proxy cut sheets (proxies/), path specs (paths/),
                           size_proxies.py (borderline proxies per path), sim/ (results),
                           WillItFit_field_packet.pdf (field guide + sheet; field_guide.py)
SETUP_GPU.md               one-time GPU PC setup and the per-path workflow
PLAN.md                    solo day-by-day plan to Fri 4 Dec, with checkpoints
IDEA_LOG.md                dated idea log for inventorship (keep private)
```

## Quick start
```
pip install -r requirements.txt
python -m examples.demo
python -m pytest -q                                   # 31 tests, about 1.5 min

# After a path is measured and trialled:
python -m willitfit.runner benchmark/paths/H01.json --source tape
python -m willitfit.runner benchmark/paths/H01.json --source data/H01/video/measurements.csv
python -m willitfit.evaluate                          # once trials.csv has outcomes
```
`benchmark/paths/EXAMPLE.json` and the EXAMPLE rows in `pinch_points.csv` are illustrative;
copy the JSON for each real path.

## Demo output (9 Nov)
A 200 x 76 x 86 cm sofa, front door then a hallway turn into a bedroom door taken off its
hinges. Both baselines say it fits, with only 2.7 cm to spare. The uncertainty-aware check
agrees when the path was measured by tape (P = 1.00) or LiDAR (P = 0.98), but drops to
P = 0.69 for plain video, and names the bedroom door's clear width and head height as the
two measurements to re-take (98% of the verdict's uncertainty). The capture error values
are assumptions until the benchmark measures them.

## Geometry notes
- Turn: an L x b rectangle can turn a right-angle corner with arm widths a, c iff
  b < min(a, c) and L <= min over theta of a/sin(theta) + c/cos(theta) - b/(sin(theta) cos(theta)).
- Doorway: rectangle-in-rectangle with rotation (Carver's condition); clear width
  subtracts door stops and, when the door stays on, the slab thickness.
- The object may stand on any face; it can be re-oriented between pinch points.
