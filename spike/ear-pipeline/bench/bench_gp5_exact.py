"""Audit existing basic chord exercise event caches, no new audio or songs."""

import argparse
import json
from collections import Counter
from pathlib import Path

from bench_four_model_fusion import MODELS, fusion
from bench_harmonica_comparison import cut
from bench_tab_roundtrip import quantize

from earpipe.services.notate.guitarpro_exact import (
    read_gp5_events,
    write_guitarpro_exact,
)
from earpipe.services.notate.guitarpro_export import write_guitarpro


def run(root, out):
    out.mkdir(parents=True, exist_ok=True)
    models = {m: json.loads((root / f"{m}-events.json").read_text()) for m in MODELS}
    rows = []
    for row in json.loads((root / "refs.json").read_text()):
        key = row["key"]
        notes = quantize(fusion({m: cut(p[key]) for m, p in models.items()}))
        expected = Counter(
            (n.midi, round(n.start_beats * 960), round(n.dur_beats * 960))
            for n in notes
        )
        result = {"source": row["source"], "expected": len(notes)}
        for name, writer in (
            ("legacy", write_guitarpro),
            ("strict", write_guitarpro_exact),
        ):
            try:
                p = writer(notes, out / f"{key}-{name}.gp5")
                got, tempo = read_gp5_events(p)
                sig = Counter()
                for (pitch, start, duration, *_), count in got.items():
                    sig[pitch, start, duration] += count
                result[name] = {
                    "reopened": True,
                    "exact": sig == expected and tempo == 120,
                    "read_notes": sum(sig.values()),
                    "exact_events": sum((sig & expected).values()),
                }
            except (ValueError, RuntimeError) as exc:
                result[name] = {"exact": False, "error": str(exc)}
        rows.append(result)
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args()
    r = run(a.root, a.out)
    (a.out / "results.json").write_text(json.dumps(r, indent=2))
    print(json.dumps(r, indent=2))
