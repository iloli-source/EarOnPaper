"""Blind temporal demixing on new velocity takes; old sets train/validation only."""

import argparse
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_blind_chords import PITCHES, SR, fit, mask_stems, metric, sisdr
from bench_real_sample_chords import NAMES, TUNING, clip
from bench_recorded_sample_separation import real_dictionary
from bench_waveform_to_playable_tab import bounds
from fetch_cc0_diagnostic_samples import BASE, fetch
from scipy.optimize import minimize
from scipy.special import expit

from earpipe.contracts import QuantizedNote
from earpipe.services.ear.poly import detect_events_poly
from earpipe.services.notate.tab_playability import UnplayableTabError, solve_playable


def fixtures(cache, out):
    catalog = json.loads((cache / "catalog.json").read_text())
    for ins in ("steel", "nylon"):
        entry = next(
            x for x in catalog["collections"] if x["id"] == f"meta-{ins}-guitar"
        )
        if entry["license"] != "CC0-1.0":
            raise RuntimeError("unexpected non-CC0 sample license")
    rng = np.random.default_rng(728002)
    old = set(
        json.loads((cache.parent / "real-sample-chords/manifest.json").read_text())[
            "sha256"
        ]
    )
    old |= {
        r["instrument"] + "/" + r["file"]
        for r in json.loads((cache / "calibration-request.json").read_text())
    }
    selected = []
    for ins, vel in [("steel", "Vel03"), ("nylon", "Vel03Pick")]:
        assets = {}
        for m in re.finditer(
            r"key=(\d+)\s+sample=(\S+)", (cache / f"{ins}.sfz").read_text()
        ):
            p, name = int(m[1]), m[2]
            for j, s in enumerate(NAMES):
                if f"_String{s}_{vel}_" in name and p in PITCHES:
                    assets[j, p] = name
        known = set()
        for i in range(1000):
            base = int(rng.integers(0, 8))
            strings = sorted(rng.choice(6, int(rng.integers(2, 7)), replace=False))
            frets = rng.integers(base, base + 4, size=len(strings))
            frets[rng.random(len(strings)) < 0.22] = 0
            notes = [(int(s), TUNING[s] + int(f)) for s, f in zip(strings, frets)]
            pitches = tuple(sorted({p for _, p in notes}))
            if (
                len(pitches) != len(notes)
                or len(pitches) < 2
                or pitches in known
                or not all(n in assets for n in notes)
            ):
                continue
            if any(ins + "/" + assets[n] in old for n in notes):
                continue
            try:
                solve_playable([QuantizedNote(0.0, 2.0, p, 1.0) for p in pitches])
            except UnplayableTabError:
                continue
            known.add(pitches)
            selected.append((ins, [(s, p, assets[s, p]) for s, p in notes]))
            if len(known) == 12:
                break
        assert len(known) == 12
    files = {(ins, name) for ins, notes in selected for _, _, name in notes}

    def download(x):
        ins, name = x
        assert re.fullmatch(
            r"INSGuitar(?:Steel|Nylon)_String[A-Za-z0-9]+_Vel03(?:Pick)?_[A-G]s?\d_01\.ogg",
            name,
        )
        f = out / "takes" / ins / name
        fetch(f"{BASE}/systems/instruments/meta-{ins}-guitar/ogg/{name}", f)
        return (ins + "/" + name, hashlib.sha256(f.read_bytes()).hexdigest())

    with ThreadPoolExecutor(max_workers=6) as ex:
        hashes = dict(ex.map(download, sorted(files)))
    rows = []
    for i, (ins, notes) in enumerate(selected):
        stems = {}
        for j, (s, p, name) in enumerate(notes):
            on = 0.2 + (j * 0.045 if i % 3 == 0 else 0)
            amp = float(rng.uniform(0.65, 1.15)) * (
                0.22 if i % 4 == 0 and j == len(notes) - 1 else 1
            )
            stems[p] = clip(out / "takes" / ins / name, on, amp)
        y = sum(stems.values())
        scale = 0.86 / max(abs(y))
        sf.write(out / f"{i}.wav", y * scale, SR, subtype="FLOAT")
        for p, s in stems.items():
            sf.write(out / f"{i}_truth_{p}.wav", s * scale, SR, subtype="FLOAT")
        rows.append(
            {"id": str(i), "name": ins, "truth": sorted(stems), "sources": notes}
        )
    data = {"source": BASE, "license": "CC0-1.0", "sha256": hashes, "rows": rows}
    (out / "manifest.json").write_text(json.dumps(data, indent=2))
    return rows


