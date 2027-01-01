"""Blind pitch-set test on real isolated chords, OGCP-Pilot (Qin Qiao, CC BY 4.0).
Only isolated diagnostic chords, not music excerpts. JAMS fretboards are held
out of inference; they are intended fingerings, not per-string acoustic labels.
"""

import argparse
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from bench_blind_chords import SR, metric
from bench_external_poly_detector import infer
from bench_physical_veto import choices, harmonic_parent
from fetch_cc0_diagnostic_samples import fetch
from scipy.ndimage import uniform_filter1d

from earpipe.services.ear.poly import detect_events_poly

REV = "385308323c32aa493965e3a2d30df1c93f4917b6"
BASE = f"https://huggingface.co/datasets/Zaosusu/ogcp-pilot/resolve/{REV}"
TUNING = [40, 45, 50, 55, 59, 64]


def acquire(cache, paths):
    def one(path):
        assert re.fullmatch(
            r"dataset/raw/[A-G](?:m|5)?/(?:open|barre\d+)-down-enya-direct-001\.wav",
            path,
        )
        wav = cache / path
        jams = wav.with_suffix(".jams")
        fetch(f"{BASE}/{path}", wav)
        fetch(f"{BASE}/{path[:-4]}.jams", jams)
        data = json.loads(jams.read_text())["sandbox"]["ogcp"]
        frets = data["fretboard"]
        assert data["technique"] == "down" and len(frets) == 6
        truth = sorted({p + int(f) for p, f in zip(TUNING, frets) if str(f).isdigit()})
        return {
            "id": path,
            "truth": truth,
            "frets": frets,
            "sha256": hashlib.sha256(wav.read_bytes()).hexdigest(),
            "annotation_sha256": hashlib.sha256(jams.read_bytes()).hexdigest(),
        }

    with ThreadPoolExecutor(max_workers=5) as pool:
        return list(pool.map(one, paths))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True, type=Path)
    p.add_argument("--exe", required=True, type=Path)
    a = p.parse_args()
    cache = a.cache
    info = json.loads((cache / "info.json").read_text())
    assert info["sha"] == REV
    paths = sorted(
        v["rfilename"]
        for v in info["siblings"]
        if re.fullmatch(
            r"dataset/raw/[A-G](?:m|5)?/(?:open|barre\d+)-down-enya-direct-001\.wav",
            v["rfilename"],
        )
    )
    manifest = cache / "manifest.json"
    if not manifest.exists():
        refs = acquire(cache, paths)
        manifest.write_text(json.dumps(refs, indent=2))
    else:
        refs = json.loads(manifest.read_text())
    assert len(refs) == len(paths) == 54
    rows = []
    for i, r in enumerate(refs):
        y, _ = librosa.load(cache / r["id"], sr=SR, mono=True)
        env = np.sqrt(
            np.maximum(uniform_filter1d(y.astype(float) ** 2, size=int(SR * 0.012)), 0)
        )
        start = max(0, int(np.flatnonzero(env > max(env) * 0.12)[0]) - int(0.05 * SR))
        y = y[start : start + 2 * SR]
        y = y / max(abs(y)) * 0.86
        tmp = cache / "inference.wav"
        sf.write(tmp, y, SR, subtype="FLOAT")
        # Evaluate without revealing annotations or filenames to either model.
        b = sorted({int(e.midi) for e in detect_events_poly(tmp)})
        s = sorted({p for typ, p, t in infer(a.exe, y, SR, []) if typ == 0})
        row = dict(**r, start_sec=start / SR, **choices(b, s))
        row["harmonic_fp"] = {
            k: sum(
                harmonic_parent(p, r["truth"]) for p in set(row[k]) - set(r["truth"])
            )
            for k in ("bp", "sound", "intersection", "parent_veto")
        }
        rows.append(row)
        print(i, r["id"], r["truth"], "BP", b, "Sound", s, flush=True)
        keys = [k for k in choices([], []) if k != "uncertain"]
        report = {
            "source": "https://github.com/Zaosusu/ogcp-pilot",
            "dataset_revision": REV,
            "rows": rows,
            "metrics": {
                k: metric([{"truth": v["truth"], "pred": v[k]} for v in rows])
                for k in keys
            },
            "by_pitch_count": {
                str(n): {
                    k: metric(
                        [
                            {"truth": v["truth"], "pred": v[k]}
                            for v in rows
                            if len(v["truth"]) == n
                        ]
                    )
                    for k in keys
                }
                for n in sorted({len(v["truth"]) for v in rows})
            },
        }
        (cache / "results.json").write_text(json.dumps(report, indent=2))
    print(report["metrics"], flush=True)


if __name__ == "__main__":
    main()
