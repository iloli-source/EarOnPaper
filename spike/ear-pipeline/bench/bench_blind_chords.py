"""Blind chord identification and waveform demixing, entirely synthetic diagnostic plucks.
Independent calibration, development and holdout seeds; no song audio or target-score input.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.optimize import nnls
from scipy.signal import istft, stft

SR = 22050
N = SR * 2
FFT = 4096
HOP = 256
PITCHES = np.arange(40, 77)


def pluck(p, seed, on=0.2, amp=1, domain=0):
    rng = np.random.default_rng(seed)
    t = np.arange(N - round(on * SR)) / SR
    f = 440 * 2 ** ((p - 69 + rng.uniform(-0.035, 0.035) * (1 + domain)) / 12)
    pos = rng.uniform(0.08, 0.36)
    pickup = rng.uniform(0.12, 0.45)
    decay = rng.uniform(0.8, 2.3)
    b = rng.uniform(0, 0.00006) * (1 + domain)
    y = np.zeros(len(t))
    for h in range(1, min(24, int(9500 / f)) + 1):
        a = (
            np.sin(np.pi * h * pos)
            * np.sin(np.pi * h * pickup)
            / h ** rng.uniform(0.65, 1.25)
        )
        a *= rng.uniform(0.7, 1.3)
        y += (
            a
            * np.sin(
                2 * np.pi * f * h * np.sqrt(1 + b * h * h) * t
                + rng.uniform(0, 2 * np.pi)
            )
            * np.exp(-t * (decay + h * 0.14))
        )
    y *= np.minimum(t / 0.009, 1)
    y += rng.normal(size=len(t)) * 0.012 * np.exp(-t * 90)
    y /= np.sqrt(np.mean(y[: int(0.35 * SR)] ** 2)) + 1e-9
    return np.pad(amp * y, (round(on * SR), 0))


def spec(y):
    return stft(y, SR, nperseg=FFT, noverlap=FFT - HOP)[2]


def dictionaries():
    atoms = []
    labels = []
    for p in PITCHES:
        for j in range(6):
            m = np.abs(spec(pluck(p, 1000 + p * 10 + j, on=0)))
            for a, b in [(2, 15), (15, 55)]:
                v = m[:, a:b].mean(axis=1)
                atoms.append(v)
                labels.append(int(p))
    return np.stack(atoms, axis=1), np.array(labels)


def fit(y, D, labels, weighted=True):
    Z = spec(y)
    M = np.abs(Z)
    # Calibrated spectral atoms from independent plucks; noise-floor sublinear whitening
    w = (
        (np.mean(D, axis=1) + 0.002 * np.max(np.mean(D, axis=1))) ** (-0.45)
        if weighted
        else np.ones(D.shape[0])
    )
    A = D * w[:, None]
    scale = np.linalg.norm(A, axis=0) + 1e-12
    A = A / scale
    B = M * w[:, None]
    # NNLS on mean, then fit each frame with small sparse candidate subset
    avg = B.mean(axis=1)
    c = nnls(A, avg, maxiter=2500)[0]
    strength = np.array([c[labels == p].sum() for p in PITCHES])
    return Z, M, A, scale, strength, c


def mask_stems(Z, M, A, scale, D, labels, pred):
    keep = np.isin(labels, pred)
    A = A[:, keep]
    base = D[:, keep] / scale[keep]
    lab = labels[keep]
    if not len(pred):
        return {}
    w = np.divide(
        A[:, 0], base[:, 0], out=np.zeros(A.shape[0]), where=base[:, 0] > 1e-15
    )
    B = M * w[:, None]
    # All source amplitudes are jointly estimated from the mixture, not the reference score.
    H = np.maximum(A.T @ B, 1e-9)
    G = A.T @ A
    V = A.T @ B
    for _ in range(90):
        H *= V / (G @ H + 1e-8)
    estimates = np.stack([base[:, lab == p] @ H[lab == p] for p in pred])
    masks = estimates**2 / (np.sum(estimates**2, axis=0) + 1e-15)
    return {
        int(p): istft(Z * m, SR, nperseg=FFT, noverlap=FFT - HOP)[1][:N]
        for p, m in zip(pred, masks)
    }


def sisdr(v, s):
    v = v - v.mean()
    s = s - s.mean()
    a = np.dot(v, s) / (np.dot(s, s) + 1e-12)
    return float(
        10
        * np.log10((np.sum((a * s) ** 2) + 1e-12) / (np.sum((v - a * s) ** 2) + 1e-12))
    )


def make_cases(seed, domain):
    rng = np.random.default_rng(seed)
    notes = [
        [48],
        [48, 60],
        [48, 52, 55],
        [48, 52, 55, 60, 64],
        [40, 47, 52, 56, 59, 64],
        [45, 52, 57, 61, 64],
        [50, 57, 62, 66],
        [43, 47, 50, 55, 59, 67],
        [40, 52, 64],
        [48, 67],
        [48, 60, 67],
        [48, 52, 55],
        [40, 47, 52, 56, 59, 64],
        [45, 57],
        [43, 50, 55],
    ]
    for i, ps in enumerate(notes):
        stems = {}
        for j, p in enumerate(ps):
            on = 0.2 + (j * 0.055 if i in (11, 12) else 0.36 if i == 13 and j else 0)
            amp = rng.uniform(0.7, 1.2) * (
                0.19 if i in (9, 10, 14) and j == len(ps) - 1 else 1
            )
            stems[p] = pluck(p, seed * 1000 + i * 20 + j, on, amp, domain)
        y = sum(stems.values())
        norm = max(np.max(np.abs(y)), 1e-9)
        yield str(i), {p: v / norm * 0.86 for p, v in stems.items()}, y / norm * 0.86


def metric(rows):
    tp = sum(len(set(x["truth"]) & set(x["pred"])) for x in rows)
    fp = sum(len(set(x["pred"]) - set(x["truth"])) for x in rows)
    fn = sum(len(set(x["truth"]) - set(x["pred"])) for x in rows)
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "f1": 2 * tp / (2 * tp + fp + fn),
        "exact": sum(set(x["truth"]) == set(x["pred"]) for x in rows),
        "all_notes": sum(set(x["truth"]) <= set(x["pred"]) for x in rows),
        "n": len(rows),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", required=True, type=Path)
    args = ap.parse_args()
    out = args.output_dir
    out.mkdir(exist_ok=True, parents=True)
    D, labels = dictionaries()
    results = {}
    for name, seed, domain in [("dev", 2027, 0), ("holdout", 8273, 1)]:
        cases = []
        for i, stems, y in make_cases(seed, domain):
            Z, M, A, scale, strength, _c = fit(y, D, labels)
            cases.append((i, stems, y, Z, M, A, scale, strength))
        if name == "dev":
            options = []
            for threshold in [0.03, 0.05, 0.07, 0.09, 0.12, 0.15, 0.20, 0.25, 0.30]:
                rows = [
                    {
                        "truth": list(s),
                        "pred": PITCHES[v >= max(v) * threshold].tolist(),
                    }
                    for _, s, _, _, _, _, _, v in cases
                ]
                options.append((metric(rows), threshold))
            options.sort(key=lambda x: (x[0]["exact"], x[0]["f1"]), reverse=True)
            threshold = options[0][1]
            results["development_grid"] = options
            print("development threshold", threshold, options[0][0], flush=True)
        rows = []
        for i, stems, y, Z, M, A, scale, strength in cases:
            pred = PITCHES[strength >= max(strength) * threshold].tolist()
            separated = mask_stems(Z, M, A, scale, D, labels, pred)
            improvements = {
                str(p): sisdr(separated[p], s) - sisdr(y, s)
                for p, s in stems.items()
                if p in separated
            }
            rows.append(
                {
                    "id": i,
                    "truth": list(stems),
                    "pred": pred,
                    "si_sdr_improvement_db": improvements,
                }
            )
            if name == "holdout":
                sf.write(out / f"{i}.wav", y, SR, subtype="FLOAT")
                for p, s in stems.items():
                    sf.write(out / f"{i}_truth_{p}.wav", s, SR, subtype="FLOAT")
                for p, s in separated.items():
                    sf.write(out / f"{i}_estimated_{p}.wav", s, SR, subtype="FLOAT")
            print(name, i, list(stems), pred, flush=True)
        results[name] = {"metrics": metric(rows), "rows": rows}
    (out / "blind-results.json").write_text(json.dumps(results, indent=2))
    print(
        json.dumps(
            {k: v["metrics"] for k, v in results.items() if isinstance(v, dict)},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
