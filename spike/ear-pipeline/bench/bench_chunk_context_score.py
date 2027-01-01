"""Compare last half-second using real right context vs clipped audio; no truth in inference."""

import json
import os
from pathlib import Path

from bench_four_model_fusion import MODELS, fusion
from bench_harmonica_comparison import cut, scores
from bench_techs_holdout_events import matches

BASE = Path(os.environ.get("EARONPAPER_BENCH_BASE", "/tmp/earonpaper-rd"))
OUT = BASE / "context-probe"


def evaluate(subset):
    root = BASE / subset
    dest = OUT / subset
    if not all((dest / f"{m}-events.json").exists() for m in MODELS):
        return {}
    original = {m: json.loads((root / f"{m}-events.json").read_text()) for m in MODELS}
    context = {m: json.loads((dest / f"{m}-events.json").read_text()) for m in MODELS}
    refs = json.loads((root / "refs.json").read_text())
    rows = {}
    for r in refs:
        k = r["key"]
        if not all(k in a for a in context.values()):
            continue
        base = fusion({m: cut(original[m][k]) for m in MODELS})
        ctx = fusion({m: cut(context[m][k]) for m in MODELS})
        tail = [
            [p, on + 34, min(40, off + 34)] for p, on, off in ctx if 5.5 <= on < 6.0
        ]
        new = sorted([e for e in base if e[1] < 39.5] + tail, key=lambda e: e[1])
        # Artificial cut at 40s can classify a normal note as short.
        anns = json.loads((root / f"{r['source']}.jams").read_text())["annotations"]
        raw_truth = []
        for a in anns:
            st = int(a["annotation_metadata"]["data_source"])
            for n in a["data"]:
                on = float(n["time"])
                off = on + float(n["duration"])
                p = int(n["value"])
                if 0 <= on < 40 and off > on:
                    raw_truth.append([p, on, off, st])
        ref = cut(r["ref"])
        ref_uncut = [
            a for a in raw_truth if 40 <= a[0] <= 88 and min(40, a[2]) - a[1] >= 0.05
        ]
        short = {i for i, a in enumerate(ref) if a[2] - a[1] < 0.2}
        censored = {
            i
            for i, a in enumerate(ref)
            if i in short
            and a[2] == 40
            and any(
                b[0] == a[0]
                and abs(b[1] - a[1]) < 1e-6
                and b[2] > 40
                and b[2] - b[1] >= 0.2
                for b in ref_uncut
            )
        }
        for method, p in [("baseline", base), ("context", new)]:
            s = scores(r["ref"], p)
            mat = matches(ref, p)
            true = [
                a[:3] for a in raw_truth if 40 <= a[0] <= 88 and a[2] - a[1] >= 0.05
            ]
            true_mat = matches(true, p)
            s.update(
                full_duration_ref=len(true),
                full_duration_tp=len(true_mat),
                full_tail_ref=sum(a[1] >= 39.5 for a in true),
                full_tail_tp=sum(true[i][1] >= 39.5 for i in true_mat.values()),
            )
            s.update(
                censored_short=len(censored),
                censored_short_tp=len(censored & set(mat.values())),
                true_short=len(short - censored),
                true_short_tp=len((short - censored) & set(mat.values())),
                tail_ref=sum(t[1] >= 39.5 for t in ref),
                tail_pred=sum(t[1] >= 39.5 for t in p),
                tail_tp=sum(ref[i][1] >= 39.5 for i in mat.values()),
            )
            rows.setdefault(method, []).append(s)
    out = {}
    for m, rr in rows.items():
        z = {k: sum(r[k] for r in rr) for k in rr[0]}
        z["on_f1"] = 2 * z["on"] / max(1, z["pred"] + z["ref"])
        z["off_f1"] = 2 * z["off"] / max(1, z["pred"] + z["ref"])
        z["full_duration_on_f1"] = (
            2 * z["full_duration_tp"] / max(1, z["pred"] + z["full_duration_ref"])
        )
        z["n"] = len(rr)
        out[m] = z
    return out


if __name__ == "__main__":
    result = {s: evaluate(s) for s in ("techs-continuous", "techs-fusion-fresh")}
    (OUT / "summary.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
