"""Blind physically constrained harmonic peak matching; diagnostic pluck exercise only."""

import argparse
import json
from pathlib import Path

import numpy as np
from bench_blind_chords import PITCHES, SR, dictionaries, fit, make_cases, metric
from scipy.signal import find_peaks


def get_peaks(y):
    # High-resolution zero-padded spectra in independent time windows.
    data = []
    for start, end in [(0.18, 1.8), (0.6, 1.35), (0.25, 0.8)]:
        x = y[int(SR * start) : int(SR * end)]
        nfft = 131072
        a = np.abs(np.fft.rfft(x * np.hanning(len(x)), n=nfft))
        ii = find_peaks(
            a, height=a.max() * 0.0015, prominence=a.max() * 0.0007, distance=3
        )[0]
        ii = ii[(ii > 30) & (ii < len(a) - 1)]
        lm = np.log(np.maximum(a, 1e-12))
        off = (
            0.5
            * (lm[ii - 1] - lm[ii + 1])
            / (lm[ii - 1] - 2 * lm[ii] + lm[ii + 1] + 1e-12)
        )
        fq = (ii + np.clip(off, -0.5, 0.5)) * SR / nfft
        v = a[ii] / a.max()
        data.append((fq, v))
    return data


def best_model(fq, v, p):
    f = 440 * 2 ** ((p - 69) / 12)
    # Fundamental cent range and inharmonicity search, based on pitch rather than ground truth
    candidates = f * 2 ** (np.linspace(-0.085, 0.085, 13) / 12)
    bs = np.linspace(0, 0.00013, 14)
    hs = np.arange(1, min(24, int(9300 / f)) + 1)
    fs = (
        candidates[:, None, None]
        * hs[None, None, :]
        * np.sqrt(1 + bs[None, :, None] * hs[None, None, :] ** 2)
    )
    j = np.searchsorted(fq, fs).clip(1, len(fq) - 1)
    j = np.where(abs(fq[j] - fs) < abs(fq[j - 1] - fs), j, j - 1)
    diff = abs(fq[j] - fs)
    tol = 0.6 + fs * 0.00045
    strength = np.where(diff < tol, v[j], 0)
    quality = (strength * np.exp(-0.5 * (diff / tol) ** 2) / np.sqrt(hs)).sum(axis=-1)
    a, b = np.unravel_index(quality.argmax(), quality.shape)
    return j[a, b], strength[a, b], quality[a, b]


def identify(peaks, min_support=0.025, novelty=0.10, models=None):
    fq, v = peaks
    if len(fq) < 2:
        return []
    models = models if models is not None else [best_model(fq, v, p) for p in PITCHES]
    # Greedy low-to-high would erase real octave notes: choose by total strength,
    # then require some remaining independent partial energy rather than removing all overlaps.
    used = np.zeros(len(v), bool)
    chosen = []
    qmax = max(m[2] for m in models)
    for _ in range(6):
        scores = []
        for p, (ids, am, score) in zip(PITCHES, models):
            weights = am / np.sqrt(np.arange(1, len(am) + 1))
            new = weights[~used[ids]].sum()
            fraction = new / (weights.sum() + 1e-12)
            f0 = am[
                0
            ]  # weak fundamental still allowed when other independent partials support it
            eligible = (
                p not in chosen
                and new >= min_support * qmax
                and fraction >= novelty
                and (f0 >= 0.009 or np.count_nonzero((am > 0.006) & (~used[ids])) >= 3)
            )
            scores.append(new if eligible else -1)
        i = int(np.argmax(scores))
        if scores[i] <= 0:
            break
        chosen.append(int(PITCHES[i]))
        ids, am, _ = models[i]
        used[ids[am > 0]] = True
    return sorted(chosen)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", required=True, type=Path)
    args = ap.parse_args()
    out = args.output_dir
    out.mkdir(exist_ok=True, parents=True)
    D, labels = dictionaries()

    def cases(seed, domain):
        return [
            (i, list(s), get_peaks(y), fit(y, D, labels)[-2])
            for i, s, y in make_cases(seed, domain)
        ]

    dev = cases(2027, 0)
    cached = {
        i: [[best_model(*p, n) for n in PITCHES] for p in pe] for i, s, pe, v in dev
    }
    opts = []
    for x in [0.015, 0.025, 0.04, 0.06, 0.08, 0.10]:
        for z in [0.05, 0.10, 0.20, 0.30, 0.45]:
            for mode in [
                "long",
                "vote2",
                "union",
                "intersection_template",
                "union_template",
            ]:
                rows = []
                for i, s, pe, v in dev:
                    preds = [
                        set(identify(p, x, z, mod)) for p, mod in zip(pe, cached[i])
                    ]
                    pp = set(PITCHES[v >= max(v) * 0.25])
                    pred = (
                        preds[0]
                        if mode == "long"
                        else set.union(*preds)
                        if mode == "union"
                        else {
                            p
                            for p in set.union(*preds)
                            if sum(p in v for v in preds) >= 2
                        }
                        if mode == "vote2"
                        else preds[0] & pp
                        if mode == "intersection_template"
                        else preds[0] | pp
                    )
                    rows.append({"truth": s, "pred": sorted(map(int, pred))})
                opts.append((metric(rows), x, z, mode))
    opts.sort(key=lambda q: (q[0]["exact"], q[0]["f1"]), reverse=True)
    m, x, z, mode = opts[0]
    print("development", m, x, z, mode, flush=True)
    result = {"development": m, "params": [x, z, mode], "holdouts": {}}
    for seed in [8273, 34519, 61843]:
        rows = []
        for i, s, pe, v in cases(seed, 1):
            preds = [set(identify(p, x, z)) for p in pe]
            pp = set(PITCHES[v >= max(v) * 0.25])
            pred = (
                preds[0]
                if mode == "long"
                else set.union(*preds)
                if mode == "union"
                else {p for p in set.union(*preds) if sum(p in v for v in preds) >= 2}
                if mode == "vote2"
                else preds[0] & pp
                if mode == "intersection_template"
                else preds[0] | pp
            )
            rows.append(
                {
                    "id": i,
                    "truth": s,
                    "pred": sorted(map(int, pred)),
                    "template": sorted(map(int, pp)),
                    "peaks": sorted(preds[0]),
                }
            )
        r = metric(rows)
        t = metric([{"truth": v["truth"], "pred": v["template"]} for v in rows])
        print(seed, "peak method", r, "template original paired", t, flush=True)
        result["holdouts"][seed] = {"metrics": r, "template_metrics": t, "rows": rows}
        (out / "peaks-results.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
