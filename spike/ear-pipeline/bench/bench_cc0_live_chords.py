"""Real simultaneously played isolated CC0 chord previews; inferred voicing refs.
Official public preview audio only. No account-gated download, no songs.
"""

import argparse
import json
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from bench_blind_chords import PITCHES, SR, dictionaries, fit, metric
from bench_blind_fusion import features
from bench_blind_fusion_diverse import append_features
from bench_recorded_sample_eval import predict
from bench_recorded_sample_separation import real_dictionary
from scipy.ndimage import uniform_filter1d

from earpipe.services.ear.octave_arbiter import (
    arbitrate_octaves,
    complete_fifths,
    complete_missed_strokes,
)
from earpipe.services.ear.poly import detect_events_poly
from earpipe.services.ear.postfilter import apply_postfilter, cleanup_upper_harmonics


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--source-dir", required=True, type=Path)
    p.add_argument("--output-dir", required=True, type=Path)
    p.add_argument("--calibration-cache", required=True, type=Path)
    p.add_argument("--original-model", required=True, type=Path)
    p.add_argument("--diverse-model", required=True, type=Path)
    a = p.parse_args()
    d = a.output_dir
    d.mkdir(exist_ok=True, parents=True)
    refs = json.loads((a.source_dir / "manifest.json").read_text())
    orig = json.loads(a.original_model.read_text())
    diverse = json.loads(a.diverse_model.read_text())
    D, lab = dictionaries()
    R, rl, _ = real_dictionary(a.calibration_cache)
    rows = []
    for r in refs:
        i = r["id"]
        y, _ = librosa.load(a.source_dir / f"{i}.mp3", sr=SR, mono=True)
        # First obvious attack, selected without pitch information, 2.0 s clip
        env = np.sqrt(
            np.maximum(uniform_filter1d(y.astype(float) ** 2, size=int(SR * 0.012)), 0)
        )
        hit = np.flatnonzero(env > max(env) * 0.12)
        start = max(0, int(hit[0]) - int(0.05 * SR))
        y = y[start : start + SR * 2]
        y = y / max(abs(y)) * 0.86
        wav = d / f"{i}.wav"
        sf.write(wav, y, SR, subtype="FLOAT")
        raw = detect_events_poly(wav)
        base = cleanup_upper_harmonics(raw)
        pre = complete_fifths(base, y, SR)
        arb = arbitrate_octaves(pre, y, SR, context_events=list(base))
        post = complete_missed_strokes(arb, y, SR)
        rawp = sorted({int(e.midi) for e in raw if e.midi in PITCHES})
        filt = sorted(
            {int(e.midi) for e in apply_postfilter(post) if e.midi in PITCHES}
        )
        x = features(y, raw, D, lab)
        po = predict(x, orig)
        pd = predict(append_features(x, y), diverse)
        _, _, _, _, st, _ = fit(y, R, rl)
        cal = PITCHES[st >= max(st) * 0.25].tolist()
        row = {
            **r,
            "start_sec": start / SR,
            "bp_raw": rawp,
            "bp_filtered": filt,
            "original_fusion": po,
            "diverse_fusion": pd,
            "calibrated_nnls": cal,
        }
        rows.append(row)
        print(i, r["truth"], rawp, filt, po, pd, cal, flush=True)
        report = {
            "all": {
                k: metric([{"truth": v["truth"], "pred": v[k]} for v in rows])
                for k in (
                    "bp_raw",
                    "bp_filtered",
                    "original_fusion",
                    "diverse_fusion",
                    "calibrated_nnls",
                )
            },
            "rows": rows,
        }
        explicit = [v for v in rows if v["id"] != 8468]
        report["explicit_subset"] = {
            k: metric([{"truth": v["truth"], "pred": v[k]} for v in explicit])
            for k in (
                "bp_raw",
                "bp_filtered",
                "original_fusion",
                "diverse_fusion",
                "calibrated_nnls",
            )
        }
        (d / "live-results.json").write_text(json.dumps(report, indent=2))
    print("LIVE", report["all"], "subset", report["explicit_subset"], flush=True)


if __name__ == "__main__":
    main()
