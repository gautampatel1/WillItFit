# Will It Fit? Build plan: 9 Nov to 4 Dec 2026 (final project due 4 Dec)

Gautam has the only GPU (Windows PC, RTX 5070 Ti, 16 GB), so all reconstruction runs there.
Teammates do everything that needs people and a tape measure: products, proxies, path
access, captures and physical trials. Order still follows the proposal: benchmark and
baseline failure study first, then the method.

## Scope for 4 Dec (cut from the proposal to fit 3.5 weeks)
- **Paths:** 12 to 15 (not 20 to 30), each with tape ground truth, a plain video, a short
  video and physical trials; LiDAR scans where a team member has an iPhone Pro.
- **Reconstruction:** MapAnything (metric, feed-forward) on video keyframes, with a printed
  ArUco marker at each pinch point as an independent scale check.
- **Innovations:** 1 (uncertainty) and 2 (targeted re-measurement) fully; 3 (stair prior)
  as a parametric model; 6 (door state) already in the engine; 4 (carriers) as hand
  clearance; 5 (deformable) dropped unless time allows.
- **Truck modules and app:** out of scope; mention as future work.

## Week by week

| Dates | Gautam (GPU + engine) | Teammates (no GPU needed) |
|---|---|---|
| Mon 9 – Sun 15 Nov | Install MapAnything on the GPU PC (10 Nov); reconstruct one test video of a home doorway and hallway; check scale with the ArUco marker; first pinch-point measurements vs tape | Assign roles; choose 6–8 products, cut proxies; print markers; request building access; capture and trial the first 3–5 paths |
| Mon 16 – Sun 22 Nov | Batch-reconstruct every captured path; measure all pinch points; stair model v0; error vs tape per capture type (the real sd values) | Capture and trial up to 12–15 paths; fill the CSVs the same day |
| Mon 23 – Sun 29 Nov (Thanksgiving 26th) | Failure study: all baselines on every path; reliability diagram for P(fit); targeted re-measurement experiment; ablations | Re-capture any path with missing views; draft benchmark and related-work sections of the report |
| Mon 30 Nov – Thu 4 Dec | Results tables and figures; demo run | Report and slides together; rehearse; **submit 4 Dec** |

## Hard checkpoints
- **Wed 12 Nov:** MapAnything runs on the GPU PC and returns a scaled measurement of one door.
- **Sun 16 Nov:** at least 5 paths with tape ground truth and trials.
- **Sun 23 Nov:** all paths captured; capture stops here no matter what.
- **Sun 30 Nov:** all numbers final; only writing after this.

## Roles (from the proposal; suggested split for four people)
- **Benchmark (two people):** paths, proxies, captures, trials, CSVs. Every trial needs two carriers.
- **Method (Gautam):** reconstruction, measurement, uncertainty, stairs, rescan loop.
- **Evaluation (one person):** runs baselines and metrics scripts, makes figures, owns the report draft.
