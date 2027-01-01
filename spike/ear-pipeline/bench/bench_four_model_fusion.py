"""Frozen 3-of-4 event consensus; score held reference only after inference."""

import argparse
import json
from collections import Counter
from pathlib import Path

from bench_harmonica_comparison import cut, scores

MODELS = ("medium", "sound", "bp", "jit")


def fusion(events):
    # One event per model per cluster; H onset preferred, S duration preferred.
    # This deterministic policy is frozen before transfer-set scoring.
    clusters = []
    for model in MODELS:
        for e in sorted(events[model], key=lambda v: v[1]):
            candidates = [
                (abs(c["anchor"][1] - e[1]), k)
                for k, c in enumerate(clusters)
                if model not in c["votes"]
                and c["anchor"][0] == e[0]
                and abs(c["anchor"][1] - e[1]) <= 0.10000001
            ]
            if candidates:
                clusters[min(candidates)[1]]["votes"][model] = e
            else:
                clusters.append({"anchor": e, "votes": {model: e}})
    out = []
    for c in clusters:
        v = c["votes"]
        if len(v) >= 3:
            head = v.get("medium", v.get("sound", c["anchor"]))
            off = v.get("sound", head)[2]
            out.append([head[0], head[1], off if off > head[1] else head[2]])
    return sorted(out, key=lambda v: v[1])


def evaluate(root, cache):
    refs = json.loads((root / "refs.json").read_text())
    predictions = {
        m: json.loads((cache / f"{m}-events.json").read_text()) for m in MODELS
    }
    report = {}
    for r in refs:
        k = r["key"]
        v = {m: cut(p[k]) for m, p in predictions.items()}
        v["consensus"] = fusion(v)
        for m, events in v.items():
            report.setdefault(m, []).append(
                {"source": r["source"], **scores(r["ref"], events)}
            )
    result = {}
    for m, rows in report.items():
        total = {k: sum(row[k] for row in rows) for k in rows[0] if k != "source"}
        for key in ("on", "off"):
            total[f"{key}_f1"] = 2 * total[key] / max(1, total["pred"] + total["ref"])
        result[m] = {"summary": total, "rows": rows}
    return result


def pitch_sets(base):
    refs = json.loads((base / "resolver-new/results.json").read_text())["rows"]
    h = json.loads((base / "harmonica-audit/comparison.json").read_text())["fsbs"][
        "medium"
    ]["rows"]
    j = json.loads((base / "jit-audit/results.json").read_text())["rows"]
    out = []
    for a, b, c in zip(refs, h, j, strict=True):
        assert str(a["id"]) == str(b["id"]) == str(c["id"])
        votes = Counter([*a["bp"], *a["sound"], *b["pred"], *c["pred"]])
        pred = {p for p, v in votes.items() if v >= 3}
        truth = set(a["truth"])
        out.append(
            {
                "id": a["id"],
                "truth": sorted(truth),
                "pred": sorted(pred),
                "tp": len(pred & truth),
                "fp": len(pred - truth),
                "fn": len(truth - pred),
                "exact": pred == truth,
            }
        )
    summary = {k: sum(r[k] for r in out) for k in ("tp", "fp", "fn", "exact")}
    summary["f1"] = (
        2 * summary["tp"] / (2 * summary["tp"] + summary["fp"] + summary["fn"])
    )
    return {"summary": summary, "rows": out}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--root", type=Path)
    p.add_argument("--cache", type=Path)
    a = p.parse_args()
    result = {"development_pitch_sets": pitch_sets(a.base)}
    if a.root:
        result["continuous"] = evaluate(a.root, a.cache or a.root)
    print(json.dumps(result, indent=2))
