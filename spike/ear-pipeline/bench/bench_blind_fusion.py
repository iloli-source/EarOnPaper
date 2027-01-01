"""Small supervised calibration of signal evidence + Basic Pitch, with blind random chords.
No music corpus; distinct random voicings and pluck seeds per train/validation/test.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_blind_chords import PITCHES, SR, dictionaries, fit, metric, pluck
from bench_harmonic_peaks import best_model, get_peaks
from scipy.optimize import minimize
from scipy.special import expit

from earpipe.services.ear.poly import detect_events_poly

TUNING = np.array([40, 45, 50, 55, 59, 64])


def rnd_cases(seed, n, domain):
    rng = np.random.default_rng(seed)
    for i in range(n):
        base = int(rng.integers(0, 10))
        strings = rng.choice(6, size=int(rng.integers(1, 7)), replace=False)
        frets = rng.integers(base, base + 4, size=len(strings))
        frets[rng.random(len(strings)) < 0.2] = 0
        ps = sorted(set((TUNING[strings] + frets).tolist()))
        stems = {}
        for j, p in enumerate(ps):
            on = 0.2 + (j * 0.04 if i % 3 == 0 else 0)
            amp = rng.uniform(0.4, 1.4) * (
                0.25 if i % 4 == 0 and j == len(ps) - 1 else 1
            )
            stems[p] = pluck(p, seed * 1000 + i * 20 + j, on, amp, domain)
        y = sum(stems.values())
        y = y / (np.max(abs(y)) + 1e-9) * 0.86
        yield i, ps, y


def features(y, raw, D, labels):
    _, _, _, _, st, _ = fit(y, D, labels)
    st /= max(st.max(), 1e-12)
    peaks = get_peaks(y)
    # Three independent windows: physical evidence and relative fundamental amplitude.
    phy = []
    for fq, a in peaks:
        models = [best_model(fq, a, int(p)) for p in PITCHES]
        scores = np.array([m[2] for m in models])
        scores /= max(scores.max(), 1e-12)
        fundamentals = np.array([m[1][0] for m in models])
        counts = np.array([np.count_nonzero(m[1] > 0.012) for m in models]) / 24
        phy.append(np.array([scores, fundamentals, counts]).T)
    phy = np.stack(phy)
    probs = np.array(
        [
            max((float(e.confidence) for e in raw if e.midi == p), default=0)
            for p in PITCHES
        ]
    )
    has = (probs > 0).astype(float)
    haslow = []
    harm = []
    template_lower = []
    for p in PITCHES:
        idx = [
            j
            for j, l in enumerate(PITCHES)
            if l < p and abs(2 ** ((p - l) / 12) - round(2 ** ((p - l) / 12))) < 0.025
        ]
        haslow.append(max((probs[j] for j in idx), default=0))
        harm.append(max((phy[0, j, 0] for j in idx), default=0))
        template_lower.append(max((st[j] for j in idx), default=0))
    x = np.column_stack(
        [
            probs,
            has,
            st,
            phy[0],
            phy.max(axis=0),
            phy.mean(axis=0),
            haslow,
            harm,
            template_lower,
        ]
    )
    return x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", required=True, type=Path)
    out = ap.parse_args().output_dir
    out.mkdir(exist_ok=True, parents=True)
    D, labels = dictionaries()
    all_data = {}
    for name, seed, n, domain in [
        ("train", 31415, 24, 0),
        ("validation", 27182, 12, 1),
        ("test", 77931, 18, 2),
    ]:
        data = []
        for i, truth, y in rnd_cases(seed, n, domain):
            # Cap to known test pitch range for fair same-domain scoring; not production restriction.
            if any(p not in PITCHES for p in truth):
                continue
            wav = out / f"{name}-{i}.wav"
            sf.write(wav, y, SR, subtype="FLOAT")
            raw = detect_events_poly(wav)
            x = features(y, raw, D, labels)
            data.append(
                {
                    "id": i,
                    "truth": truth,
                    "bp": sorted({int(e.midi) for e in raw if e.midi in PITCHES}),
                    "features": x.tolist(),
                }
            )
            (out / f"{name}-features.json").write_text(json.dumps(data))
            print(name, i, truth, data[-1]["bp"], flush=True)
        all_data[name] = data
    train = all_data["train"]
    X = np.concatenate([v["features"] for v in train])
    Y = np.concatenate([np.isin(PITCHES, v["truth"]) for v in train]).astype(float)
    mean = X.mean(axis=0)
    sd = X.std(axis=0) + 1e-6
    X = (X - mean) / sd
    X = np.column_stack([np.ones(len(X)), X])
    weight = np.where(Y == 1, 3.0, 1.0)

    def objective(w):
        z = X @ w
        loss = np.sum(weight * (np.logaddexp(0, z) - Y * z)) / len(Y) + 0.015 * np.dot(
            w[1:], w[1:]
        )
        g = X.T @ (weight * (expit(z) - Y)) / len(Y)
        g[1:] += 0.03 * w[1:]
        return loss, g

    w = minimize(objective, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B").x

    def probabilities(v):
        x = (np.array(v["features"]) - mean) / sd
        return expit(np.column_stack([np.ones(len(x)), x]) @ w)

    def rows(data, threshold):
        return [
            {
                "id": v["id"],
                "truth": v["truth"],
                "pred": PITCHES[probabilities(v) >= threshold].tolist(),
                "bp": v["bp"],
            }
            for v in data
        ]

    candidates = [
        (metric(rows(all_data["validation"], t)), float(t))
        for t in np.arange(0.15, 0.81, 0.05)
    ]
    candidates.sort(key=lambda x: (x[0]["exact"], x[0]["f1"]), reverse=True)
    val, t = candidates[0]
    test = rows(all_data["test"], t)
    baseline = metric([{"truth": r["truth"], "pred": r["bp"]} for r in test])
    report = {
        "validation": val,
        "threshold": t,
        "test": metric(test),
        "bp_test": baseline,
        "rows": test,
        "train_examples": len(train),
        "validation_examples": len(all_data["validation"]),
        "test_examples": len(test),
        "coefficients": w.tolist(),
        "mean": mean.tolist(),
        "std": sd.tolist(),
    }
    (out / "fusion-results.json").write_text(json.dumps(report, indent=2))
    print("FINAL", report["test"], "BP", baseline, flush=True)


if __name__ == "__main__":
    main()
