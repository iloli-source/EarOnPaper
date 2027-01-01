"""CC0 recorded isolated guitar notes, mixed into original diagnostic chords.
No songs, no external score at inference. Generate fixtures from local verified sample cache.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_blind_chords import SR, N
from scipy.signal import resample_poly

# strings 0..5: low E through high E. None = muted. These are isolated diagnostic voicings.
TUNING = [40, 45, 50, 55, 59, 64]
NAMES = ["LowE", "A", "D", "G", "B", "HighE"]
VOICINGS = {
    "c_single": [None, 3, None, None, None, None],
    "c_octave": [None, 3, None, None, 1, None],
    "c_triad": [None, 3, 2, 0, None, None],
    "c_open": [None, 3, 2, 0, 1, 0],
    "e_open": [0, 2, 2, 1, 0, 0],
    "a_open": [None, 0, 2, 2, 2, 0],
    "d_open": [None, None, 0, 2, 3, 2],
    "g_open": [3, 2, 0, 0, 0, 3],
    "e_octaves": [0, None, 2, None, None, 0],
    "c_g_high": [None, 3, None, None, None, 3],
    "c_octave_g": [None, 3, None, None, 1, 3],
    "c_strummed": [None, 3, 2, 0, None, None],
    "e_strummed": [0, 2, 2, 1, 0, 0],
    "a_octaves": [None, 0, None, 2, None, None],
    "g_triad": [3, None, 0, 0, None, None],
}


def manifest(cache):
    out = {}
    for instrument, filename, velocity in [
        ("steel", "steel.sfz", "Vel02"),
        ("nylon", "nylon.sfz", "Vel01Finger"),
    ]:
        assets = {}
        for line in (cache / filename).read_text().splitlines():
            m = re.search(r"key=(\d+)\s+sample=(\S+)", line)
            if not m:
                continue
            pitch, name = int(m[1]), m[2]
            for j, s in enumerate(NAMES):
                if f"_String{s}_{velocity}_" in name:
                    assets[(j, pitch)] = name
        for name, voicing in VOICINGS.items():
            out[f"{instrument}-{name}"] = [
                {
                    "string": j,
                    "fret": f,
                    "midi": TUNING[j] + f,
                    "file": assets[(j, TUNING[j] + f)],
                    "instrument": instrument,
                }
                for j, f in enumerate(voicing)
                if f is not None
            ]
    return out


def clip(path, on, amp):
    y, sr = sf.read(path, dtype="float64", always_2d=True)
    y = y.mean(axis=1)
    from math import gcd

    g = gcd(sr, SR)
    y = resample_poly(y, SR // g, sr // g)
    # onset alignment is part of test construction from recorded isolated samples.
    hits = np.flatnonzero(abs(y) > 0.025 * max(abs(y)))
    start = max(0, int(hits[0]) - int(0.008 * SR)) if len(hits) else 0
    y = y[start : start + int(1.7 * SR)]
    y *= np.minimum(1, np.arange(len(y)) / (SR * 0.003))
    y *= np.minimum(1, np.arange(len(y))[::-1] / (SR * 0.03))
    y = y / (np.sqrt(np.mean(y[: int(0.35 * SR)] ** 2)) + 1e-9) * amp
    offset = round(on * SR)
    v = np.zeros(N)
    end = min(N, offset + len(y))
    v[offset:end] = y[: end - offset]
    return v


def generate(cache, out, cases):
    out.mkdir(parents=True, exist_ok=True)
    refs = []
    sha = {}
    for i, (name, items) in enumerate(cases.items()):
        stems = {}
        for j, item in enumerate(items):
            p = item["midi"]
            f = cache / item["instrument"] / item["file"]
            sha[item["instrument"] + "/" + item["file"]] = hashlib.sha256(
                f.read_bytes()
            ).hexdigest()
            on = 0.2 + j * 0.04 if "strummed" in name else 0.2
            amp = (
                0.18
                if any(x in name for x in ("c_g_high", "c_octave_g", "g_triad"))
                and j == len(items) - 1
                else 1.0
            )
            stems[p] = stems.get(p, 0) + clip(f, on, amp)
        y = sum(stems.values())
        scale = 0.86 / max(abs(y))
        y *= scale
        sf.write(out / f"{i}.wav", y, SR, subtype="FLOAT")
        for p, s in stems.items():
            sf.write(out / f"{i}_truth_{p}.wav", s * scale, SR, subtype="FLOAT")
        refs.append(
            {"id": str(i), "name": name, "truth": sorted(stems), "sources": items}
        )
    meta = {
        "source": "https://github.com/facebookincubator/Meta-open-sound",
        "commit": (cache / "commit.txt").read_text().split()[0],
        "license": "CC0-1.0",
        "sha256": sha,
        "rows": refs,
    }
    (out / "manifest.json").write_text(json.dumps(meta, indent=2))
    return refs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--output-dir", required=True, type=Path)
    ap.add_argument("--manifest-only", action="store_true")
    args = ap.parse_args()
    cases = manifest(args.cache)
    if args.manifest_only:
        print(json.dumps(cases))
        return
    generate(args.cache, args.output_dir, cases)


if __name__ == "__main__":
    main()
