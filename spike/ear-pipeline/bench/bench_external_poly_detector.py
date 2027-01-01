"""Evaluate independently compiled SoundShed polyphonic detector (AGPL).
The external executable accepts raw mono float32, sample rate, optional thresholds;
no vendor weights or code incorporated. All input fixtures are diagnostic CC0.
"""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_blind_chords import PITCHES, metric
from bench_waveform_to_playable_tab import bounds

from earpipe.contracts import QuantizedNote
from earpipe.services.notate.tab_playability import UnplayableTabError, solve_playable


def infer(exe, y, sr, setting):
    with tempfile.NamedTemporaryFile(suffix=".f32") as f:
        np.asarray(y, dtype="<f4").tofile(f.name)
        args = [str(exe), f.name, str(sr), *[str(x) for x in setting]]
        p = subprocess.run(args, check=True, capture_output=True, text=True, timeout=20)
    ev = []
    for line in p.stdout.splitlines():
        t, n, s = line.split(",")
        ev.append((int(t), int(n), float(s)))
    return ev


def analyze(v, ev, d):
    truth = v["truth"]
    active = {}
    intervals = []
    starts = [(p, t) for typ, p, t in ev if typ == 0]
    for typ, p, t in ev:
        if typ == 0:
            if p in active:
                intervals.append((p, active.pop(p), t))
            active[p] = t
        elif typ == 1 and p in active:
            intervals.append((p, active.pop(p), t))
    for p, t in active.items():
        intervals.append((p, t, 2.0))
    pred = sorted({p for p, t in starts if p in PITCHES})
    outband = sorted({p for p, t in starts if p not in PITCHES})
    refs = {}
    for p in truth:
        f = d / f"{v['id']}_truth_{p}.wav"
        if f.exists():
            y, sr = sf.read(f)
            t = bounds(y, sr)
            if t:
                refs[p] = t[0]
    timing = {}
    if len(refs) == len(truth):
        for tol in [0.05, 0.10]:
            pool = list(starts)
            tp = 0
            for p, on in refs.items():
                matches = [
                    (abs(t - on), j)
                    for j, (n, t) in enumerate(pool)
                    if p == n and abs(t - on) <= tol
                ]
                if matches:
                    _, j = min(matches)
                    pool.pop(j)
                    tp += 1
            timing[str(tol)] = {"tp": tp, "fp": len(starts) - tp, "fn": len(truth) - tp}
    notes = []
    for p, on, off in intervals:
        if off <= on:
            continue
        start = round(on * 16) / 8
        end = max(start + 0.125, round(off * 16) / 8)
        notes.append(QuantizedNote(start, end - start, p, 1.0, on, off))
    try:
        solve_playable(notes)
        playable = bool(notes)
    except UnplayableTabError:
        playable = False
    return {
        "id": v["id"],
        "truth": truth,
        "pred": pred,
        "out_of_band": outband,
        "events": starts,
        "retriggers": len(starts) - len({p for p, t in starts}),
        "timing": timing,
        "playable": playable,
    }


def summarize(rows):
    m = metric(rows)
    timings = {}
    for tol in ["0.05", "0.1"]:
        rr = [r["timing"][tol] for r in rows if tol in r["timing"]]
        if rr:
            z = {k: sum(t[k] for t in rr) for k in ["tp", "fp", "fn"]}
            z["f1"] = 2 * z["tp"] / max(1, 2 * z["tp"] + z["fp"] + z["fn"])
            z["cases"] = len(rr)
            timings[tol] = z
    return dict(
        **m,
        extra_out_of_band=sum(len(r["out_of_band"]) for r in rows),
        retriggers=sum(r["retriggers"] for r in rows),
        timing=timings,
        playable=sum(r["playable"] for r in rows),
        exact_playable=sum(
            r["playable"] and set(r["truth"]) == set(r["pred"]) and not r["out_of_band"]
            for r in rows
        ),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, type=Path)
    ap.add_argument("--exe", required=True, type=Path)
    a = ap.parse_args()
    r = a.root
    settings = {"default": [], "soft": [0.75, 0.65], "more_soft": [0.65, 0.55]}
    report = {}
    chosen = "default"
    # Old observed fixtures are comparison/validation only. Selecting threshold never uses fresh Emily.
    for ds in [
        "real-sample-chords",
        "freepats-chords",
        "temporal-new",
        "live-chords",
        "direct-new",
    ]:
        d = r / ds
        refs = json.loads(
            (
                d / ("live-results.json" if ds == "live-chords" else "manifest.json")
            ).read_text()
        )["rows"]
        report[ds] = {}
        for k, s in settings.items():
            if ds not in ["real-sample-chords", "freepats-chords"] and k not in [
                "default",
                chosen,
            ]:
                continue
            rows = []
            for v in refs:
                y, sr = sf.read(d / f"{v['id']}.wav")
                ev = infer(a.exe, y, sr, s)
                rows.append(analyze(v, ev, d))
            report[ds][k] = {"metrics": summarize(rows), "rows": rows}
            print(ds, k, report[ds][k]["metrics"], flush=True)
        if ds == "freepats-chords":
            chosen = max(
                settings,
                key=lambda k: (
                    sum(
                        report[t][k]["metrics"]["all_notes"]
                        for t in ["real-sample-chords", "freepats-chords"]
                    )
                    if sum(
                        report[t][k]["metrics"]["fp"]
                        for t in ["real-sample-chords", "freepats-chords"]
                    )
                    <= 30
                    else -1,
                    sum(
                        report[t][k]["metrics"]["exact"]
                        for t in ["real-sample-chords", "freepats-chords"]
                    ),
                ),
            )
            report["selected"] = chosen
            print("selected", chosen, flush=True)
        (r / "soundshed-audit/results.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