def feat(y, raw, D, labels):
    Z, M, A, scale, strength, _ = fit(y, D, labels)
    base = D / scale[None, :]
    w = np.divide(
        A[:, 0], base[:, 0], out=np.zeros(A.shape[0]), where=base[:, 0] > 1e-15
    )
    B = M * w[:, None]
    # fit all pitches simultaneously in every frame; no supplied target list.
    H = np.maximum(A.T @ B, 1e-9)
    G = A.T @ A
    V = A.T @ B
    for _ in range(65):
        H *= V / (G @ H + 1e-8)
    E = np.stack([H[labels == p].sum(axis=0) for p in PITCHES])
    E /= max(E.max(), 1e-12)
    R = B - A @ H
    f = []
    for j, p in enumerate(PITCHES):
        h = E[j]
        ev = [e for e in raw if e.midi == p]
        low = [
            k
            for k, l in enumerate(PITCHES)
            if l < p and abs(2 ** ((p - l) / 12) - round(2 ** ((p - l) / 12))) < 0.025
        ]
        others = E[low].max(axis=0) if low else np.zeros_like(h)
        pp = A[:, labels == p] @ H[labels == p]
        # Marginal cost if this pitch is removed without refit; conservative proxy.
        drop = (np.sum((R + pp) ** 2) - np.sum(R**2)) / (np.sum(B**2) + 1e-12)
        hdiff = np.maximum(np.diff(h), 0)
        unique = np.maximum(h - others * 0.5, 0)
        f.append(
            [
                max((e.confidence for e in ev), default=0),
                len(ev) > 0,
                strength[j] / max(max(strength), 1e-12),
                max(h),
                h.mean(),
                np.quantile(h, 0.9),
                max(hdiff),
                unique.mean(),
                max(others),
                np.corrcoef(h, others)[0, 1]
                if np.std(h) * np.std(others) > 1e-12
                else 0,
                drop,
            ]
        )
    return np.nan_to_num(np.asarray(f)), (Z, M, A, scale, E)


