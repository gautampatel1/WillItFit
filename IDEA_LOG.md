# Dated idea log

Keep this log for inventorship and the provisional patent filing (proposal Section 10).
Add a row whenever a new technical idea is proposed. Fill in "Proposed by" honestly and
agree inventorship with the team early. Keep this file private until a provisional is filed.

| Date | Idea | Proposed by | Where recorded |
|---|---|---|---|
| 2026-10-06 | Task: object-specific passability of furniture through a real delivery path from casual phone capture, with a calibrated confidence | | Proposal Sec. 1, 3 |
| 2026-10-06 | Benchmark with ground truth from physically carrying cardboard proxies through real paths, borderline cases on purpose | | Proposal Sec. 5 |
| 2026-10-06 | Innovation 1: uncertainty-propagated feasibility (obstacles inflated by confidence-dependent margins, calibrated probability) | | Proposal Sec. 4 |
| 2026-10-06 | Innovation 2: pinch-point-targeted rescanning (rescan only the region that most moves the verdict) | | Proposal Sec. 4 |
| 2026-10-06 | Innovation 3: building-code stair prior | | Proposal Sec. 4 |
| 2026-10-06 | Innovation 4: carriers modelled in the geometry | | Proposal Sec. 4 |
| 2026-10-06 | Innovation 5: deformable and configurable objects (compliance, detachable legs) | | Proposal Sec. 4 |
| 2026-10-06 | Innovation 6: automatic door-state modelling (hinge side, slab thickness, door on or off) | | Proposal Sec. 4 |
| 2026-10-06 | Add-an-item-from-screenshot: profile-aware object model with extraction uncertainty carried into the verdict | | Proposal Sec. 11 |
| 2026-10-06 | Full-move extension: truck to curb, into the truck, curb to room; Building Passport | | Proposal Sec. 11, 12 |
| 2026-11-09 | Engine v0: verdict uncertainty decomposed per measurement (expected drop in verdict variance if re-measured) as the ranking signal for targeted rescanning | | `willitfit/uncertainty.py` |
| 2026-11-09 | Profile-aware sofa model calibrated from a listing: L-shaped side profile whose back-top thickness is solved so its minimum width equals the published diagonal depth | | `willitfit/profile.py` |
| 2026-11-09 | Hook maneuver: a non-convex sofa profile stood on end can pass a door much narrower than its diagonal depth by rotating while translating (planner: 62.6 cm vs 78.7 cm for PR02); to be verified with an L-profile cardboard proxy | | `willitfit/planner2d.py`, `benchmark/compute_hook_widths.py` |
| 2026-11-09 | Evaluation framing: calibrated P(fit) beats a deterministic margin when measurement quality varies across pinch points, and abstaining (then rescanning) on uncertain cases cuts false fits | | `willitfit/evaluate.py` |
| 2026-11-10 | Stair prior: combine noisy per-step riser/tread readings with floor-to-floor rise and run divided by step count (code requires near-identical steps), flag out-of-code stairs | | `willitfit/stairs.py` |
| 2026-11-10 | Side-view stair scenes (open bulkhead and enclosed soffit) solved with the 2D planner, with the object's third dimension (or a rolled sofa profile) checked against the handrail-to-handrail width | | `willitfit/stairs.py` |
| 2026-11-10 | Hallway-to-side-door turn solved with a room behind the door (planner), including an open door slab as an obstacle; closed form kept as a fast conservative first check | | `willitfit/doorturn.py`, `willitfit/planner2d.py` |
| 2026-11-10 | Simulation study driven by a measured capture-error model; targeted rescan of only the tightest pinch point recovers most of the accuracy of a full rescan with about 40% fewer re-measurements (assumed errors; to be re-run with measured ones) | | `willitfit/simulate.py`, `benchmark/sim/` |
| 2026-11-10 | Experiment design: proxies sized per path to land at chosen clearance margins (-3, 0, +3 cm) so a small solo benchmark concentrates on informative borderline cases | | `benchmark/size_proxies.py` |
