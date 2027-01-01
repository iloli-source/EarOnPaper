"""Inference only; attach 2s real subsequent waveform to end of diagnostic window."""

import json
import os
import subprocess
from pathlib import Path

import bench_techs_holdout_events as held
import soundfile as sf
import torch
from bench_techs_holdout_events import sound_intervals
from harmonica import Harmonica

torch.set_num_threads(2)
torch.set_num_interop_threads(1)
base = Path(os.environ.get("EARONPAPER_BENCH_BASE", "/tmp/earonpaper-rd"))
out = base / "context-probe"
out.mkdir(exist_ok=True)
h = Harmonica("medium", device="cpu", batch_size=2)
bench = base / "repo/spike/ear-pipeline/bench"
for subset in ("techs-continuous", "techs-fusion-fresh"):
    root = base / subset
    dest = out / subset
    dest.mkdir(exist_ok=True)
    (dest / "blind").mkdir(exist_ok=True)
    for r in json.loads((root / "refs.json").read_text()):
        y, sr = sf.read(root / f"{r['source']}.wav")
        prefix = sf.read(root / "blind" / f"{r['key']}.wav")[0]
        raw = y[: int(40 * sr)]
        scale = max(abs(prefix)) / max(abs(raw))
        y = y[34 * sr : 42 * sr] * scale
        assert len(y) == 8 * sr
        sf.write(dest / "blind" / f"{r['key']}.wav", y, sr, subtype="FLOAT")
    H = {}
    S = {}
    for p in sorted((dest / "blind").glob("*.wav")):
        n = h.transcribe(p)
        H[p.stem] = [
            [int(a), float(b), float(c)]
            for a, b, c in zip(n.pitches, n.onsets, n.offsets)
        ]
        held.DURATION = 8.0
        S[p.stem] = sound_intervals(base / "soundshed-audit/poly-runner", p)
        print(subset, p.stem, len(H[p.stem]), len(S[p.stem]), flush=True)
    (dest / "medium-events.json").write_text(json.dumps(H))
    (dest / "sound-events.json").write_text(json.dumps(S))
    subprocess.run(
        [
            str(base / "bp-venv/bin/python"),
            str(bench / "techs_bp_event_worker.py"),
            str(dest / "blind"),
            str(dest / "bp-events.json"),
            "8",
        ],
        check=True,
    )
    subprocess.run(
        [
            str(base / "venv/bin/python"),
            str(bench / "bench_jit_continuous_inference.py"),
            str(dest),
            str(dest / "jit-events.json"),
        ],
        check=True,
        env={
            **os.environ,
            "PYTHONPATH": f"{base / 'jit-audit'}:{base / 'jit-audit/deps'}",
        },
    )
