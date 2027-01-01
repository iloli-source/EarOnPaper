import argparse
import json
from pathlib import Path

import soundfile as sf
from bench_blind_chords import PITCHES, metric

from earpipe.services.ear.octave_arbiter import (
    arbitrate_octaves,
    complete_fifths,
    complete_missed_strokes,
)
from earpipe.services.ear.poly import detect_events_poly
from earpipe.services.ear.postfilter import apply_postfilter, cleanup_upper_harmonics

ap = argparse.ArgumentParser()
ap.add_argument("--case-dir", required=True, type=Path)
d = ap.parse_args().case_dir
r = json.loads((d / "fusion-results.json").read_text())
rows = {k: [] for k in ("bp_raw", "bp_default", "bp_filtered")}
for row in r["rows"]:
    wav = d / f"test-{row['id']}.wav"
    y, sr = sf.read(wav, dtype="float32")
    raw = detect_events_poly(wav)
    native = cleanup_upper_harmonics(raw)
    pre = complete_fifths(native, y, sr)
    arb = arbitrate_octaves(pre, y, sr, context_events=list(native))
    post = complete_missed_strokes(arb, y, sr)
    for k, e in zip(rows, [raw, post, apply_postfilter(post)]):
        rows[k].append(
            {
                "id": row["id"],
                "truth": row["truth"],
                "pred": sorted({int(x.midi) for x in e if x.midi in PITCHES}),
            }
        )
    (d / "fusion-filtered-results.json").write_text(
        json.dumps(
            {k: {"metrics": metric(v), "rows": v} for k, v in rows.items()}, indent=2
        )
    )
    print(row["id"], {k: v[-1]["pred"] for k, v in rows.items()}, flush=True)
print({k: metric(v) for k, v in rows.items()}, flush=True)
