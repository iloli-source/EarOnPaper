"""Same BP TFLite settings as bp_worker, reused for anonymous diagnostic WAVs."""

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("TF_NUM_INTRAOP_THREADS", "1")
os.environ.setdefault("TF_NUM_INTEROP_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "earpipe/services/ear"))
from bp_worker import _install_net_guard

_install_net_guard()
from basic_pitch import ICASSP_2022_MODEL_PATH
from basic_pitch.inference import predict

if __name__ == "__main__":
    folder, output = map(Path, sys.argv[1:3])
    duration = float(sys.argv[3]) if len(sys.argv) > 3 else 3.75
    model = str(Path(str(ICASSP_2022_MODEL_PATH)).parent / "nmp.tflite")
    out = {}
    for f in sorted(folder.glob("*.wav")):
        _, _, events = predict(str(f), model, onset_threshold=0.5, frame_threshold=0.3)
        out[f.stem] = sorted(
            [
                [int(p), float(on), min(duration, float(off))]
                for on, off, p, amplitude, _ in events
                if off - on >= 0.05 and amplitude >= 0.15 and on < duration
            ]
        )
        output.write_text(json.dumps(out, indent=2))
