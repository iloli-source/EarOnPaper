"""Diagnostic waveform-to-onset-to-strict TAB. Never use reference labels for inference."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.ndimage import uniform_filter1d

from earpipe.contracts import QuantizedNote
from earpipe.services.notate.tab_musicxml import write_tab_musicxml
from earpipe.services.notate.tab_playability import UnplayableTabError


def bounds(y, sr):
    rms = np.sqrt(
        np.maximum(
            uniform_filter1d(y.astype(float) ** 2, size=max(1, int(sr * 0.012))), 0
        )
    )
    if max(rms) < 1e-8:
        return None
    idx = np.where(rms >= 0.10 * max(rms))[0]
    tail = np.where(rms >= 0.04 * max(rms))[0]
    return float(idx[0] / sr), float(max(idx[0] + 1, tail[-1] + 1) / sr)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--case-dir", required=True, type=Path)
    a = p.parse_args()
    d = a.case_dir
    out = d / "tab-poc"
    out.mkdir(exist_ok=True)
    ref = json.loads((d / "calibrated-separation-results.json").read_text())["rows"]
    rows = []
    for r in ref:
        i = r["id"]
        pred = []
        for note in r["pred"]:
            # predicted single-note waveform only; labels are used below strictly for evaluation
            s, sr = sf.read(d / f"{i}_calibrated_{note}.wav")
            time = bounds(s, sr)
            if time is not None:
                pred.append((note, *time))
        notes = []
        for midi, on, off in pred:
            # fixed 120 BPM diagnostic grid only, not tempo estimation;
            # actual onset and offset are separately preserved in the event.
            start = round(on * 2 * 8) / 8
            end = max(start + 0.125, round(off * 2 * 8) / 8)
            notes.append(QuantizedNote(start, end - start, midi, 1.0, on, off))
        try:
            write_tab_musicxml(
                notes, out / f"{i}.musicxml", bpm=120, title="Diagnostic chord"
            )
            playable = True
            err = None
        except (UnplayableTabError, ValueError) as e:
            playable = False
            err = str(e)
        truth = []
        for note in r["truth"]:
            s, sr = sf.read(d / f"{i}_truth_{note}.wav")
            t = bounds(s, sr)
            if t:
                truth.append((note, *t))
        true_by = {n: (on, off) for n, on, off in truth}
        pred_by = {n: (on, off) for n, on, off in pred}
        matched = [
            n
            for n, (on, off) in pred_by.items()
            if n in true_by and abs(on - true_by[n][0]) <= 0.05
        ]
        exact = len(matched) == len(truth) == len(pred)
        rows.append(
            {
                "id": i,
                "name": r["name"],
                "truth": truth,
                "pred": pred,
                "matched_onsets": matched,
                "exact_pitch_onset": exact,
                "playable_tab": playable,
                "error": err,
            }
        )
    tp = sum(len(r["matched_onsets"]) for r in rows)
    fp = sum(len(r["pred"]) - len(r["matched_onsets"]) for r in rows)
    fn = sum(len(r["truth"]) - len(r["matched_onsets"]) for r in rows)
    report = {
        "n": len(rows),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "pitch_onset_f1": 2 * tp / (2 * tp + fp + fn),
        "exact_pitch_onset": sum(r["exact_pitch_onset"] for r in rows),
        "playable_output": sum(r["playable_tab"] for r in rows),
        "exact_and_playable": sum(
            r["exact_pitch_onset"] and r["playable_tab"] for r in rows
        ),
        "rows": rows,
    }
    (out / "results.json").write_text(json.dumps(report, indent=2))
    print({k: v for k, v in report.items() if k != "rows"})


if __name__ == "__main__":
    main()
