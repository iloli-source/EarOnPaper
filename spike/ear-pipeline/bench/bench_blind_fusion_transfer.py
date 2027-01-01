"""Freeze first small-data classifier and test independent string-waveguide synthesis.
No retuning or previous test labels. Diagnostic isolated tones/voicings only.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_blind_chords import PITCHES, SR, N, dictionaries, metric
from bench_blind_fusion import TUNING, features
from scipy.signal import iirpeak, lfilter
from scipy.special import expit

from earpipe.services.ear.poly import detect_events_poly


def waveguide(p, seed, on, amp):
    rng = np.random.default_rng(seed)
    f = 440 * 2 ** ((p - 69 + rng.uniform(-0.12, 0.12)) / 12)
    period = SR / f
    n = int(period - 0.5)
    a = period - n
    # fractional delay; stable loss and pluck-position notches
    a = np.clip(a, 0, 1)
    feedback = np.exp(-rng.uniform(0.8, 2.6) / f)
    den = np.zeros(n + 2)
    den[0] = 1
    den[n] = -feedback * (1 - a)
    den[n + 1] = -feedback * a
    start = round(on * SR)
    k = N - start
    drive = np.zeros(k)
    drive[:n] = rng.uniform(-1, 1, size=n)
    # pluck position subtracts delayed excitation; independently chosen per note
    pos = max(1, int(n * rng.uniform(0.08, 0.3)))
    drive[pos : pos + n] -= drive[:n].copy() * 0.72
    y = lfilter([1], den, drive)
    y *= np.exp(-np.arange(k) / SR * rng.uniform(0.1, 0.6))
    # Guitar-like body resonances and pickup radiation
    body = np.zeros_like(y)
    for freq in [
        rng.uniform(85, 110),
        rng.uniform(180, 230),
        rng.uniform(350, 520),
        rng.uniform(800, 1400),
    ]:
        b, c = iirpeak(freq, rng.uniform(2, 7), fs=SR)
        body += rng.uniform(0.08, 0.25) * lfilter(b, c, y)
    y = 0.8 * y + body
    y /= np.sqrt(np.mean(y[: int(0.3 * SR)] ** 2)) + 1e-9
    return np.pad(amp * y, (start, 0))


def cases(seed):
    rng = np.random.default_rng(seed)
    ps_list = [
        [48],
        [48, 60],
        [48, 52, 55],
        [48, 52, 55, 60, 64],
        [40, 47, 52, 56, 59, 64],
        [48, 67],
        [48, 60, 67],
        [40, 52, 64],
        [43, 50, 55],
        [48, 60],
    ]
    for i in range(20):
        base = int(rng.integers(0, 10))
        strings = rng.choice(6, size=int(rng.integers(1, 7)), replace=False)
        frets = rng.integers(base, base + 4, size=len(strings))
        frets[rng.random(len(strings)) < 0.2] = 0
        ps = sorted(set((TUNING[strings] + frets).tolist()))
        if all(p in PITCHES for p in ps):
            ps_list.append(ps)
    for i, ps in enumerate(ps_list):
        stems = {}
        for j, p in enumerate(ps):
            on = 0.22 + (j * 0.028 if i % 3 == 1 else 0)
            amp = rng.uniform(0.45, 1.3) * (
                0.17 if i in [5, 6, 9] and j == len(ps) - 1 else 1
            )
            stems[p] = waveguide(p, seed * 1000 + i * 20 + j, on, amp)
        y = sum(stems.values())
        if i % 2:
            # Shared acoustic room effect, noise floor, no isolated source passed to inference.
            orig = y.copy()
            for delay, g in [
                (int(0.018 * SR), 0.17),
                (int(0.053 * SR), 0.09),
                (int(0.087 * SR), 0.04),
            ]:
                y[delay:] += g * orig[:-delay]
            y += rng.normal(size=N) * np.sqrt(np.mean(y**2)) * 0.04
        y = y / (np.max(np.abs(y)) + 1e-9) * 0.85
        yield i, ps, y
    yield 100, [], np.zeros(N)
    yield 101, [], rng.normal(size=N) * 0.035


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-results", required=True, type=Path)
    ap.add_argument("--output-dir", required=True, type=Path)
    args = ap.parse_args()
    out = args.output_dir
    out.mkdir(exist_ok=True, parents=True)
    saved = json.loads(args.model_results.read_text())
    w = np.array(saved["coefficients"])
    mean = np.array(saved["mean"])
    sd = np.array(saved["std"])
    t = saved["threshold"]
    D, labels = dictionaries()
    rows = []
    for i, truth, y in cases(62987):
        wav = out / f"{i}.wav"
        sf.write(wav, y, SR, subtype="FLOAT")
        raw = detect_events_poly(wav)
        bp = sorted({int(e.midi) for e in raw if e.midi in PITCHES})
        try:
            x = (features(y, raw, D, labels) - mean) / sd
            prob = expit(np.column_stack([np.ones(len(x)), x]) @ w)
            pred = PITCHES[prob >= t].tolist()
            err = None
        except (ValueError, IndexError, RuntimeError) as exc:
            pred = []
            err = f"{type(exc).__name__}: {exc}"
        rows.append({"id": i, "truth": truth, "pred": pred, "bp": bp, "error": err})
        print(i, truth, pred, bp, err, flush=True)
        valid = [r for r in rows if r["error"] is None]
        report = {
            "model_threshold": t,
            "processed": len(rows),
            "failed": len(rows) - len(valid),
            "metrics": metric(valid)
            if any(r["truth"] or r["pred"] for r in valid)
            else {},
            "bp_metrics": metric(
                [{"truth": r["truth"], "pred": r["bp"]} for r in rows]
            ),
            "rows": rows,
        }
        (out / "transfer-results.json").write_text(json.dumps(report, indent=2))
    print(
        "TRANSFER",
        report["metrics"],
        "BP",
        report["bp_metrics"],
        "errors",
        report["failed"],
        flush=True,
    )


if __name__ == "__main__":
    main()
