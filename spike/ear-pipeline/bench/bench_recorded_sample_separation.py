"""Blind calibrated spectral demixing from independent CC0 single-note takes."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_blind_chords import PITCHES, SR, fit, mask_stems, metric, sisdr, spec
from bench_real_sample_chords import clip


def real_dictionary(cache):
    assets = json.loads((cache / "calibration-request.json").read_text())
    cols = []
    labels = []
    hashes = {}
    for v in assets:
        f = cache / v["instrument"] / v["file"]
        hashes[v["instrument"] + "/" + v["file"]] = hashlib.sha256(
            f.read_bytes()
        ).hexdigest()
        y = clip(f, 0, 1)
        m = abs(spec(y))
        for a, b in [(2, 15), (15, 55)]:
            cols.append(m[:, a:b].mean(axis=1))
            labels.append(v["pitch"])
    return np.stack(cols, axis=1), np.array(labels), hashes


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True, type=Path)
    p.add_argument("--case-dir", required=True, type=Path)
    a = p.parse_args()
    cache = a.cache
    d = a.case_dir
    D, labels, hashes = real_dictionary(cache)
    ref = json.loads((d / "manifest.json").read_text())
    assert not set(hashes) & set(ref["sha256"]), "calibration must not reuse test takes"
    rows = []
    for r in ref["rows"]:
        i = r["id"]
        y, _ = sf.read(d / f"{i}.wav")
        Z, M, A, scale, strength, _ = fit(y, D, labels)
        pred = PITCHES[strength >= max(strength) * 0.25].tolist()
        # No reference pitch selection or ground-truth amplitude in separation.
        waves = mask_stems(Z, M, A, scale, D, labels, pred)
        si = {}
        for pitch, s in waves.items():
            sf.write(d / f"{i}_calibrated_{pitch}.wav", s, SR, subtype="FLOAT")
            if pitch in r["truth"]:
                true, _ = sf.read(d / f"{i}_truth_{pitch}.wav")
                si[str(pitch)] = sisdr(s, true) - sisdr(y, true)
        rows.append(
            {
                "id": i,
                "name": r["name"],
                "truth": r["truth"],
                "pred": pred,
                "si_sdr_improvement_db": si,
            }
        )
        print(i, r["name"], r["truth"], pred, flush=True)
    vals = np.array([x for r in rows for x in r["si_sdr_improvement_db"].values()])
    report = {
        "metrics": metric(rows),
        "conditional_si_sdr_improvement_db": {
            "n": len(vals),
            "median": float(np.median(vals)),
            "minimum": float(vals.min()),
            "improved": int((vals > 0).sum()),
        },
        "calibration_hashes": hashes,
        "rows": rows,
    }
    (d / "calibrated-separation-results.json").write_text(json.dumps(report, indent=2))
    print(
        "CALIBRATED",
        report["metrics"],
        report["conditional_si_sdr_improvement_db"],
        flush=True,
    )


if __name__ == "__main__":
    main()
