"""Held-out continuous diagnostic chords, no artificial internal window cuts.

Fixed 40 seconds of eight new isolated-chord exercise files. Independent
per-string MIDI is used only in evaluation. Compare fixed 50/200ms detector
duration thresholds against both reference thresholds. No music excerpts.
"""

import argparse
import concurrent.futures
import hashlib
import json
import subprocess
from pathlib import Path

import bench_techs_holdout_events as held
import soundfile as sf
from bench_physical_veto import harmonic_parent
from bench_techs_recorded_eq import BASE, REV, SR
from fetch_cc0_diagnostic_samples import fetch

NAMES = [
    f"P{p}_chords_{q}"
    for p in (1, 2)
    for q in ("Set1_m7", "Set1_Maj7", "Drop3_Maj7", "Drop3_m7b5")
]
DURATION = 40.0
held.DURATION = DURATION


def prepare(cache):
    blind = cache / "blind"
    blind.mkdir(parents=True, exist_ok=True)

    def download(name):
        for ext in ("wav", "jams"):
            fetch(f"{BASE}/{name}.{ext}", cache / f"{name}.{ext}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(download, NAMES))
    rows = []
    for i, name in enumerate(NAMES):
        y, sr = sf.read(cache / f"{name}.wav", dtype="float32")
        assert sr == SR and y.ndim == 1
        clip = y[: int(DURATION * sr)]
        assert len(clip) == int(DURATION * sr)
        key = f"{i:03}"
        sf.write(
            blind / f"{key}.wav", clip / max(abs(clip)) * 0.86, sr, subtype="FLOAT"
        )
        anns = json.loads((cache / f"{name}.jams").read_text())["annotations"]
        assert len(anns) == 6
        assert all(
            a["namespace"] == "note_midi" and a["sandbox"]["strum_annotated"]
            for a in anns
        )
        events = []
        for a in anns:
            string = int(a["annotation_metadata"]["data_source"])
            for n in a["data"]:
                on, off = float(n["time"]), float(n["time"]) + float(n["duration"])
                if 0 <= on < DURATION and off > on:
                    events.append([int(n["value"]), on, min(off, DURATION), string])
        rows.append(
            {"key": key, "source": name, "ref": sorted(events, key=lambda e: e[1])}
        )
    (cache / "refs.json").write_text(json.dumps(rows, indent=2))
    return rows


def evaluate(rows, bp, sound, cache):
    def cut(events, d):
        return [e[:3] for e in events if 40 <= e[0] <= 88 and e[2] - e[1] >= d]

    for r in rows:
        modes = {}
        for refdur in (0.05, 0.20):
            truth = cut(r["ref"], refdur)
            ref_feasible = held.playable(truth) is not None
            strings = [
                e[3] for e in r["ref"] if 40 <= e[0] <= 88 and e[2] - e[1] >= refdur
            ]
            # Same predefined harmonic-nearness condition and 200ms coexistence.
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
            for d in (0.05, 0.20):
                a, b = cut(bp[r["key"]], d), cut(sound[r["key"]], d)
                inter = [a[i] for i in sorted(held.matches(a, b).values())]
                # Exploratory variants, not independent validation: keep SoundShed
                # intervals when BP agrees or merge adjacent unconfirmed repeats.
                agree_sound = [b[j] for j in sorted(held.matches(a, b))]
                merge_sound = []
                for e in sorted(b, key=lambda t: (t[0], t[1])):
                    if (
                        merge_sound
                        and e[0] == merge_sound[-1][0]
                        and 0 <= e[1] - merge_sound[-1][2] <= 0.10
                        and not any(
                            q[0] == e[0] and abs(q[1] - e[1]) <= 0.10 for q in a
                        )
                    ):
                        merge_sound[-1][2] = max(merge_sound[-1][2], e[2])
                    else:
                        merge_sound.append(e.copy())
                for k, v in (
                    ("bp", a),
                    ("sound", b),
                    ("intersection", inter),
                    ("dev_agree_sound", agree_sound),
                    ("dev_merge_sound", merge_sound),
                ):
                    m = held.matches(truth, v)
                    off = held.matches(truth, v, True)
                    # Count unmatched onsets strictly inside a same-pitch
                    # held reference (potential false note re-trigger).
                    split = sum(
                        j not in m
                        and any(
                            e[0] == t[0] and t[1] + 0.10 < e[1] < t[2] - 0.10
                            for t in truth
                        )
                        for j, e in enumerate(v)
                    )
                    short = {i for i, t in enumerate(truth) if t[2] - t[1] < 0.20}
                    # Physical feasibility uses all predicted events unchanged;
                    # no reference information affects fingering.
                    tab = held.playable(v)
                    modes[f"{k}_{d}_ref{refdur}"] = {
                        "ref": len(truth),
                        "pred": len(v),
                        "onset_tp": len(m),
                        "offset_tp": len(off),
                        "overlap_ref": len(overlaps),
                        "overlap_tp": len(overlaps & set(m.values())),
                        "short_ref": len(short),
                        "short_tp": len(short & set(m.values())),
                        "potential_retrigger_fp": split,
                        "tab_feasible": tab is not None,
                        "reference_feasible": ref_feasible,
                        "exact_onset": len(m) == len(truth) == len(v),
                        "exact_offset": len(off) == len(truth) == len(v),
                        "right_clipped_ref": sum(t[2] == DURATION for t in truth),
                        "left_zero_ref": sum(t[1] == 0 for t in truth),
                    }
        r["modes"] = modes
    summary = {}
    for k in rows[0]["modes"]:
        mode = [r["modes"][k] for r in rows]
        z = {c: sum(x[c] for x in mode) for c in mode[0]}
        z["onset_f1"] = 2 * z["onset_tp"] / max(1, z["ref"] + z["pred"])
        z["offset_f1"] = 2 * z["offset_tp"] / max(1, z["ref"] + z["pred"])
        summary[k] = z
    report = {
        "revision": REV,
        "names": NAMES,
        "duration": DURATION,
        "summary": summary,
        "rows": [
            {"source": r["source"], "key": r["key"], "modes": r["modes"]} for r in rows
        ],
        "sha256": {
            f"{n}.{e}": hashlib.sha256((cache / f"{n}.{e}").read_bytes()).hexdigest()
            for n in NAMES
            for e in ("wav", "jams")
        },
    }
    (cache / "results.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(summary, indent=2))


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
            str(DURATION),
        ],
        check=True,
    )
    sound = {}
    for r in rows:
        sound[r["key"]] = held.sound_intervals(
            a.exe, a.cache / "blind" / f"{r['key']}.wav"
        )
        (a.cache / "sound-events.json").write_text(json.dumps(sound, indent=2))
        print("sound", r["key"], flush=True)
    evaluate(rows, json.loads((a.cache / "bp-events.json").read_text()), sound, a.cache)
