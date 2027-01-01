"""Independent Harmonica reproduction: compare diagnostic audio only.

External package, weights and audio are not bundled. Unseen-to-this-test does
not imply unseen-to-training. Fixed model defaults and duration filters.
Agreement variants are exploratory; validation on another performer required.
"""

import argparse
import hashlib
import json
import time
from pathlib import Path

from bench_blind_chords import metric
from bench_physical_veto import harmonic_parent
from bench_techs_holdout_events import matches, playable

DURATION = 40.0


def infer(model_name, root, out, continuous):
    # Set TORCH_FORCE_WEIGHTS_ONLY_LOAD=1 in environment before invoking.
    from harmonica import Harmonica

    model = Harmonica(model_name, device="cpu", batch_size=2)
    if continuous:
        files = [(p.stem, p) for p in sorted((root / "blind").glob("*.wav"))]
    else:
        files = [
            (str(r["id"]), root / f"{r['id']}.wav")
            for r in json.loads((root / "manifest.json").read_text())["rows"]
        ]
    result = {}
    for key, path in files:
        start = time.monotonic()
        notes = model.transcribe(path)
        result[key] = [
            [int(p), float(t), min(DURATION, float(u)) if continuous else float(u)]
            for p, t, u in zip(notes.pitches, notes.onsets, notes.offsets)
            if not continuous or t < DURATION
        ]
        print(model_name, key, len(result[key]), time.monotonic() - start, flush=True)
        out.write_text(json.dumps(result, indent=2))


def cut(events, d=0.05):
    return [e[:3] for e in events if 40 <= e[0] <= 88 and e[2] - e[1] >= d]


def scores(truth0, pred):
    truth = cut(truth0)
    m = matches(truth, pred)
    off = matches(truth, pred, True)
    strings = [e[3] for e in truth0 if 40 <= e[0] <= 88 and e[2] - e[1] >= 0.05]
    overlap = {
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
    short = {i for i, a in enumerate(truth) if a[2] - a[1] < 0.20}
    return {
        "ref": len(truth),
        "pred": len(pred),
        "on": len(m),
        "off": len(off),
        "overlaps": len(overlap),
        "overlap_tp": len(overlap & set(m.values())),
        "short": len(short),
        "short_tp": len(short & set(m.values())),
        "retrigger": sum(
            j not in m
            and any(e[0] == b[0] and b[1] + 0.1 < e[1] < b[2] - 0.1 for b in truth)
            for j, e in enumerate(pred)
        ),
        "physical": int(playable(pred) is not None),
        "exact_on": int(len(m) == len(pred) == len(truth)),
        "exact_off": int(len(off) == len(pred) == len(truth)),
    }


def evaluate(continuous, fsbs, cache):
    refs = json.loads((continuous / "refs.json").read_text())
    fsrefs = json.loads((fsbs / "manifest.json").read_text())["rows"]
    b = json.loads((continuous / "bp-events.json").read_text())
    s = json.loads((continuous / "sound-events.json").read_text())
    modes = {
        "bp": {k: cut(v) for k, v in b.items()},
        "sound": {k: cut(v) for k, v in s.items()},
    }
    for name in ("medium", "x-large"):
        f = cache / f"{name}-events.json"
        if f.exists():
            raw = json.loads(f.read_text())
            if len(raw) != len(refs):
                continue
            h = {k: cut(v) for k, v in raw.items()}
            modes[name] = h
            if name == "medium":
                common_h, common_s, hybrid, rescue = {}, {}, {}, {}
                for key, v in h.items():
                    ss = modes["sound"][key]
                    m = matches(v, ss)
                    common_h[key] = [v[i] for i in sorted(m.values())]
                    common_s[key] = [ss[j] for j in sorted(m)]
                    # Keep H onsets and H unmatched; use S offset only if
                    # agreement, end strictly after H start. No ground truth.
                    hv = [e.copy() for e in v]
                    for j, i in m.items():
                        if ss[j][2] > hv[i][1]:
                            hv[i][2] = ss[j][2]
                    hybrid[key] = hv
                    # H base + unused S events only if not within a held
                    # same-pitch H event (avoid already-known false retriggers).
                    rescue[key] = v + [
                        e
                        for j, e in enumerate(ss)
                        if j not in m
                        and not any(
                            q[0] == e[0] and q[1] - 0.1 <= e[1] <= q[2] + 0.1 for q in v
                        )
                    ]
                modes.update(
                    dev_common_h=common_h,
                    dev_common_s=common_s,
                    dev_h_with_s_offset=hybrid,
                    dev_h_with_s_rescue=rescue,
                )
    report = {"continuous": {}, "fsbs": {}}
    for name, pred in modes.items():
        rows = [
            {"source": r["source"], **scores(r["ref"], pred[r["key"]])} for r in refs
        ]
        columns = [k for k in rows[0] if k != "source"]
        z = {k: sum(r[k] for r in rows) for k in columns}
        z["onset_f1"] = 2 * z["on"] / max(1, z["ref"] + z["pred"])
        z["offset_f1"] = 2 * z["off"] / max(1, z["ref"] + z["pred"])
        report["continuous"][name] = {"metrics": z, "rows": rows}
    for name in ("medium", "x-large"):
        f = cache / f"fsbs-{name}-events.json"
        if f.exists():
            raw = json.loads(f.read_text())
            if len(raw) != len(fsrefs):
                continue
            rows = [
                {
                    "id": r["id"],
                    "truth": r["truth"],
                    "pred": sorted({e[0] for e in cut(raw[str(r["id"])])}),
                }
                for r in fsrefs
            ]
            report["fsbs"][name] = {"metrics": metric(rows), "rows": rows}
    report["weight_sha256"] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (cache / "site/harmonica/weights").glob("*.pt")
    }
    (cache / "comparison.json").write_text(json.dumps(report, indent=2))
    print(
        json.dumps(
            {
                k: {n: v["metrics"] for n, v in a.items()}
                for k, a in report.items()
                if k != "weight_sha256"
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--continuous", type=Path, required=True)
    p.add_argument("--fsbs", type=Path, required=True)
    p.add_argument("--infer", choices=["medium", "x-large"])
    a = p.parse_args()
    if a.infer:
        infer(a.infer, a.continuous, a.cache / f"{a.infer}-events.json", True)
        infer(a.infer, a.fsbs, a.cache / f"fsbs-{a.infer}-events.json", False)
    evaluate(a.continuous, a.fsbs, a.cache)
