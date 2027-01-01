import argparse
import json
from pathlib import Path

import numpy as np
from bench_blind_chords import PITCHES, dictionaries, make_cases, metric, spec
from scipy.optimize import nnls

# Independent windows corrected for short staggered onsets; group activity uses maximum
# over multiple time windows. Different templates, dev-only threshold/model selection.
ap = argparse.ArgumentParser()
ap.add_argument("--output-dir", required=True, type=Path)
out = ap.parse_args().output_dir
out.mkdir(exist_ok=True, parents=True)
D, lab = dictionaries()


def variants(y):
    M = np.abs(spec(y))
    ans = {}
    for exponent in [0, 0.25, 0.45, 0.7]:
        w = (np.mean(D, axis=1) + 0.002 * np.max(np.mean(D, axis=1))) ** (-exponent)
        A = D * w[:, None]
        A /= np.linalg.norm(A, axis=0) + 1e-12
        B = M * w[:, None]
        h = []
        for a, b in [(0, 172), (20, 43), (43, 64), (64, 86), (86, 112)]:
            c = nnls(A, B[:, a : min(b, B.shape[1])].mean(axis=1), maxiter=2500)[0]
            h.append([c[lab == p].sum() for p in PITCHES])
        h = np.array(h)
        ans[(exponent, "avg")] = h[0] / max(h[0].max(), 1e-12)
        ans[(exponent, "max")] = np.max(
            h / np.maximum(h.max(axis=1, keepdims=True), 1e-12), axis=0
        )
        ans[(exponent, "mix")] = (
            0.65 * h[0] / max(h[0].max(), 1e-12) + 0.35 * ans[(exponent, "max")]
        )
    return ans


def make(seed, domain):
    return [(str(i), list(s), variants(y)) for i, s, y in make_cases(seed, domain)]


dev = make(2027, 0)
options = []
for k in dev[0][2]:
    for t in [0.10, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45]:
        rows = [{"truth": s, "pred": PITCHES[v[k] >= t].tolist()} for _, s, v in dev]
        options.append((metric(rows), k, t))
options.sort(key=lambda x: (x[0]["exact"], x[0]["f1"]), reverse=True)
m, k, t = options[0]
print("dev selected", m, k, t, flush=True)
# second never-before-seen seed; no holdout tuning
rows = [
    {"id": i, "truth": s, "pred": PITCHES[v[k] >= t].tolist()}
    for i, s, v in make(34519, 1)
]
print("new holdout", metric(rows), flush=True)
for row in rows:
    print(row, flush=True)
(out / "variant-results.json").write_text(
    json.dumps(
        {"dev": m, "method": k, "threshold": t, "holdout": metric(rows), "rows": rows},
        indent=2,
    )
)
