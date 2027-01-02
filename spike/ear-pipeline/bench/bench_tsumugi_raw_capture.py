"""Read-only hooks on frozen Tsumugi V1. No labels passed to inference."""

import json
import os
from dataclasses import asdict
from pathlib import Path

import numpy as np
import torch
from instrument_agnostic_amt.amt.cli import infer
from instrument_agnostic_amt.amt.inference import v1_windowed as v
from instrument_agnostic_amt.amt.modeling.heads import semi_crf as sc

out = Path(os.environ["AUDIT_DIR"])
out.mkdir(exist_ok=True, parents=True)
state = {"index": -1, "windows": [], "consumed": 0, "note_traces": []}
original_decode = v.decode_pitch_intervals
original_score = sc._build_interval_score
original_boundary = v._decode_boundary_map
original_main = v.decode_v1_notes
original_build = v.WindowNoteStitcher._build_interval_note


def decode(*args, **kw):
    state["index"] += 1
    idx = state["index"]
    row = {
        "index": idx,
        "force": kw["forced_start_pos"],
        "valid_lengths": args[3].tolist(),
        "tracks": args[0].shape[2],
        "chunks": [],
    }
    state["current"] = row
    state["windows"].append(row)
    result = original_decode(*args, **kw)
    row["decoded"] = result[0]
    return result


def score(*args, **kw):
    x = original_score(*args, **kw)
    row = state["current"]
    i = len(row["chunks"])
    fn = f"{row['index']:02d}-scores-{i:02d}.npy"
    np.save(out / fn, x.detach().cpu().numpy())
    row["chunks"].append(
        {
            "file": fn,
            "shape": list(x.shape),
            "scaling": kw["length_scaling"],
            "penalty": kw["length_penalty"],
            "bias": kw["note_bias"],
        }
    )
    return x


def boundary(logits, entries):
    result = original_boundary(logits, entries)
    state["current"].update(
        boundary_logits=logits.float().detach().cpu().tolist(),
        boundary_entries=entries,
        boundary_decoded=[[list(k), r] for k, r in result.items()],
    )
    return result


def build(self, **kw):
    result = original_build(self, **kw)
    state["note_traces"].append(
        {"raw": kw, "note": asdict(result) if result is not None else None}
    )
    return result


def main(*args, **kw):
    _, config, _ = args[:3]
    old_cb = kw.get("on_window_consumed")

    def cb(stitcher, window_start):
        row = state["windows"][state["consumed"]]
        row.update(
            window_start_sample=int(window_start),
            hop=config.hop_length,
            sr=config.sample_rate,
        )
        state["consumed"] += 1
        if old_cb is not None:
            old_cb(stitcher, window_start)
        (out / "windows.json").write_text(json.dumps(state["windows"]))
        (out / "notes.json").write_text(json.dumps(state["note_traces"]))

    kw["on_window_consumed"] = cb
    result = original_main(*args, **kw)
    (out / "final_notes.json").write_text(json.dumps([asdict(n) for n in result[0]]))
    return result


v.decode_pitch_intervals = decode
sc._build_interval_score = score
v._decode_boundary_map = boundary
v.WindowNoteStitcher._build_interval_note = build
v.decode_v1_notes = main
torch.set_num_threads(1)
infer.main()