def playable(pred, waves):
    notes = []
    for p in pred:
        t = bounds(waves[p], SR)
        if t is None:
            return False
        on, off = t
        start = round(on * 16) / 8
        end = max(start + 0.125, round(off * 16) / 8)
        notes.append(QuantizedNote(start, end - start, int(p), 1.0, on, off))
    try:
        solve_playable(notes)
    except UnplayableTabError:
        return False
    return bool(notes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, required=True)
    a = ap.parse_args()
    r = a.root
    out = r / "temporal-new"
    out.mkdir(exist_ok=True)
    cache = r / "real-note-audit"
    refs = (
        fixtures(cache, out)
        if not (out / "manifest.json").exists()
        else json.loads((out / "manifest.json").read_text())["rows"]
    )
    D, labels, _ = real_dictionary(cache)

    def readset(d, manifest):
        rows = []
        for item in manifest:
            id = item["id"]
            wav = d / f"{id}.wav"
            y, _ = sf.read(wav)
            raw = detect_events_poly(wav)
            x, _state = feat(y, raw, D, labels)
            rows.append((item, x, raw))
            print("features", d.name, id, flush=True)
        return rows

    train = readset(
        r / "real-sample-chords",
        json.loads((r / "real-sample-chords/manifest.json").read_text())["rows"],
    )
    val = readset(
        r / "freepats-chords",
        json.loads((r / "freepats-chords/manifest.json").read_text())["rows"],
    )
    X = np.concatenate([x for _, x, _ in train])
    Y = np.concatenate([np.isin(PITCHES, v["truth"]) for v, _, _ in train]).astype(
        float
    )
    mean = X.mean(0)
    std = X.std(0) + 1e-6

    def norm(x):
        return np.column_stack([np.ones(len(x)), (x - mean) / std])

    X = norm(X)
    weight = np.where(Y == 1, 4.0, 1.0)

    def obj(w):
        z = X @ w
        grad = X.T @ (weight * (expit(z) - Y)) / len(Y)
        grad[1:] += 0.04 * w[1:]
        return np.mean(weight * (np.logaddexp(0, z) - Y * z)) + 0.02 * np.dot(
            w[1:], w[1:]
        ), grad

    model = minimize(obj, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B").x

    def prob(x):
        return expit(norm(x) @ model)

    options = []
    for t in np.arange(0.20, 0.81, 0.05):
        rows = [
            {"truth": v["truth"], "pred": PITCHES[prob(x) >= t].tolist()}
            for v, x, _ in val
        ]
        m = metric(rows)
        options.append((m, float(t)))
    # Prefer exact with all-note recovery tie break; no test labels involved.
    m, t = max(options, key=lambda o: (o[0]["exact"], o[0]["all_notes"], o[0]["f1"]))
    print("validation", m, t, flush=True)
    results = []
    for item in refs:
        wav = out / f"{item['id']}.wav"
        y, _ = sf.read(wav)
        raw = detect_events_poly(wav)
        x, state = feat(y, raw, D, labels)
        pr = prob(x)
        pred = PITCHES[pr >= t].tolist()
        Z, M, A, scale, _E = state
        waves = mask_stems(Z, M, A, scale, D, labels, pred)
        si = {}
        timed = {}
        fp_harm = 0
        for p in pred:
            b = bounds(waves[p], SR)
            if p in item["truth"]:
                actual, _ = sf.read(out / f"{item['id']}_truth_{p}.wav")
                a = bounds(actual, SR)
                si[str(p)] = sisdr(waves[p], actual) - sisdr(y, actual)
                if a and b:
                    timed[str(p)] = abs(a[0] - b[0])
            elif any(
                l < p and abs(2 ** ((p - l) / 12) - round(2 ** ((p - l) / 12))) < 0.025
                for l in item["truth"]
            ):
                fp_harm += 1
        bp = sorted({int(e.midi) for e in raw if e.midi in PITCHES})
        # Flag borderline alternatives without adding/deleting notes or claiming correct recognition.
        uncertain = PITCHES[(pr >= max(0.01, t - 0.15)) & (pr < t + 0.15)].tolist()
        results.append(
            dict(
                **item,
                pred=pred,
                bp=bp,
                uncertain=uncertain,
                playable=playable(pred, waves),
                si_sdr_gain=si,
                onset_abs_error=timed,
                harmonic_fp=fp_harm,
                raw_duplicate_events=sum(
                    1
                    for p in bp
                    for _ in range(max(0, sum(e.midi == p for e in raw) - 1))
                ),
            )
        )
        report = {
            "validation": m,
            "threshold": t,
            "train_n": len(train),
            "validation_n": len(val),
            "metrics": {
                k: metric([{"truth": v["truth"], "pred": v[k]} for v in results])
                for k in ["pred", "bp"]
            },
            "rows": results,
        }
        (out / "results.json").write_text(json.dumps(report, indent=2))
        print(item["id"], item["truth"], pred, bp, flush=True)
    print("TEST", report["metrics"], flush=True)


if __name__ == "__main__":
    main()
