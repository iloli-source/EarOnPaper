"""Blind fixed 2x time-stretch experiment. No labels read until scoring."""

import json
import os
import subprocess
from pathlib import Path

import soundfile as sf
import torch
from bench_external_poly_detector import infer
from harmonica import Harmonica

torch.set_num_threads(2)
torch.set_num_interop_threads(1)
base = Path(os.environ.get("EARONPAPER_BENCH_BASE", "/tmp/earonpaper-rd"))
out = base / "tempo-probe"
out.mkdir(exist_ok=True)
h = Harmonica("medium", device="cpu", batch_size=2)
for subset in os.environ.get("EARONPAPER_TEMPO_SUBSETS", "techs-continuous").split(","):
    root = base / subset
    dest = out / subset
    dest.mkdir(exist_ok=True)
    result = {}
    for p in sorted((root / "blind").glob("*.wav"))[
        : int(os.environ.get("EARONPAPER_TEMPO_MAX_CLIPS", "3"))
    ]:
        q = dest / p.name
        subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(p),
                "-af",
                "rubberband=tempo=0.5:transients=crisp:window=short",
                "-c:a",
                "pcm_f32le",
                str(q),
            ],
            check=True,
        )
        y, sr = sf.read(q)
        length = len(y) / sr
        scale = 40 / length
        n = h.transcribe(q)
        hnotes = [
            [int(a), float(b) * scale, min(40.0, float(c) * scale)]
            for a, b, c in zip(n.pitches, n.onsets, n.offsets)
        ]
        events = infer(base / "soundshed-audit/poly-runner", y, sr, [])
        starts = {}
        sn = []
        for typ, pitch, t in events:
            t = max(0.0, min(40.0, t * scale))
            if pitch in starts:
                sn.append([pitch, starts.pop(pitch), t])
            if typ == 0:
                starts[pitch] = t
        sn += [[pitch, t, 40.0] for pitch, t in starts.items()]
        result[p.stem] = {"medium": hnotes, "sound": sn, "length": length}
        (dest / "predictions.json").write_text(json.dumps(result))
        print(subset, p.stem, len(hnotes), len(sn), length, flush=True)
