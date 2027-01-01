import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

parser = argparse.ArgumentParser()
parser.add_argument("--cache", type=Path, required=True)
parser.add_argument("--samples", type=Path, required=True)
args = parser.parse_args()
root = args.cache
source = args.samples
(root / "blind").mkdir(exist_ok=True)
# Pre-fixed 12 isolated exercises. Sparse, no songs. Choose 4 harmonic pairs and 3 short durations.
pairs = [
    ("E2", 40, 1, "E3", 52, 3),
    ("C3", 48, 2, "C4", 60, 4),
    ("A2", 45, 2, "E4", 64, 6),
    ("G3", 55, 4, "G4", 67, 6),
]
sr = 22050


def signal(name, d):
    y, s = sf.read(source / f"{name}.flac", dtype="float32")
    y = y.mean(axis=1) if y.ndim > 1 else y
    y = resample_poly(y, 1, 2)
    assert s == 44100
    start = max(0, int(np.flatnonzero(abs(y) > 0.02 * max(abs(y)))[0]) - 20)
    y = y[start : start + round(d * sr)].copy()
    y /= max(abs(y))
    k = min(round(0.008 * sr), len(y) // 4)
    y[:k] *= np.linspace(0, 1, k)
    y[-k:] *= np.linspace(1, 0, k)
    return y


refs = []
for a, ap, astr, b, bp, bstr in pairs:
    for d in (0.08, 0.12, 0.18):
        key = f"{len(refs):03}"
        mix = np.zeros(2 * sr, np.float32)
        events = [
            (a, ap, astr, 0.10, 1.25, 1.0),
            (b, bp, bstr, 0.30, d, 0.25),
            (b, bp, bstr, 0.62, d, 0.25),
        ]
        ref = []
        for n, p, st, on, du, g in events:
            y = signal(n, du)
            k = round(on * sr)
            mix[k : k + len(y)] += g * y
            ref.append([p, on, on + du, st])
        mix *= 0.86 / max(abs(mix))
        sf.write(root / "blind" / f"{key}.wav", mix, sr, subtype="FLOAT")
        refs.append({"key": key, "source": f"{a}_{b}_short{d}", "ref": ref})
(root / "refs.json").write_text(json.dumps(refs, indent=2))
print(
    "fixed", len(refs), "cases", sum(len(r["ref"]) for r in refs), "events", flush=True
)
