# Will It Fit? Solo plan: 10 Nov to Fri 4 Dec 2026

One person does everything (Gautam), with Claude building and running all software,
analysis and writing. The study is designed so one person can deliver it:

- **Physical benchmark (small, sharp):** 6 paths Gautam can reach himself (home, his
  building, campus with permission). Lightweight cardboard proxies carried solo, each sized
  to be borderline for that path (`benchmark/size_proxies.py`), so every trial is informative.
  Its two jobs: validate the geometry against real carries, and measure real capture error
  at pinch points (video vs tape, LiDAR if available).
- **Simulation study (large):** thousands of virtual deliveries through realistic US
  doors and hallways (`willitfit/simulate.py`), driven by the error model measured in the
  physical benchmark (`willitfit/error_model.py`). This carries the statistical claims.
- **Headline experiment:** the loveseat hook trial (one door, one proxy, filmed).

Scope changes from the proposal, stated honestly in the report: carriers (innovation 4) are
dropped because trials are solo with light proxies; deformable objects (innovation 5) and
truck modules stay future work.

## Time budget
About 1.5 h on weekday evenings, 5–6 h on Saturdays and Sundays. A path costs about
75 min on site (tape 20, filming 10, trials 45) plus about 30 min at the PC (reconstruct
and annotate).

## Day by day

| When | Gautam | Claude |
|---|---|---|
| Tue 10 Nov eve | Extract v0.6 to the C drive folder; GPU setup per `SETUP_GPU.md`; run tests | Fix anything that breaks on Windows |
| Wed 11 Nov eve | Film own front door + hallway with the marker; tape it; run the 5 pipeline commands | Debug the first real reconstruction with you |
| **Thu 12 Nov** | **Checkpoint: one real door measured from video vs tape** | Error report on the first door |
| Fri 13 Nov eve | Collect appliance boxes; print 2 markers; tape path H01 | Size proxies for H01 |
| Sat 14 – Sun 15 Nov | Paths H01–H03: film, trial. Build the loveseat L-proxy; hook trial | Draft report: intro, related work, method |
| **Sun 15 Nov** | **Checkpoint: 3 paths + hook trial done** | |
| Mon 16 – Fri 20 Nov eves | Reconstruct + annotate H01–H03 (30 min each) | Error model v1; rerun simulation with measured errors; figures |
| Sat 21 – Sun 22 Nov | Paths H04–H06 (campus building, a friend's place, a stairwell) | Draft benchmark section |
| **Sun 22 Nov** | **Checkpoint: filming stops (6 paths)** | |
| Mon 23 – Wed 25 Nov eves | Reconstruct + annotate H04–H06 | Runner + evaluation on all physical trials; final error model; final simulation |
| Thu 26 Nov | Thanksgiving: off | |
| Fri 27 – Sun 29 Nov | Review results with Claude | Results tables, figures, ablations |
| **Sun 29 Nov** | **Checkpoint: numbers final** | |
| Mon 30 Nov – Thu 3 Dec | Read, edit, rehearse | Full report draft, slides, demo |
| **Fri 4 Dec** | **Submit** | |

## Status (10 Nov)
Engine complete (doors, turns, stairs, sofa profiles, planner, uncertainty, evaluation),
reconstruction front end ready for the GPU PC, simulation study running (first results in
`benchmark/sim/summary.md`, on ASSUMED errors), proxy sizing and error-model tools ready.
Critical path: GPU setup and the first real door.
