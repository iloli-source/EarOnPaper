"""Evaluate frozen models on CC0 recorded-note mixes; no supplied pitch list."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_blind_chords import PITCHES, SR, dictionaries, fit, mask_stems, metric, sisdr
from bench_blind_fusion import features
from bench_blind_fusion_diverse import append_features
from scipy.special import expit

from earpipe.services.ear.octave_arbiter import (
    arbitrate_octaves,
    complete_fifths,
    complete_missed_strokes,
)
from earpipe.services.ear.poly import detect_events_poly
from earpipe.services.ear.postfilter import apply_postfilter, cleanup_upper_harmonics


def predict(x, model):
    x = (x - np.array(model["mean"])) / np.array(model["std"])
    proba = expit(
        np.column_stack([np.ones(len(x)), x]) @ np.array(model["coefficients"])
    )
    return PITCHES[proba >= model["threshold"]].tolist()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case-dir", required=True, type=Path)
    ap.add_argument("--original-model", required=True, type=Path)
    ap.add_argument("--diverse-model", required=True, type=Path)
    args = ap.parse_args()
    d = args.case_dir
    original = json.loads(args.original_model.read_text())
    diverse = json.loads(args.diverse_model.read_text())
    refs = json.loads((d / "manifest.json").read_text())["rows"]
    D, labels = dictionaries()
    results = {
        k: []
        for k in [
            "bp_raw",
            "bp_default",
            "bp_filtered",
            "original_fusion",
            "diverse_fusion",
        ]
    }
    for ref in refs:
        i = ref["id"]
        wav = d / f"{i}.wav"
        y, sr = sf.read(wav, dtype="float32")
        raw = detect_events_poly(wav)
        native = cleanup_upper_harmonics(raw)
        pre = complete_fifths(native, y, sr)
        arb = arbitrate_octaves(pre, y, sr, context_events=list(native))
        post = complete_missed_strokes(arb, y, sr)
        x = features(y, raw, D, labels)
        po = predict(x, original)
        pd = predict(append_features(x, y), diverse)
        for k, events in zip(list(results)[:3], [raw, post, apply_postfilter(post)]):
            results[k].append(
                {
                    "id": i,
                    "name": ref["name"],
                    "truth": ref["truth"],
                    "pred": sorted({int(e.midi) for e in events if e.midi in PITCHES}),
                }
            )
        for k, pred in [("original_fusion", po), ("diverse_fusion", pd)]:
            results[k].append(
                {"id": i, "name": ref["name"], "truth": ref["truth"], "pred": pred}
            )
        # Waveform estimates from predicted pitches only; evaluate against truth stems afterward.
        Z, M, A, scale, _, _ = fit(y, D, labels)
        waves = mask_stems(Z, M, A, scale, D, labels, pd)
        improvements = {}
        for p, s in waves.items():
            sf.write(d / f"{i}_estimated_{p}.wav", s, SR, subtype="FLOAT")
            if p in ref["truth"]:
                actual, _ = sf.read(d / f"{i}_truth_{p}.wav", dtype="float64")
                improvements[str(p)] = sisdr(s, actual) - sisdr(y, actual)
        results["diverse_fusion"][-1]["si_sdr_improvement_db"] = improvements
        print(
            i,
            ref["name"],
            ref["truth"],
            {k: v[-1]["pred"] for k, v in results.items()},
            flush=True,
        )
        report = {k: {"metrics": metric(v), "rows": v} for k, v in results.items()}
        (d / "recorded-results.json").write_text(json.dumps(report, indent=2))
    print("RECORDED", {k: v["metrics"] for k, v in report.items()}, flush=True)


if __name__ == "__main__":
    main()
