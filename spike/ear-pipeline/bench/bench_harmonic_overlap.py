"""Local, deterministic isolated-tone tests. No songs/datasets or network audio."""

from pathlib import Path
from dataclasses import asdict
import argparse, json, time, os
import numpy as np
import soundfile as sf
from scipy.optimize import linear_sum_assignment
from earpipe.services.ear.poly import detect_events_poly
from earpipe.services.ear.postfilter import cleanup_upper_harmonics, apply_postfilter
from earpipe.services.ear.octave_arbiter import (
    complete_fifths,
    arbitrate_octaves,
    complete_missed_strokes,
)

SR = 22050
N = int(2.6 * SR)
ROOT = 48
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output-dir", required=True, type=Path)
args = parser.parse_args()
OUT = args.output_dir
OUT.mkdir(parents=True, exist_ok=True)
os.environ["EARPIPE_FORBID_NET"] = "1"


def tone(midi, on, dur, amp, partials=(1, 0.5, 0.3, 0.16, 0.09, 0.05), phase=0.0):
    y = np.zeros(N)
    a = round(on * SR)
    n = round(dur * SR)
    t = np.arange(n) / SR
    env = (
        np.minimum(1, t / 0.012)
        * np.minimum(1, np.maximum(0, (dur - t) / 0.035))
        * np.exp(-t * 0.95)
    )
    f = 440 * 2 ** ((midi - 69) / 12)
    y[a : a + n] = (
        amp
        * env
        * sum(
            h * np.sin(2 * np.pi * f * k * t + phase) for k, h in enumerate(partials, 1)
        )
    )
    return y


lower = tone(ROOT, 0.25, 1.65, 0.28)
upper = tone(ROOT + 12, 0.25, 1.65, 0.16, partials=(1,))
ambiguous = lower + upper
cases = {
    "root_only_strong_partials": (lower, [(ROOT, 0.25, 1.9)]),
    "octave_simultaneous": (
        lower + tone(ROOT + 12, 0.25, 1.65, 0.14),
        [(ROOT, 0.25, 1.9), (ROOT + 12, 0.25, 1.9)],
    ),
    "octave_delayed": (
        lower + tone(ROOT + 12, 0.90, 0.80, 0.15),
        [(ROOT, 0.25, 1.9), (ROOT + 12, 0.90, 1.7)],
    ),
    "octave_weak_delayed": (
        lower + tone(ROOT + 12, 0.90, 0.80, 0.025),
        [(ROOT, 0.25, 1.9), (ROOT + 12, 0.90, 1.7)],
    ),
    "harmonic19_delayed": (
        lower + tone(ROOT + 19, 0.90, 0.80, 0.14),
        [(ROOT, 0.25, 1.9), (ROOT + 19, 0.90, 1.7)],
    ),
    "harmonic24_simultaneous": (
        lower + tone(ROOT + 24, 0.25, 1.65, 0.10),
        [(ROOT, 0.25, 1.9), (ROOT + 24, 0.25, 1.9)],
    ),
    "nonharmonic_dyad": (
        lower + tone(ROOT + 7, 0.25, 1.65, 0.17),
        [(ROOT, 0.25, 1.9), (ROOT + 7, 0.25, 1.9)],
    ),
    "weak_fundamental": (
        tone(ROOT, 0.25, 1.65, 0.23, partials=(0.12, 1, 0.65, 0.25, 0.12)),
        [(ROOT, 0.25, 1.9)],
    ),
    "ambiguous_one_note": (ambiguous, [(ROOT, 0.25, 1.9)]),
    "ambiguous_two_notes_identical": (
        ambiguous.copy(),
        [(ROOT, 0.25, 1.9), (ROOT + 12, 0.25, 1.9)],
    ),
    "silence": (np.zeros(N), []),
}


def score(truth, pred, tol=0.10):
    if not truth or not pred:
        tp = 0
    else:
        cost = np.array(
            [
                [
                    abs(a[1] - p.onset)
                    if a[0] == p.midi and abs(a[1] - p.onset) <= tol
                    else 1000
                    for p in pred
                ]
                for a in truth
            ]
        )
        i, j = linear_sum_assignment(cost)
        tp = int(np.sum(cost[i, j] < 1000))
    fp = len(pred) - tp
    fn = len(truth) - tp
    return [tp, fp, fn, 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 1.0]


results = {}
for name, (y, truth) in cases.items():
    wav = OUT / (name + ".wav")
    sf.write(wav, y, SR, subtype="FLOAT")
    t = time.monotonic()
    raw = detect_events_poly(wav)
    native = cleanup_upper_harmonics(raw)
    pre = complete_fifths(native, y.astype(np.float32), SR)
    arb = arbitrate_octaves(pre, y.astype(np.float32), SR, context_events=list(native))
    post = complete_missed_strokes(arb, y.astype(np.float32), SR)
    filtered = apply_postfilter(post)
    result = {
        "truth": truth,
        "raw": score(truth, raw),
        "existing_postprocess": score(truth, post),
        "existing_full_postfilter": score(truth, filtered),
        "raw_events": [asdict(e) for e in raw],
        "post_events": [asdict(e) for e in filtered],
        "seconds": round(time.monotonic() - t, 2),
    }
    results[name] = result
    print(
        name,
        result["raw"],
        result["existing_postprocess"],
        result["existing_full_postfilter"],
        flush=True,
    )
    (OUT / "results.json").write_text(json.dumps(results, indent=2))
for key in ("raw", "existing_postprocess", "existing_full_postfilter"):
    t, f, n = np.sum([v[key][:3] for v in results.values()], axis=0)
    print(key, "TP/FP/FN", t, f, n, "micro F1", 2 * t / (2 * t + f + n))
print(
    "identical samples:",
    np.array_equal(
        cases["ambiguous_one_note"][0], cases["ambiguous_two_notes_identical"][0]
    ),
)
