"""Mixed-synth calibration with explicit negative clips, disjoint random seeds.
The earlier transfer failure is not in training or validation. No test tuning.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_blind_chords import PITCHES, SR, N, dictionaries, metric
from bench_blind_fusion import features
from bench_blind_fusion_transfer import TUNING, waveguide
from scipy.optimize import minimize
from scipy.signal import stft
from scipy.special import expit

from earpipe.services.ear.poly import detect_events_poly


def global_features(y):
    if not np.any(y):
        return np.zeros(5)
    _, _, Z = stft(y, SR, nperseg=2048, noverlap=1536)
    s = np.mean(abs(Z), axis=1) + 1e-12
    flat = np.exp(np.mean(np.log(s))) / np.mean(s)
    sparsity = np.max(s) / np.sum(s)
    crest = np.max(abs(y)) / (np.sqrt(np.mean(y * y)) + 1e-12)
    shape = np.sort(s)[-20:].sum() / s.sum()
    # input rms feature is stable for original WAV, not chosen by the label list
    rms = np.sqrt(np.mean(y * y))
    return np.array([flat, sparsity, crest, shape, rms])


def append_features(x, y):
    g = global_features(y)
    return np.column_stack([x, np.broadcast_to(g, (len(PITCHES), len(g)))])


def fresh(seed, count, variant):
    rng = np.random.default_rng(seed)
    for i in range(count):
        if i % 8 == 0:
            yield i, [], np.zeros(N)
            continue
        if i % 8 == 1:
            y = rng.normal(size=N) * rng.uniform(0.005, 0.12)
            if i % 16 == 1:
                y = np.convolve(y, np.ones(8) / 8, mode="same")
            yield i, [], y
            continue
        base = int(rng.integers(0, 10))
        strings = rng.choice(6, size=int(rng.integers(1, 7)), replace=False)
        frets = rng.integers(base, base + 4, size=len(strings))
        frets[rng.random(len(strings)) < 0.25] = 0
        ps = sorted(set((TUNING[strings] + frets).tolist()))
        if any(p not in PITCHES for p in ps):
            continue
        y = sum(
            waveguide(
                p,
                seed * 1000 + i * 20 + j,
                0.2 + (j * 0.04 if i % 3 else 0),
                rng.uniform(0.35, 1.4)
                * (0.18 if i % 4 == 0 and j == len(ps) - 1 else 1),
            )
            for j, p in enumerate(ps)
        )
        orig = y.copy()
        # fresh room and microphone-like responses; test uses unseen seed/stronger variation
        for delay, g in [
            (int(rng.uniform(0.008, 0.027) * SR), 0.17),
            (int(rng.uniform(0.03, 0.07) * SR), 0.11),
            (int(rng.uniform(0.07, 0.12) * SR), 0.06),
        ]:
            y[delay:] += g * orig[:-delay]
        y += (
            rng.normal(size=N)
            * np.sqrt(np.mean(y * y))
            * rng.uniform(0.01, 0.035 if not variant else 0.07)
        )
        if variant and i % 3 == 0:
            y = np.tanh(y * 0.85)
        y = y / (max(abs(y)) + 1e-9) * rng.uniform(0.5, 0.95)
        yield i, ps, y


def run():
    ap = argparse.ArgumentParser()
    ap.add_argument("--original-dir", type=Path, required=True)
    ap.add_argument("--output-dir", required=True, type=Path)
    args = ap.parse_args()
    out = args.output_dir
    out.mkdir(exist_ok=True, parents=True)
    D, labels = dictionaries()
    data = {}
    for name, seed, count, variant in [
        ("train", 91284, 24, False),
        ("validation", 9814, 12, False),
        ("test", 53290, 24, True),
    ]:
        rows = []
        for i, truth, y in fresh(seed, count, variant):
            wav = out / f"{name}-{i}.wav"
            sf.write(wav, y, SR, subtype="FLOAT")
            raw = detect_events_poly(wav)
            x = (
                features(y, raw, D, labels)
                if np.max(abs(y)) > 1e-7
                else np.zeros((len(PITCHES), 15))
            )
            rows.append(
                {
                    "id": f"{name}-{i}",
                    "truth": truth,
                    "bp": sorted({int(e.midi) for e in raw if e.midi in PITCHES}),
                    "features": append_features(x, y).tolist(),
                }
            )
            (out / f"{name}-fresh.json").write_text(json.dumps(rows))
            print(name, i, truth, rows[-1]["bp"], flush=True)
        data[name] = rows
    for name in ("train", "validation"):
        for v in json.loads((args.original_dir / f"{name}-features.json").read_text()):
            y, _ = sf.read(args.original_dir / f"{name}-{v['id']}.wav")
            data[name].append(
                {**v, "features": append_features(np.array(v["features"]), y).tolist()}
            )
    X = np.concatenate([v["features"] for v in data["train"]])
    Y = np.concatenate([np.isin(PITCHES, v["truth"]) for v in data["train"]]).astype(
        float
    )
    mean = X.mean(axis=0)
    sd = X.std(axis=0) + 1e-6
    X = np.column_stack([np.ones(len(X)), (X - mean) / sd])
    weight = np.where(Y == 1, 3.0, 1.0)

    def obj(w):
        z = X @ w
        g = X.T @ (weight * (expit(z) - Y)) / len(Y)
        g[1:] += 0.03 * w[1:]
        return np.sum(weight * (np.logaddexp(0, z) - Y * z)) / len(Y) + 0.015 * np.dot(
            w[1:], w[1:]
        ), g

    opt = minimize(obj, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B")
    if not opt.success:
        raise RuntimeError(opt.message)
    w = opt.x

    def rows(vals, t):
        results = []
        for v in vals:
            x = (np.array(v["features"]) - mean) / sd
            probs = expit(np.column_stack([np.ones(len(x)), x]) @ w)
            results.append(
                {
                    **{k: v[k] for k in ["id", "truth", "bp"]},
                    "pred": PITCHES[probs >= t].tolist(),
                }
            )
        return results

    candidates = [
        (metric(rows(data["validation"], t)), float(t))
        for t in np.arange(0.15, 0.86, 0.05)
    ]
    candidates.sort(key=lambda x: (x[0]["exact"], x[0]["f1"]), reverse=True)
    m, t = candidates[0]
    test = rows(data["test"], t)
    r = {
        "train_n": len(data["train"]),
        "validation_n": len(data["validation"]),
        "test_n": len(test),
        "threshold": t,
        "validation": m,
        "test": metric(test),
        "bp": metric([{"truth": v["truth"], "pred": v["bp"]} for v in test]),
        "rows": test,
        "coefficients": w.tolist(),
        "mean": mean.tolist(),
        "std": sd.tolist(),
    }
    (out / "diverse-results.json").write_text(json.dumps(r, indent=2))
    print("DIVERSE", r["test"], "BP", r["bp"], flush=True)


if __name__ == "__main__":
    run()
