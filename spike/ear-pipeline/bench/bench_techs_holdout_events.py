"""Held-out isolated chord exercises; independent per-string MIDI scoring.

Predeclared filenames across both performers, fixed cells (no reference-guided
cropping), matched note events, and pitch-preserving physical TAB validation.
No songs or reference notes supplied to inference.
"""

import argparse
import concurrent.futures
import hashlib
import json
import subprocess
from pathlib import Path

import soundfile as sf
from bench_blind_chords import metric
from bench_external_poly_detector import infer
from bench_physical_veto import harmonic_parent
from bench_techs_recorded_eq import BASE, REV, SR
from fetch_cc0_diagnostic_samples import fetch

from earpipe.contracts import QuantizedNote
from earpipe.services.notate.tab_playability import UnplayableTabError, solve_playable

NAMES = [
    f"P{p}_chords_{q}"
    for p in (1, 2)
    for q in ("Set1_7", "Set1_aug", "Set1_dim", "Drop3_7")
]
DURATION = 3.75
TOL = 0.10


def prepare(cache):
    blind = cache / "blind"
    blind.mkdir(parents=True, exist_ok=True)

    def download(name):
        for ext in ("wav", "jams"):
            fetch(f"{BASE}/{name}.{ext}", cache / f"{name}.{ext}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(download, NAMES))
    rows = []
    for name in NAMES:
        y, sr = sf.read(cache / f"{name}.wav", dtype="float32")
        assert sr == SR and y.ndim == 1
        annotations = json.loads((cache / f"{name}.jams").read_text())["annotations"]
        assert len(annotations) == 6
        assert all(
            a["namespace"] == "note_midi" and a["sandbox"]["strum_annotated"]
            for a in annotations
        )
        for j in range(10):
            start = j * 4
            clip = y[int(start * sr) : int((start + DURATION) * sr)]
            assert len(clip) == int(DURATION * sr)
            key = f"{len(rows):03}"
            sf.write(
                blind / f"{key}.wav", clip / max(abs(clip)) * 0.86, sr, subtype="FLOAT"
            )
            events = []
            for a in annotations:
                string = int(a["annotation_metadata"]["data_source"])
                for n in a["data"]:
                    on = max(0.0, float(n["time"]) - start)
                    off = min(DURATION, float(n["time"]) + float(n["duration"]) - start)
                    if off > on:
                        events.append(
                            [int(n["value"]), round(on, 5), round(off, 5), string]
                        )
            rows.append(
                {"key": key, "source": name, "start": start, "reference": events}
            )
    (cache / "refs.json").write_text(json.dumps(rows, indent=2))
    return rows


def sound_intervals(exe, path):
    y, sr = sf.read(path)
    starts = {}
    notes = []
    for typ, p, t in infer(exe, y, sr, []):
        t = max(0.0, min(DURATION, t))
        if p in starts:
            notes.append([p, starts.pop(p), t])
        if typ == 0:
            starts[p] = t
    return notes + [[p, t, DURATION] for p, t in starts.items()]


def matches(ref, pred, offset=False):
    # Maximum cardinality one-to-one, with closest timing preferred.
    adj = [
        [
            j
            for j, b in sorted(enumerate(pred), key=lambda v: abs(v[1][1] - a[1]))
            if a[0] == b[0]
            and abs(a[1] - b[1]) <= TOL
            and (not offset or abs(a[2] - b[2]) <= max(0.05, 0.2 * (a[2] - a[1])))
        ]
        for a in ref
    ]
    pairs = {}

    def visit(i, seen):
        for j in adj[i]:
            if j not in seen:
                seen.add(j)
                if j not in pairs or visit(pairs[j], seen):
                    pairs[j] = i
                    return True
        return False

    for i in range(len(ref)):
        visit(i, set())
    return pairs


def playable(events):
    notes = []
    for p, on, off in events:
        # 120 bpm, sixteenth-of-beat grid (31.25 ms).
        a = round(on * 32) / 16
        b = max(a + 1 / 16, round(off * 32) / 16)
        notes.append(QuantizedNote(a, b - a, p, 1.0, on, off))
    try:
        return (
            [
                {
                    "note_id": f.note_id,
                    "string": f.string,
                    "fret": f.fret,
                    "finger": f.finger,
                }
                for f in solve_playable(notes)
            ]
            if notes
            else None
        )
    except UnplayableTabError:
        return None


def evaluate(rows, bp, sound, cache):
    def cut(events, d):
        return [e[:3] for e in events if 40 <= e[0] <= 88 and e[2] - e[1] >= d]

    for r in rows:
        truth = cut(r["reference"], 0.20)
        strings = [
            e[3] for e in r["reference"] if 40 <= e[0] <= 88 and e[2] - e[1] >= 0.20
        ]
        r["truth"] = truth
        r["ref_tab_feasible"] = playable(truth) is not None
        overlaps = {
            i
            for i, a in enumerate(truth)
            if any(
                i != j
                and strings[i] != strings[j]
                and harmonic_parent(a[0], [b[0]])
                and min(a[2], b[2]) - max(a[1], b[1]) >= 0.20
                for j, b in enumerate(truth)
            )
        }
        r["overlaps"] = sorted(overlaps)
        r["modes"] = {}
        for d in (0.05, 0.20):
            a, b = cut(bp[r["key"]], d), cut(sound[r["key"]], d)
            intersection = [a[i] for i in sorted(matches(a, b).values())]
            for k, v in (("bp", a), ("sound", b), ("intersection", intersection)):
                m = matches(truth, v)
                off = matches(truth, v, True)
                p = playable(v)
                r["modes"][f"{k}_{d}"] = {
                    "events": v,
                    "timing_tp": len(m),
                    "offset_tp": len(off),
                    "overlap_tp": len(overlaps & set(m.values())),
                    "overlap_pitch": sum(
                        truth[i][0] in {e[0] for e in v} for i in overlaps
                    ),
                    "exact_pitch": {e[0] for e in v} == {e[0] for e in truth},
                    "exact_onset": len(m) == len(v) == len(truth),
                    "exact_offset": len(off) == len(v) == len(truth),
                    "tab": p,
                }

    def summarize(rr):
        out = {}
        for k in rr[0]["modes"]:
            m = [r["modes"][k] for r in rr]
            z = metric(
                [
                    {
                        "truth": sorted({e[0] for e in r["truth"]}),
                        "pred": sorted({e[0] for e in r["modes"][k]["events"]}),
                    }
                    for r in rr
                ]
            )
            ref = sum(len(r["truth"]) for r in rr)
            pred = sum(len(x["events"]) for x in m)
            tp = sum(x["timing_tp"] for x in m)
            off = sum(x["offset_tp"] for x in m)
            out[k] = {
                "pitch": z,
                "n": len(rr),
                "onset_tp": tp,
                "onset_fp": pred - tp,
                "onset_fn": ref - tp,
                "onset_f1": 2 * tp / max(1, ref + pred),
                "offset_f1": 2 * off / max(1, ref + pred),
                "exact_onset": sum(x["exact_onset"] for x in m),
                "exact_offset": sum(x["exact_offset"] for x in m),
                "physical_pass": sum(x["tab"] is not None for x in m),
                "exact_onset_tab": sum(
                    x["exact_onset"] and x["tab"] is not None for x in m
                ),
                "exact_pitch_tab": sum(
                    x["exact_pitch"] and x["tab"] is not None for x in m
                ),
                "overlap_tp": sum(x["overlap_tp"] for x in m),
                "overlap_pitch": sum(x["overlap_pitch"] for x in m),
                "left_clipped_reference": sum(
                    e[1] == 0 for r in rr for e in r["truth"]
                ),
                "right_clipped_reference": sum(
                    e[2] == DURATION for r in rr for e in r["truth"]
                ),
                "overlap_ref": sum(len(r["overlaps"]) for r in rr),
                "reference_physical_pass": sum(r["ref_tab_feasible"] for r in rr),
            }
        return out

    report = {
        "source_revision": REV,
        "names": NAMES,
        "metrics": summarize(rows),
        "by_player": {
            f"P{i}": summarize([r for r in rows if r["source"].startswith(f"P{i}_")])
            for i in (1, 2)
        },
        "rows": rows,
        "sha256": {
            f"{n}.{ext}": hashlib.sha256(
                (cache / f"{n}.{ext}").read_bytes()
            ).hexdigest()
            for n in NAMES
            for ext in ("wav", "jams")
        },
    }
    (cache / "results.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report["metrics"], indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--bp-python", type=Path, required=True)
    p.add_argument("--exe", type=Path, required=True)
    a = p.parse_args()
    rows = prepare(a.cache)
    print("prepared", len(rows), flush=True)
    subprocess.run(
        [
            str(a.bp_python),
            str(Path(__file__).with_name("techs_bp_event_worker.py")),
            str(a.cache / "blind"),
            str(a.cache / "bp-events.json"),
        ],
        check=True,
    )
    sound = {}
    for r in rows:
        sound[r["key"]] = sound_intervals(a.exe, a.cache / "blind" / f"{r['key']}.wav")
        print("sound", r["key"], flush=True)
    (a.cache / "sound-events.json").write_text(json.dumps(sound, indent=2))
    evaluate(rows, json.loads((a.cache / "bp-events.json").read_text()), sound, a.cache)
