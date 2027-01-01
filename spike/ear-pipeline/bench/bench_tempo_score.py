"""Exploratory fixed 0.5x tempo replay: evaluate on existing diagnostic recordings only."""

import json
import os
from pathlib import Path

import bench_techs_holdout_events as match_impl
from bench_four_model_fusion import MODELS, fusion
from bench_harmonica_comparison import cut, scores
from bench_techs_holdout_events import matches

BASE = Path(os.environ.get("EARONPAPER_BENCH_BASE", "/tmp/earonpaper-rd"))
OUT = BASE / "tempo-probe"


def onset_support(note, events, tol):
    return any(note[0] == e[0] and abs(note[1] - e[1]) <= tol for e in events)


def rescue(orig, slow):
    baseline = fusion(orig)
    result = baseline.copy()
    for n in sorted(slow["medium"], key=lambda e: e[1]):
        if not (0.05 <= n[2] - n[1] < 0.2):
            continue
        if not onset_support(n, slow["sound"], 0.05):
            continue
        if sum(onset_support(n, orig[m], 0.1) for m in MODELS) < 2:
            continue
        if any(
            n[0] == p[0] and n[1] - 0.1 < p[2] and n[2] + 0.1 > p[1] for p in result
        ):
            continue
        result.append(n)
    return result


def evaluate(subset):
    root = BASE / subset
    candfile = OUT / subset / "predictions.json"
    if not candfile.exists():
        return {}
    slow = json.loads(candfile.read_text())
    original = {m: json.loads((root / f"{m}-events.json").read_text()) for m in MODELS}
    refs = json.loads((root / "refs.json").read_text())
    rows = {}
    for r in refs:
        key = r["key"]
        if key not in slow:
            continue
        orig = {m: cut(original[m][key]) for m in MODELS}
        pred = {m: cut(slow[key][m]) for m in ("medium", "sound")}
        base = fusion(orig)
        for method, p in {
            "baseline": base,
            "stretched_h": pred["medium"],
            "stretched_s": pred["sound"],
            "rescue": rescue(orig, pred),
        }.items():
            match_impl.TOL = 0.1
            row = scores(r["ref"], p)
            match_impl.TOL = 0.05
            row["on50"] = len(matches(cut(r["ref"]), p))
            rows.setdefault(method, []).append(row)
    out = {}
    for m, rr in rows.items():
        z = {k: sum(r[k] for r in rr) for k in rr[0]}
        z["on_f1"] = 2 * z["on"] / max(1, z["pred"] + z["ref"])
        z["on50_f1"] = 2 * z["on50"] / max(1, z["pred"] + z["ref"])
        z["off_f1"] = 2 * z["off"] / max(1, z["pred"] + z["ref"])
        z["n"] = len(rr)
        out[m] = z
    return out


if __name__ == "__main__":
    result = {s: evaluate(s) for s in ("techs-continuous", "techs-fusion-fresh")}
    (OUT / "summary.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
