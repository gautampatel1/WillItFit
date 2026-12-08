"""Failure study metrics (proposal Sec. 6): compare predictions with physical trials.

Inputs
  results: benchmark/results/*.csv written by willitfit.runner (one row per path x product
           x capture method, with rule_of_thumb, deterministic and p_fit).
  trials:  benchmark/trials.csv (outcome pass/fail per path x product).

Headline metric: FALSE-FIT rate = share of trials that FAILED but were predicted to fit
(a failed delivery). It is compared at a matched FALSE-NO-FIT rate (passed, predicted not
to fit): P(fit) is thresholded so it rejects no more good deliveries than the
deterministic baseline does. Also: accuracy, Brier score, expected calibration error
(ECE), a reliability diagram, and 95% bootstrap confidence intervals (small benchmark).

Usage:
  python -m willitfit.evaluate --results benchmark/results --trials benchmark/trials.csv
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
from pathlib import Path

import numpy as np


def rates(pred_fit: np.ndarray, passed: np.ndarray) -> dict:
    pred_fit, passed = pred_fit.astype(bool), passed.astype(bool)
    failed = ~passed
    return {
        "accuracy": float(np.mean(pred_fit == passed)),
        "false_fit_rate": float(np.mean(pred_fit[failed])) if failed.any() else float("nan"),
        "false_no_fit_rate": float(np.mean(~pred_fit[passed])) if passed.any() else float("nan"),
        "n": int(len(passed)), "n_failed": int(failed.sum()),
    }


def ece(p: np.ndarray, y: np.ndarray, bins: int = 10):
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    total, table = 0.0, []
    for b in range(bins):
        m = idx == b
        if not m.any():
            continue
        conf, acc = float(p[m].mean()), float(y[m].mean())
        total += m.mean() * abs(conf - acc)
        table.append((float(edges[b]), float(edges[b + 1]), conf, acc, int(m.sum())))
    return float(total), table


def matched_threshold(p: np.ndarray, passed: np.ndarray, target_fnf: float) -> float:
    """Highest threshold whose false-no-fit rate does not exceed the target."""
    best = 0.0
    for t in np.unique(np.r_[0.0, p, 1.0]):
        r = rates(p >= t, passed)
        if r["false_no_fit_rate"] <= target_fnf + 1e-12:
            best = max(best, float(t))
    return best


def bootstrap_ci(fn, n_items: int, n_boot: int = 2000, seed: int = 0):
    rng = np.random.default_rng(seed)
    vals = [fn(rng.integers(0, n_items, n_items)) for _ in range(n_boot)]
    vals = np.array([v for v in vals if np.isfinite(v)])
    return (float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))) if len(vals) else (np.nan, np.nan)


def evaluate(pred: dict, passed: np.ndarray, abstain_band: float = 0.1) -> dict:
    """pred: {'rule_of_thumb': bool[], 'deterministic': bool[], 'p_fit': float[]}"""
    out = {}
    for name in ("rule_of_thumb", "deterministic"):
        r = rates(pred[name], passed)
        r["false_fit_ci95"] = bootstrap_ci(lambda i: rates(pred[name][i], passed[i])["false_fit_rate"], len(passed))
        out[name] = r
    p = pred["p_fit"]
    t = matched_threshold(p, passed, out["deterministic"]["false_no_fit_rate"])
    for label, thr in (("p_fit@0.5", 0.5), ("p_fit@matched", t)):
        r = rates(p >= thr, passed)
        r["threshold"] = thr
        r["false_fit_ci95"] = bootstrap_ci(lambda i: rates(p[i] >= thr, passed[i])["false_fit_rate"], len(passed))
        out[label] = r
    # Selective prediction: only answer when confident; otherwise ask for a targeted rescan.
    conf = (p >= 1 - abstain_band) | (p <= abstain_band)
    r = rates(p[conf] >= 0.5, passed[conf]) if conf.any() else {"accuracy": np.nan, "false_fit_rate": np.nan,
                                                               "false_no_fit_rate": np.nan, "n": 0, "n_failed": 0}
    r["coverage"] = float(conf.mean())
    r["threshold"] = f"abstain if {abstain_band} < P < {1 - abstain_band}"
    r["false_fit_ci95"] = bootstrap_ci(
        lambda i: rates(p[i][conf[i]] >= 0.5, passed[i][conf[i]])["false_fit_rate"] if conf[i].any() else np.nan,
        len(passed))
    out["p_fit@abstain"] = r
    e, table = ece(p, passed.astype(float))
    out["calibration"] = {"brier": float(np.mean((p - passed) ** 2)), "ece": e, "bins": table}
    return out


def reliability_plot(table, path: str, title: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(4.2, 4.2), dpi=150)
    ax.plot([0, 1], [0, 1], ls="--", lw=1, color="#888")
    if table:
        conf = [r[2] for r in table]
        acc = [r[3] for r in table]
        n = np.array([r[4] for r in table])
        ax.scatter(conf, acc, s=20 + 200 * n / n.max(), color="#2a6fdb", zorder=3)
        ax.plot(conf, acc, color="#2a6fdb", lw=1.5)
    ax.set_xlabel("Predicted P(fit)")
    ax.set_ylabel("Observed pass rate")
    ax.set_title(title, fontsize=10)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def load(results_dir: str, trials_csv: str):
    trials = {}
    for r in csv.DictReader(open(trials_csv)):
        if r["outcome"].strip().lower() not in ("pass", "fail"):
            continue
        key = (r["path_id"], r["product_id"])
        trials[key] = trials.get(key, False) or r["outcome"].strip().lower() == "pass"
    by_method = {}
    for f in sorted(glob.glob(str(Path(results_dir) / "*.csv"))):
        for r in csv.DictReader(open(f)):
            key = (r["path_id"], r["product_id"])
            if key not in trials:
                continue
            d = by_method.setdefault(r["method"], {"rule_of_thumb": [], "deterministic": [], "p_fit": [], "passed": []})
            d["rule_of_thumb"].append(int(r["rule_of_thumb"]))
            d["deterministic"].append(int(r["deterministic"]))
            d["p_fit"].append(float(r["p_fit"]))
            d["passed"].append(trials[key])
    return {m: {k: np.array(v) for k, v in d.items()} for m, d in by_method.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", default="benchmark/results")
    ap.add_argument("--trials", default="benchmark/trials.csv")
    ap.add_argument("--out", default="benchmark/report")
    a = ap.parse_args()
    data = load(a.results, a.trials)
    if not data:
        print("No predictions matched any trial yet.")
        return
    Path(a.out).mkdir(parents=True, exist_ok=True)
    report = {}
    for method, d in data.items():
        passed = d.pop("passed").astype(bool)
        res = evaluate(d, passed)
        report[method] = res
        reliability_plot(res["calibration"]["bins"], str(Path(a.out) / f"reliability_{method}.png"),
                         f"Reliability: {method} (n={len(passed)})")
        print(f"\n== {method}: {len(passed)} trials, {int((~passed).sum())} failed ==")
        print(f"{'method':<16}{'accuracy':>10}{'false fit':>11}{'95% CI':>16}{'false no-fit':>14}")
        for k in ("rule_of_thumb", "deterministic", "p_fit@0.5", "p_fit@matched", "p_fit@abstain"):
            r = res[k]
            ci = r["false_fit_ci95"]
            print(f"{k:<16}{r['accuracy']:>10.2f}{r['false_fit_rate']:>11.2f}"
                  f"{f'[{ci[0]:.2f}, {ci[1]:.2f}]':>16}{r['false_no_fit_rate']:>14.2f}")
        print(f"   (abstain coverage: {res['p_fit@abstain']['coverage']:.2f} answered, rest sent to rescan)")
        c = res["calibration"]
        print(f"Brier {c['brier']:.3f}   ECE {c['ece']:.3f}   matched threshold {res['p_fit@matched']['threshold']:.2f}")
    (Path(a.out) / "report.json").write_text(json.dumps(report, indent=1))
    print(f"\n-> {a.out}/report.json and reliability plots")


if __name__ == "__main__":
    main()
