"""Post-hoc annotation comparison. Never feeds references to inference."""

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pretty_midi

parser = argparse.ArgumentParser()
parser.add_argument(
    "--base",
    type=Path,
    required=True,
    help="Benchmark subset directory containing refs/JAMS",
)
parser.add_argument("--capture-dir", type=Path, required=True)
parser.add_argument("--frozen-dir", type=Path, required=True)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
base = args.base
root = args.capture_dir
refs = json.loads((base / "refs.json").read_text())
result = []


def optimal_paths(s, f):
    # Viterbi model skip is zero; positive singleton added at each visited node
    t = len(s)
    f = int(f)
    diag = np.maximum(s.diagonal(), 0).astype(np.float64)
    q = np.zeros(t)
    q[-1] = diag[-1]
    for b in range(t - 2, -1, -1):
        q[b] = diag[b] + max(q[b + 1], float(np.max(q[b + 1 :] + s[b + 1 :, b])))
    fw = np.full(t, -np.inf)
    fw[f] = 0
    for b in range(f, t - 1):
        u = fw[b] + diag[b]
        fw[b + 1] = max(fw[b + 1], u)
        fw[b + 1 :] = np.maximum(fw[b + 1 :], u + s[b + 1 :, b])
    return q, fw, diag


def midi(path):
    m = pretty_midi.PrettyMIDI(str(path))
    return sorted(
        (n.pitch, n.start, n.end)
        for x in m.instruments
        if not x.is_drum
        for n in x.notes
    )


