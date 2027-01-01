"""Third-guitar transfer test, with Meta observed mixes used only for calibration/train.
FreePats Spanish classical individual notes are CC0. Do not train on FreePats files.
"""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_blind_chords import PITCHES, SR, dictionaries, fit, metric
from bench_blind_fusion import features
from bench_blind_fusion_diverse import append_features
from bench_real_sample_chords import TUNING, VOICINGS, clip
from bench_recorded_sample_eval import predict
from bench_recorded_sample_separation import real_dictionary
from scipy.optimize import minimize
from scipy.special import expit

from earpipe.services.ear.octave_arbiter import (
    arbitrate_octaves,
    complete_fifths,
    complete_missed_strokes,
)
from earpipe.services.ear.poly import detect_events_poly
from earpipe.services.ear.postfilter import apply_postfilter, cleanup_upper_harmonics


def named_pitch(p):
    return ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"][
        p % 12
    ] + str(p // 12 - 1)


def build_fixtures(root, out):
    # No pitch shifting: exact labeled isolated note files only.
    files = {p: root / "samples" / f"{named_pitch(p)}.flac" for p in PITCHES}
    avail = {int(p) for p, f in files.items() if f.exists()}
    rng = np.random.default_rng(618771)
    voicings = []
    for name, v in VOICINGS.items():
        ps = sorted({TUNING[j] + f for j, f in enumerate(v) if f is not None})
        if set(ps) <= avail:
            voicings.append((name, ps))
    known = {tuple(ps) for _, ps in voicings}
    for i in range(80):
        base = int(rng.integers(0, 10))
        s = rng.choice(6, int(rng.integers(2, 7)), replace=False)
        f = rng.integers(base, base + 4, size=len(s))
        f[rng.random(len(s)) < 0.2] = 0
        ps = sorted(set((np.array(TUNING)[s] + f).tolist()))
        if set(ps) <= avail and tuple(ps) not in known:
            voicings.append((f"new-{i}", ps))
            known.add(tuple(ps))
        if len(voicings) >= 24:
            break
    rows = []
    hashes = {}
    for i, (name, ps) in enumerate(voicings):
        stems = {}
        for j, p in enumerate(ps):
            f = files[p]
            hashes[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
            on = 0.2 + j * 0.04 if "strummed" in name or i % 5 == 0 else 0.2
            amp = (
                0.22
                if ("c_g_high" in name or "c_octave_g" in name or i % 7 == 0)
                and j == len(ps) - 1
                else 1.0
            )
            stems[p] = clip(f, on, amp)
        y = sum(stems.values())
        y = y / max(abs(y)) * 0.86
        sf.write(out / f"{i}.wav", y, SR, subtype="FLOAT")
        rows.append({"id": i, "name": name, "truth": ps})
    (out / "manifest.json").write_text(
        json.dumps(
            {
                "source": "https://freepats.zenvoid.org/Guitar/acoustic-guitar.html",
                "license": "CC0",
                "file_sha256": hashes,
                "rows": rows,
            },
            indent=2,
        )
    )
    return rows


def design(y, preds, D, labels):
    _, _, _, _, strength, _ = fit(y, D, labels)
    st = strength / max(strength.max(), 1e-12)
    low = []
    for p in PITCHES:
        idx = [
            j
            for j, l in enumerate(PITCHES)
            if l < p and abs(2 ** ((p - l) / 12) - round(2 ** ((p - l) / 12))) < 0.025
        ]
        low.append(max((st[j] for j in idx), default=0))
    return np.column_stack(
        [*[np.isin(PITCHES, pr).astype(float) for pr in preds], st, low]
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta-case-dir", required=True, type=Path)
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--freepats-dir", required=True, type=Path)
    ap.add_argument("--output-dir", required=True, type=Path)
    ap.add_argument("--original-model", required=True, type=Path)
    ap.add_argument("--diverse-model", required=True, type=Path)
    a = ap.parse_args()
    out = a.output_dir
    out.mkdir(exist_ok=True, parents=True)
    D, lab, _ = real_dictionary(a.cache)
    synth, sl = dictionaries()
    mresults = json.loads((a.meta_case_dir / "recorded-results.json").read_text())
    ms = json.loads(
        (a.meta_case_dir / "calibrated-separation-results.json").read_text()
    )["rows"]
    keys = ["bp_raw", "bp_filtered", "original_fusion", "diverse_fusion"]
    train = []
    validation = []
    for i, r in enumerate(ms):
        y, _ = sf.read(a.meta_case_dir / f"{r['id']}.wav")
        per = [mresults[k]["rows"][i]["pred"] for k in keys] + [r["pred"]]
        x = design(y, per, D, lab)
        target = {"id": r["id"], "truth": r["truth"], "x": x, "bp": per[0]}
        (validation if i % 15 % 3 == 0 else train).append(target)
    X = np.concatenate([v["x"] for v in train])
    Y = np.concatenate([np.isin(PITCHES, v["truth"]) for v in train]).astype(float)
    mean = X.mean(axis=0)
    sd = X.std(axis=0) + 1e-6
    X = np.column_stack([np.ones(len(X)), (X - mean) / sd])
    weight = np.where(Y == 1, 4.0, 1.0)

    def obj(w):
        z = X @ w
        g = X.T @ (weight * (expit(z) - Y)) / len(Y)
        g[1:] += 0.03 * w[1:]
        return np.sum(weight * (np.logaddexp(0, z) - Y * z)) / len(Y) + 0.015 * np.dot(
            w[1:], w[1:]
        ), g

    res = minimize(obj, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B")
    w = res.x

    def pred(x, t):
        x = (x - mean) / sd
        return PITCHES[expit(np.column_stack([np.ones(len(x)), x]) @ w) >= t].tolist()

    vs = []
    for t in np.arange(0.15, 0.86, 0.05):
        rows = [{"truth": r["truth"], "pred": pred(r["x"], t)} for r in validation]
        vs.append((metric(rows), float(t)))
    vs.sort(key=lambda z: (z[0]["exact"], z[0]["f1"]), reverse=True)
    m, t = vs[0]
    print("Meta validation", m, t, flush=True)
    original = json.loads(a.original_model.read_text())
    diverse = json.loads(a.diverse_model.read_text())
    rows = []
    refs = build_fixtures(a.freepats_dir, out)
    for r in refs:
        wav = out / f"{r['id']}.wav"
        y, sr = sf.read(wav, dtype="float32")
        raw = detect_events_poly(wav)
        native = cleanup_upper_harmonics(raw)
        pre = complete_fifths(native, y, sr)
        arb = arbitrate_octaves(pre, y, sr, context_events=list(native))
        post = complete_missed_strokes(arb, y, sr)
        bp = sorted({int(e.midi) for e in raw if e.midi in PITCHES})
        filtered = sorted(
            {int(e.midi) for e in apply_postfilter(post) if e.midi in PITCHES}
        )
        fx = features(y, raw, synth, sl)
        old = predict(fx, original)
        new = predict(append_features(fx, y), diverse)
        _, _, _, _, st, _ = fit(y, D, lab)
        cal = PITCHES[st >= max(st) * 0.25].tolist()
        x = design(y, [bp, filtered, old, new, cal], D, lab)
        pr = pred(x, t)
        rows.append(
            {
                **r,
                "pred": pr,
                "bp_raw": bp,
                "bp_filtered": filtered,
                "original_fusion": old,
                "diverse_fusion": new,
                "calibrated_nnls": cal,
            }
        )
        print(r["id"], r["truth"], pr, bp, flush=True)
        report = {
            "meta_train_n": len(train),
            "meta_validation": m,
            "threshold": t,
            "metrics": {
                k: metric([{"truth": v["truth"], "pred": v[k]} for v in rows])
                for k in (
                    "pred",
                    "bp_raw",
                    "bp_filtered",
                    "original_fusion",
                    "diverse_fusion",
                    "calibrated_nnls",
                )
            },
            "rows": rows,
        }
        (out / "third-results.json").write_text(json.dumps(report, indent=2))
    print("THIRD", report["metrics"], flush=True)


if __name__ == "__main__":
    main()
