import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

parser = argparse.ArgumentParser()
parser.add_argument("--cache", type=Path, required=True)
parser.add_argument("--samples", type=Path, required=True)
args = parser.parse_args()
root = args.cache
base = args.samples
(root / "blind").mkdir(exist_ok=True)
sr = 22050
pairs = [
    ("StringLowE_Vel01_F2", 41, 1, "StringHighE_Vel01_F4", 65, 6),
    ("StringA_Vel01_B2", 47, 2, "StringG_Vel01_B3", 59, 4),
    ("StringD_Vel01_D3", 50, 3, "StringB_Vel01_D4", 62, 5),
    ("StringLowE_Vel01_G2", 43, 1, "StringG_Vel01_G3", 55, 4),
]


def signal(name, d):
    path = base / f"INSGuitarSteel_{name}_01.ogg"
    x, s = sf.read(path, dtype="float32")
    x = x.mean(axis=1) if x.ndim > 1 else x
    g = math.gcd(s, sr)
    x = resample_poly(x, sr // g, s // g)
    start = max(0, int(np.flatnonzero(abs(x) > 0.02 * max(abs(x)))[0]) - 20)
    x = x[start : start + round(d * sr)].copy()
    if len(x) < round(d * sr):
        x = np.pad(x, (0, round(d * sr) - len(x)))
    x /= max(abs(x))
    k = min(round(0.008 * sr), len(x) // 4)
    x[:k] *= np.linspace(0, 1, k)
    x[-k:] *= np.linspace(1, 0, k)
    return x


rows = []
for a, p, st, b, q, t in pairs:
    for case, es in [
        (
            "weak65_145",
            [
                (a, p, st, 0.06, 1.5, 1.0),
                (b, q, t, 0.24, 0.065, 0.18),
                (b, q, t, 0.71, 0.145, 0.28),
            ],
        ),
        (
            "weak110_190",
            [
                (a, p, st, 0.11, 1.5, 1.0),
                (b, q, t, 0.47, 0.11, 0.33),
                (b, q, t, 0.96, 0.19, 0.15),
            ],
        ),
        ("parent_only", [(a, p, st, 0.12, 1.6, 1.0)]),
        (
            "parent_replucks",
            [
                (a, p, st, 0.07, 0.37, 1.0),
                (a, p, st, 0.44, 0.43, 0.7),
                (a, p, st, 0.87, 0.65, 0.8),
            ],
        ),
        ("true_simultaneous", [(a, p, st, 0.13, 1.5, 1.0), (b, q, t, 0.13, 1.35, 0.4)]),
    ]:
        key = f"{len(rows):03}"
        mi = np.zeros(2 * sr, np.float32)
        ref = []
        for name, pi, s, at, d, g in es:
            x = signal(name, d)
            k = round(at * sr)
            mi[k : k + len(x)] += g * x
            ref.append([pi, at, at + d, s])
        mi *= 0.86 / max(abs(mi))
        sf.write(root / "blind" / f"{key}.wav", mi, sr, subtype="FLOAT")
        rows.append({"key": key, "source": f"{p}_{q}_{case}", "ref": ref})
(root / "refs.json").write_text(json.dumps(rows, indent=2))
(root / "sha256.json").write_text(
    json.dumps(
        {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted((root / "blind").glob("*.wav"))
        },
        indent=2,
    )
)
print(len(rows), "fixed cases", sum(len(r["ref"]) for r in rows), "events")
