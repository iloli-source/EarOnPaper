"""Apply the previously fixed Meta-calibrated vote classifier to untouched live chords."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_blind_chords import PITCHES, metric
from bench_freepats_transfer import design
from bench_recorded_sample_separation import real_dictionary
from scipy.optimize import minimize
from scipy.special import expit


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--meta-case-dir", required=True, type=Path)
    p.add_argument("--cache", required=True, type=Path)
    p.add_argument("--live-dir", required=True, type=Path)
    p.add_argument("--third-results", required=True, type=Path)
    a = p.parse_args()
    D, lab, _ = real_dictionary(a.cache)
    m = json.loads((a.meta_case_dir / "recorded-results.json").read_text())
    sep = json.loads(
        (a.meta_case_dir / "calibrated-separation-results.json").read_text()
    )["rows"]
    keys = ["bp_raw", "bp_filtered", "original_fusion", "diverse_fusion"]
    X = []
    Y = []
    for i, r in enumerate(sep):
        if i % 15 % 3 == 0:
            continue
        y, _ = sf.read(a.meta_case_dir / f"{r['id']}.wav")
        X.append(
            design(y, [m[k]["rows"][i]["pred"] for k in keys] + [r["pred"]], D, lab)
        )
        Y.append(np.isin(PITCHES, r["truth"]))
    X = np.concatenate(X)
    Y = np.concatenate(Y).astype(float)
    mean = X.mean(axis=0)
    sd = X.std(axis=0) + 1e-6
    X = np.column_stack([np.ones(len(X)), (X - mean) / sd])
    weight = np.where(Y == 1, 4.0, 1.0)

    def obj(w):
        z = X @ w
        g = X.T @ (weight * (expit(z) - Y)) / len(Y)
        g[1:] += 0.03 * w[1:]
        return np.sum(weight * (np.logaddexp(0, z) - Y * z)) / len(Y) + 0.015 * np.dot(
            w[1:], w[1:]
        ), g

    opt = minimize(obj, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B")
    w = opt.x
    t = json.loads(a.third_results.read_text())["threshold"]
    r = json.loads((a.live_dir / "live-results.json").read_text())
    rows = []
    for v in r["rows"]:
        y, _ = sf.read(a.live_dir / f"{v['id']}.wav")
        x = design(y, [v[k] for k in keys] + [v["calibrated_nnls"]], D, lab)
        prob = expit(np.column_stack([np.ones(len(x)), (x - mean) / sd]) @ w)
        rows.append({**v, "pred": PITCHES[prob >= t].tolist()})
    report = {
        "threshold": t,
        "metrics": metric(rows),
        "explicit_subset": metric([v for v in rows if v["id"] != 8468]),
        "rows": rows,
    }
    (a.live_dir / "live-vote-results.json").write_text(json.dumps(report, indent=2))
    print("LIVE VOTE", report["metrics"], report["explicit_subset"])


if __name__ == "__main__":
    main()
