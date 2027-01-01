"""Diagnostic isolated Guitar-TECHS chord exercises with per-string MIDI pickup labels.
Source: Pedroza et al., ICASSP 2025; CC BY 4.0, public mirror pinned.
No music excerpts. Fixed time grid and filter, no labels used in inference.
"""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import soundfile as sf
from bench_blind_chords import metric
from bench_external_poly_detector import infer
from bench_physical_veto import harmonic_parent
from fetch_cc0_diagnostic_samples import fetch
from scipy.signal import butter, sosfilt

REV = "4448053ced18e67a9f66bfab47ac2de3cc0b4521"
NAMES = [
    f"P{player}_chords_{q}"
    for player in (1, 2)
    for q in ("Set1_maj", "Set4_maj", "Set2_m7", "Drop3_m7")
]
SR = 22050
BASE = f"https://huggingface.co/datasets/ryangowe/guitar-chord-mix/resolve/{REV}/clips/guitar-techs"


def prepare(cache):
    blind = cache / "blind"
    blind.mkdir(exist_ok=True)
    refs = []
    for name in NAMES:
        source = cache / f"{name}.wav"
        ann = cache / f"{name}.jams"
        fetch(f"{BASE}/{name}.wav", source)
        fetch(f"{BASE}/{name}.jams", ann)
        y, sr = sf.read(source, dtype="float32")
        assert sr == SR and y.ndim == 1
        # The input files are repeated chord exercises, not song excerpts.
        # First ten fixed 4-second cells, 3.75s audio, independent of note labels.
        notes = json.loads(ann.read_text())["annotations"]
        assert len(notes) == 6
        assert all(
            v["namespace"] == "note_midi" and v["sandbox"]["strum_annotated"]
            for v in notes
        )
        for j in range(10):
            start, stop = j * 4, j * 4 + 3.75
            clip = y[int(start * sr) : int(stop * sr)]
            assert len(clip) == int(3.75 * sr)
            # Fixed single-pole 180 Hz high-pass; removes some bass dominance.
            hp = sosfilt(butter(1, 180, "highpass", fs=sr, output="sos"), clip)
            i = len(refs)
            sf.write(
                blind / f"{i:03}_raw.wav",
                clip / max(abs(clip)) * 0.86,
                sr,
                subtype="FLOAT",
            )
            sf.write(
                blind / f"{i:03}_hp.wav", hp / max(abs(hp)) * 0.86, sr, subtype="FLOAT"
            )
            # Independently captured MIDI is reference only. Exclude pickup
            # glitches whose actual overlap with this window is < 0.20 seconds.
            unique = set()
            events = []
            short = []
            for v in notes:
                string = int(v["annotation_metadata"]["data_source"])
                for n in v["data"]:
                    on, off = float(n["time"]), float(n["time"]) + float(n["duration"])
                    overlap = min(stop, off) - max(start, on)
                    if overlap <= 0:
                        continue
                    ev = [
                        string,
                        int(n["value"]),
                        round(on - start, 4),
                        round(off - start, 4),
                    ]
                    if overlap < 0.20:
                        short.append(ev)
                    else:
                        unique.add(ev[1])
                        events.append(ev)
            refs.append(
                {
                    "id": i,
                    "source": name,
                    "start": start,
                    "truth": sorted(unique),
                    "events": events,
                    "short_reference_events": short,
                }
            )
    (cache / "refs.json").write_text(json.dumps(refs, indent=2))
    return refs


def bp_batch(cache, python):
    # Execute only the known local worker's equivalent settings in one process,
    # to avoid repeated TensorFlow startup. No labels passed.
    r = subprocess.run(
        [
            str(python),
            str(Path(__file__).with_name("techs_bp_batch_worker.py")),
            str(cache / "blind"),
            str(cache / "bp.json"),
        ],
        check=True,
    )
    return r.returncode


