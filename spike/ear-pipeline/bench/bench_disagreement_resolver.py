"""Test two-model candidate disagreement resolution on a new CC0 electric guitar.
Train and tune only on previously observed fixtures. No target pitches in inference.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_blind_chords import PITCHES, SR, metric
from bench_external_poly_detector import infer
from bench_real_sample_chords import TUNING, clip
from bench_recorded_sample_separation import real_dictionary
from bench_temporal_joint import feat
from scipy.optimize import minimize
from scipy.special import expit

from earpipe.contracts import PitchEvent, QuantizedNote
from earpipe.services.ear.poly import detect_events_poly
from earpipe.services.notate.tab_playability import UnplayableTabError, solve_playable


def fixtures(root, out):
    cache = root / "fsbs-audit"
    sfz = next((cache / "isolated").rglob("*.sfz"))
    assert (
        "CC0 1.0 Universal"
        in next((cache / "isolated").rglob("LICENSE.txt")).read_text()
    )
    entries = {}
    for region in sfz.read_text().split("<region>"):
        m = re.search(r"pitch_keycenter=(\d+)", region)
        n = re.search(r"sample=([^\r\n]+\.flac)", region)
        if m and n and int(m[1]) in PITCHES:
            p = int(m[1])
            f = sfz.parent / n[1]
            s = int(re.search(r"_s(\d+)_", f.name)[1]) - 1
            entries.setdefault(s, []).append((p, f))
    rng = np.random.default_rng(562789)
    seen = set()
    rows = []
    hashes = {}
    for _ in range(4000):
        strings = sorted(
            rng.choice(sorted(entries), int(rng.integers(2, 7)), replace=False)
        )
        notes = [
            (int(s), entries[s][int(rng.integers(len(entries[s])))]) for s in strings
        ]
        ps = tuple(sorted(p for _, (p, _) in notes))
        if ps in seen:
            continue
        try:
            solve_playable([QuantizedNote(0, 2, p, 1) for p in ps])
        except UnplayableTabError:
            continue
        seen.add(ps)
        i = len(rows)
        stems = {}
        for j, (s, (p, f)) in enumerate(notes):
            hashes[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
            stems[p] = clip(
                f,
                0.2 + (j * 0.045 if i % 3 == 0 else 0),
                float(rng.uniform(0.65, 1.15))
                * (0.18 if i % 4 == 0 and j == len(notes) - 1 else 1),
            )
        y = sum(stems.values())
        scale = 0.86 / max(abs(y))
        sf.write(out / f"{i}.wav", y * scale, SR, subtype="FLOAT")
        for p, v in stems.items():
            sf.write(out / f"{i}_truth_{p}.wav", v * scale, SR, subtype="FLOAT")
        rows.append(
            {
                "id": str(i),
                "truth": list(ps),
                "sources": [
                    {"pitch": p, "string": s, "fret": p - TUNING[s], "file": f.name}
                    for s, (p, f) in notes
                ],
            }
        )
        if len(rows) == 24:
            break
    assert len(rows) == 24
    (out / "manifest.json").write_text(
        json.dumps(
            {
                "rows": rows,
                "sha256": hashes,
                "archive_sha256": hashlib.sha256(
                    (cache / "pack.7z").read_bytes()
                ).hexdigest(),
                "license": "CC0-1.0",
                "source": "https://freepats.zenvoid.org/ElectricGuitar/clean-electric-guitar.html",
            },
            indent=2,
        )
    )
    return rows


def design(y, b, s, D, labels):
    x, _state = feat(y, [PitchEvent(0, 1, int(p), 1.0) for p in b], D, labels)
    bu = np.isin(PITCHES, b)
    su = np.isin(PITCHES, s)
    strong = bu & su
    # Candidate support below pitch; shared-note vs contested lower harmonics.
    low = []
    for p in PITCHES:
        a = [
            i
            for i, l in enumerate(PITCHES)
            if l < p and abs(2 ** ((p - l) / 12) - round(2 ** ((p - l) / 12))) < 0.025
        ]
        low.append([sum(strong[i] for i in a), sum((bu | su)[i] for i in a)])
    # Remove duplicate substitute BP confidence, use temporal NNLS + marginal residual and candidate agreements.
    return np.column_stack([x[:, 2:], bu, su, np.array(low)]), bu, su


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--exe", required=True, type=Path)
    a = p.parse_args()
    r = a.root
    out = r / "resolver-new"
    out.mkdir(exist_ok=True)
    refs = (
        fixtures(r, out)
        if not (out / "manifest.json").exists()
        else json.loads((out / "manifest.json").read_text())["rows"]
    )
    D, labels, _ = real_dictionary(r / "real-note-audit")
    old = json.loads((r / "soundshed-audit/ensemble-results.json").read_text())
    groups = {}
    for ds in ["real-sample-chords", "temporal-new", "freepats-chords", "direct-new"]:
        groups[ds] = []
        for v in old[ds]["rows"]:
            y, _ = sf.read(r / ds / f"{v['id']}.wav")
            x, b, s = design(y, v["bp"], v["sound"], D, labels)
            groups[ds].append((v, x, b, s))
        print("prepared", ds, len(groups[ds]), flush=True)
    train = groups["real-sample-chords"] + groups["temporal-new"]
    val = groups["freepats-chords"] + groups["direct-new"]
    X = np.concatenate([x[(b ^ s)] for v, x, b, s in train])
    Y = np.concatenate(
        [np.isin(PITCHES, v["truth"])[b ^ s] for v, x, b, s in train]
    ).astype(float)
    mean = X.mean(0)
    std = X.std(0) + 1e-6

    def norm(x):
        return np.column_stack([np.ones(len(x)), (x - mean) / std])

    X = norm(X)
    weight = np.where(Y == 1, 5.0, 1.0)

    def obj(w):
        z = X @ w
        g = X.T @ (weight * (expit(z) - Y)) / len(Y)
        g[1:] += 0.08 * w[1:]
        return np.mean(weight * (np.logaddexp(0, z) - Y * z)) + 0.04 * np.dot(
            w[1:], w[1:]
        ), g

    w = minimize(obj, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B").x

    def predict(x, b, s, t):
        prob = expit(norm(x) @ w)
        return PITCHES[(b & s) | ((b ^ s) & (prob >= t))].tolist()

    opts = []
    for t in np.arange(0.05, 0.96, 0.05):
        m = metric(
            [{"truth": v["truth"], "pred": predict(x, b, s, t)} for v, x, b, s in val]
        )
        opts.append((m, float(t)))
    # exact target and recall-constrained target frozen before new recording tests.
    best = max(opts, key=lambda v: (v[0]["exact"], v[0]["all_notes"], v[0]["f1"]))
    rbest = max(
        (
            v
            for v in opts
            if v[0]["fn"]
            <= sum(len(set(vv["truth"]) - set(vv["bp"])) for vv, _, _, _ in val)
        ),
        key=lambda v: (v[0]["exact"], v[0]["f1"]),
        default=min(opts, key=lambda v: v[0]["fn"]),
    )
    print("validation", best, rbest, "disagreement training", len(Y), flush=True)
    results = []
    for v in refs:
        wav = out / f"{v['id']}.wav"
        y, sr = sf.read(wav)
        raw = detect_events_poly(wav)
        bp = sorted({int(e.midi) for e in raw if e.midi in PITCHES})
        ev = infer(a.exe, y, sr, [])
        sound = sorted({p for typ, p, t in ev if typ == 0 and p in PITCHES})
        x, b, s = design(y, bp, sound, D, labels)
        exact = predict(x, b, s, best[1])
        recall = predict(x, b, s, rbest[1])
        u = set(bp) | set(sound)
        inter = set(bp) & set(sound)
        truth = set(v["truth"])
        results.append(
            dict(
                **v,
                bp=bp,
                sound=sound,
                union=sorted(u),
                intersection=sorted(inter),
                resolver_exact=exact,
                resolver_recall=recall,
                candidate_missing=sorted(truth - u),
                fusion_missing=sorted((truth & u) - set(recall)),
                rejected_false=sorted((u - truth) - set(recall)),
            )
        )
        keys = [
            "bp",
            "sound",
            "union",
            "intersection",
            "resolver_exact",
            "resolver_recall",
        ]
        report = {
            "train_cases": len(train),
            "validation_cases": len(val),
            "train_disagreements": len(Y),
            "validation_exact": best,
            "validation_recall": rbest,
            "metrics": {
                k: metric([{"truth": r["truth"], "pred": r[k]} for r in results])
                for k in keys
            },
            "rows": results,
        }
        (out / "results.json").write_text(json.dumps(report, indent=2))
        print(v["id"], v["truth"], bp, sound, exact, recall, flush=True)
    print("TEST", report["metrics"], flush=True)


if __name__ == "__main__":
    main()