for k in ("001", "002"):
    d = root / k
    rows = json.loads((d / "windows.json").read_text())
    notes = json.loads((d / "notes.json").read_text())
    m = midi(d / "output.mid")
    orig = midi(args.frozen_dir / f"{k}.mid")
    assert m == orig, f"frozen MIDI differs {k}"
    assert (
        hashlib.sha256((d / "output.mid").read_bytes()).digest()
        == hashlib.sha256((args.frozen_dir / f"{k}.mid").read_bytes()).digest()
    ), f"frozen MIDI bytes differ {k}"
    ref = next(r for r in refs if r["key"] == k)
    shorts = []
    for a in json.loads((base / (ref["source"] + ".jams")).read_text())["annotations"]:
        for n in a["data"]:
            st = float(n["time"])
            en = st + float(n["duration"])
            p = int(n["value"])
            if 0 <= st < 40 and 0.05 <= en - st < 0.20 and 40 <= p <= 88:
                shorts.append((p, st, en, int(a["annotation_metadata"]["data_source"])))
    for p, st, en, string in shorts:
        rec = {
            "clip": k,
            "pitch": p,
            "start": st,
            "end": en,
            "duration": en - st,
            "string": string,
            "windows": [],
            "final_local": [
                (a, b, c)
                for a, b, c in m
                if a == p and (abs(b - st) < 0.3 or b <= st <= c)
            ],
        }
        for row in rows:
            sr = row["sr"]
            hop = row["hop"]
            wst = row["window_start_sample"] / sr
            h = hop / sr
            length = row["valid_lengths"][0]
            if not (wst <= st and en <= wst + length * h):
                continue
            assert row["tracks"] == 88 and len(row["chunks"]) == 1, row["chunks"]
            track = p - 21
            sc = np.load(d / row["chunks"][0]["file"], mmap_mode="r")[:, :, track]
            f = row["force"][0][track]
            f = max(0, min(f, length - 1))
            q, fw, diag = optimal_paths(sc, f)
            decoded = row["decoded"][track]
            # Verify exact chosen objective by path simulation incl. singleton
            total = sum(float(sc[b, a]) for a, b in decoded)
            assert abs(total - q[f]) <= 0.005 * max(1, abs(q[f])), (
                k,
                row["index"],
                p,
                total,
                q[f],
                decoded,
            )
            rb = math.floor((st - wst) / h)
            re = math.floor((en - wst) / h)
            cand = []
            for a in range(max(0, rb - 1), min(length, rb + 2)):
                for b in range(max(a, re - 1), min(length, re + 2)):
                    raw = float(sc[b, a])
                    if a < f:
                        regret = None
                    elif a == b:
                        # singleton is included if strictly positive on an optimal visit
                        regret = float(q[f] - (fw[a] + q[a] + min(raw, 0)))
                    else:
                        regret = float(q[f] - (fw[a] + diag[a] + raw + q[b]))
                    cand.append(
                        {
                            "a": a,
                            "b": b,
                            "score": raw,
                            "regret": regret,
                            "chosen": [a, b] in decoded,
                        }
                    )
            exact = next((c for c in cand if c["a"] == rb and c["b"] == re), None)
            elig = [
                c
                for c in cand
                if c["regret"] is not None and math.isfinite(c["regret"])
            ]
            best = min(elig, key=lambda c: c["regret"]) if elig else None
            rawbest = max(cand, key=lambda c: c["score"]) if cand else None
            tr = [
                n
                for n in notes
                if n["raw"]["window_start_frame"] == row["window_start_sample"]
                and n["note"] is not None
                and n["note"]["pitch"] == p
            ]
            near = []
            for n in tr:
                a = n["note"]["start_sample"] / sr
                b = n["note"]["end_sample"] / sr
                if abs(a - st) < 0.3 or a <= st <= b or abs(b - en) < 0.3:
                    near.append(
                        {
                            "start": a,
                            "end": b,
                            "onset": n["note"]["has_onset"],
                            "offset": n["note"]["has_offset"],
                            "raw_begin": n["raw"]["begin_frame"],
                            "raw_end": n["raw"]["end_frame"],
                            "raw_score": float(
                                sc[n["raw"]["end_frame"], n["raw"]["begin_frame"]]
                            ),
                        }
                    )
            # Additional broad box: any frame-cell with some fractional offset consistent
            # with existing ±100ms onset and ±50ms offset evaluator.
            broad = []
            ons = range(
                max(0, math.floor((st - 0.1 - wst) / h)),
                min(length, math.floor((st + 0.1 - wst) / h) + 1),
            )
            offs = range(
                max(0, math.floor((en - 0.05 - wst) / h)),
                min(length, math.floor((en + 0.05 - wst) / h) + 1),
            )
            for aa in ons:
                for bb in offs:
                    if bb < aa:
                        continue
                    rr = float(sc[bb, aa])
                    rg = (
                        None
                        if aa < f
                        else float(q[f] - (fw[aa] + q[aa] + min(rr, 0)))
                        if aa == bb
                        else float(q[f] - (fw[aa] + diag[aa] + rr + q[bb]))
                    )
                    broad.append(
                        {
                            "a": aa,
                            "b": bb,
                            "score": rr,
                            "regret": rg,
                            "chosen": [aa, bb] in decoded,
                        }
                    )
            broad_eligible = [
                c
                for c in broad
                if c["regret"] is not None and math.isfinite(c["regret"])
            ]
            rec["windows"].append(
                {
                    "broad_raw_best": max(broad, key=lambda c: c["score"])
                    if broad
                    else None,
                    "broad_path_best": min(broad_eligible, key=lambda c: c["regret"])
                    if broad_eligible
                    else None,
                    "index": row["index"],
                    "window_start": wst,
                    "hop_s": h,
                    "force": f,
                    "ref_quantized": [rb, re],
                    "scaling": row["chunks"][0]["scaling"],
                    "raw_exact": exact,
                    "raw_best": rawbest,
                    "best_path_candidate": best,
                    "local_selected": near,
                    "global_optimum": float(q[f]),
                    "chosen_objective": total,
                }
            )
        result.append(rec)
args.output.write_text(json.dumps(result, indent=2))
for r in result:
    print(
        r["clip"],
        r["pitch"],
        round(r["start"], 4),
        round(r["duration"] * 1000, 2),
        "ms",
        "final",
        r["final_local"],
    )
    for w in r["windows"]:
        print(
            "  window",
            w["index"],
            "force",
            w["force"],
            "truth frames",
            w["ref_quantized"],
            "exact",
            w["raw_exact"],
            "best",
            w["best_path_candidate"],
            "rawbest",
            w["raw_best"],
            "decoded",
            w["local_selected"],
        )