def sound_batch(cache, exe, refs):
    out = {}
    for r in refs:
        for view in ("raw", "hp"):
            key = f"{r['id']:03}_{view}"
            y, sr = sf.read(cache / "blind" / f"{key}.wav")
            out[key] = sorted({p for typ, p, t in infer(exe, y, sr, []) if typ == 0})
        (cache / "sound.json").write_text(json.dumps(out, indent=2))
        print(r["id"], flush=True)
    return out


def evaluate(cache, refs):
    b = json.loads((cache / "bp.json").read_text())
    s = json.loads((cache / "sound.json").read_text())
    rows = []

    def bounded(xs):
        return {p for p in xs if 40 <= p <= 88}

    for r in refs:
        i = r["id"]
        br, sr, bh, sh = (
            bounded(v[k])
            for v, k in [
                (b, f"{i:03}_raw"),
                (s, f"{i:03}_raw"),
                (b, f"{i:03}_hp"),
                (s, f"{i:03}_hp"),
            ]
        )
        modes = {
            "bp": br,
            "sound": sr,
            "union": br | sr,
            "intersection": br & sr,
            "bp_hp": bh,
            "sound_hp": sh,
            "hp_agree": bh & sh,
            "sound_rescue": sr | (bh & sh),
            "bp_rescue": br | (bh & sh),
            "raw_union_rescue": br | sr | (bh & sh),
            "four_union": br | sr | bh | sh,
        }
        overlap_truth = sorted(
            {
                p
                for string, p, on, off in r["events"]
                if any(
                    string != other
                    and harmonic_parent(p, [q])
                    and min(off, end) - max(on, start) >= 0.20
                    for other, q, start, end in r["events"]
                )
            }
        )
        rows.append(
            {
                **r,
                **{k: sorted(v) for k, v in modes.items()},
                "overlap_truth": overlap_truth,
            }
        )
    keys = list(modes)

    def get_metrics(rr):
        return {
            k: metric([{"truth": r["truth"], "pred": r[k]} for r in rr]) for k in keys
        }

    # All fixed windows kept, even if picked MIDI yields an atypical note count.
    report = {
        "source_revision": REV,
        "names": NAMES,
        "rows": rows,
        "metrics": get_metrics(rows),
        "by_player": {
            f"P{i}": get_metrics([r for r in rows if r["source"].startswith(f"P{i}_")])
            for i in (1, 2)
        },
        "by_count": {
            str(n): get_metrics([r for r in rows if len(r["truth"]) == n])
            for n in sorted({len(r["truth"]) for r in rows})
        },
        "audio_sha256": {
            name: hashlib.sha256((cache / f"{name}.wav").read_bytes()).hexdigest()
            for name in NAMES
        },
        "annotation_sha256": {
            name: hashlib.sha256((cache / f"{name}.jams").read_bytes()).hexdigest()
            for name in NAMES
        },
    }
    overlap_rows = [r for r in rows if r["overlap_truth"]]
    report["actual_harmonic_overlap"] = {
        k: {
            "overlapping_truth_pitches": sum(
                len(r["overlap_truth"]) for r in overlap_rows
            ),
            "detected": sum(
                len(set(r["overlap_truth"]) & set(r[k])) for r in overlap_rows
            ),
            "exact_windows": sum(set(r["truth"]) == set(r[k]) for r in overlap_rows),
            "false_pitches": sum(
                len(set(r[k]) - set(r["truth"])) for r in overlap_rows
            ),
            "n": len(overlap_rows),
        }
        for k in keys
    }
    report["reference_short_event_count"] = sum(
        len(r["short_reference_events"]) for r in rows
    )
    (cache / "results.json").write_text(json.dumps(report, indent=2))
    print(report["metrics"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--bp-python", type=Path, required=True)
    p.add_argument("--exe", type=Path, required=True)
    a = p.parse_args()
    refs = prepare(a.cache)
    bp_batch(a.cache, a.bp_python)
    sound_batch(a.cache, a.exe, refs)
    evaluate(a.cache, refs)
