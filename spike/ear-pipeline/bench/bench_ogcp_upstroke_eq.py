"""Paired attack-direction test: 30 five/six-pitch OGCP upstroke recordings.
Independent takes on same instrument, intended fretboard labels only.
No music excerpts or supplied note candidates. Fixed high-pass as in TECHS.
"""

import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from bench_blind_chords import metric
from bench_techs_recorded_eq import bp_batch, sound_batch
from fetch_cc0_diagnostic_samples import fetch
from scipy.ndimage import uniform_filter1d
from scipy.signal import butter, sosfilt

REV = "385308323c32aa493965e3a2d30df1c93f4917b6"
BASE = f"https://huggingface.co/datasets/Zaosusu/ogcp-pilot/resolve/{REV}/"
TUNING = [40, 45, 50, 55, 59, 64]


def prepare(cache, down):
    refs = [
        r
        for r in json.loads((down / "manifest.json").read_text())
        if len(r["truth"]) >= 5
    ]
    available = {
        v["rfilename"] for v in json.loads((down / "info.json").read_text())["siblings"]
    }

    def one(item):
        i, ref = item
        path = ref["id"].replace("-down-", "-up-").replace("-001.wav", "-002.wav")
        assert (
            path in available and "/raw/" in path and "-up-enya-direct-002.wav" in path
        )
        for name in (path, path[:-4] + ".jams"):
            fetch(BASE + name, cache / name)
        j = json.loads((cache / (path[:-4] + ".jams")).read_text())["sandbox"]["ogcp"]
        assert j["technique"] == "up" and j["fretboard"] == ref["frets"]
        return {
            **ref,
            "id": i,
            "source": path,
            "down_source": ref["id"],
            "up_sha": hashlib.sha256((cache / path).read_bytes()).hexdigest(),
            "up_annotation_sha": hashlib.sha256(
                (cache / (path[:-4] + ".jams")).read_bytes()
            ).hexdigest(),
        }

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        rows = list(ex.map(one, enumerate(refs)))
    blind = cache / "blind"
    blind.mkdir(exist_ok=True)
    for row in rows:
        y, _ = librosa.load(cache / row["source"], sr=22050, mono=True)
        env = np.sqrt(np.maximum(uniform_filter1d(y.astype(float) ** 2, size=264), 0))
        start = max(0, int(np.flatnonzero(env > max(env) * 0.12)[0]) - 1102)
        y = y[start : start + 44100]
        hp = sosfilt(butter(1, 180, "highpass", fs=22050, output="sos"), y)
        for view, x in [("raw", y), ("hp", hp)]:
            sf.write(
                blind / f"{row['id']:03}_{view}.wav",
                x / max(abs(x)) * 0.86,
                22050,
                subtype="FLOAT",
            )
    (cache / "refs.json").write_text(json.dumps(rows, indent=2))
    return rows


def evaluate(cache, down, refs):
    b = json.loads((cache / "bp.json").read_text())
    s = json.loads((cache / "sound.json").read_text())
    old = {
        v["id"]: v
        for v in json.loads((down / "combined-results.json").read_text())["rows"]
    }

    def bounded(xs):
        return {p for p in xs if 40 <= p <= 88}

    rows = []
    for r in refs:
        i = r["id"]
        d = old[r["down_source"]]
        br, sr, bh, sh = (
            bounded(v[k])
            for v, k in [
                (b, f"{i:03}_raw"),
                (s, f"{i:03}_raw"),
                (b, f"{i:03}_hp"),
                (s, f"{i:03}_hp"),
            ]
        )
        db, ds = bounded(d["bp"]), bounded(d["sound"])
        modes = {
            "down_bp": db,
            "down_sound": ds,
            "down_union": db | ds,
            "bp": br,
            "sound": sr,
            "union": br | sr,
            "bp_hp": bh,
            "sound_hp": sh,
            "sound_rescue": sr | (bh & sh),
            "bp_rescue": br | (bh & sh),
            "raw_union_rescue": br | sr | (bh & sh),
        }
        rows.append({**r, **{k: sorted(v) for k, v in modes.items()}})

    def get_metrics(rr):
        return {
            k: metric([{"truth": r["truth"], "pred": r[k]} for r in rr]) for k in modes
        }

    def misses(rr, k):
        count = [0] * 6
        total = [0] * 6
        for r in rr:
            for i, (p, f) in enumerate(zip(TUNING, r["frets"])):
                if str(f).isdigit():
                    total[i] += 1
                    count[i] += p + int(f) not in r[k]
        return {"missing_lowE_to_highE": count, "total_lowE_to_highE": total}

    report = {
        "source_revision": REV,
        "metrics": get_metrics(rows),
        "string_misses": {k: misses(rows, k) for k in modes},
        "rows": rows,
    }
    (cache / "results.json").write_text(json.dumps(report, indent=2))
    print(report["metrics"], report["string_misses"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--down", type=Path, required=True)
    p.add_argument("--bp-python", type=Path, required=True)
    p.add_argument("--exe", type=Path, required=True)
    a = p.parse_args()
    refs = prepare(a.cache, a.down)
    bp_batch(a.cache, a.bp_python)
    sound_batch(a.cache, a.exe, refs)
    evaluate(a.cache, a.down, refs)
