"""Independent diagnostic of external MIT HCQT+Mel model (fold 1).
Vendor code/weights not included; input only isolated annotated chord samples.
Static pitch-set test, not frame-aligned transcription.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import librosa
import numpy as np
import torch
import yaml
from scipy.ndimage import uniform_filter1d

parser = argparse.ArgumentParser()
parser.add_argument("--model-dir", type=Path, required=True)
parser.add_argument("--cache", type=Path, required=True)
args = parser.parse_args()
MODEL = args.model_dir.resolve()
CACHE = args.cache.resolve()
sys.path.insert(0, str(MODEL))
from src.models.cnn_mtl import cnn_mtl

torch.set_num_threads(2)
config = yaml.safe_load((MODEL / "configs/cnn_mtl_config.yaml").read_text())
model = cnn_mtl(config)
model.load_state_dict(
    torch.load(MODEL / "model_best.pt", map_location="cpu", weights_only=True),
    strict=True,
)
model.eval()
refs = json.loads((CACHE / "manifest.json").read_text())


def metric(rows, key):
    tp = sum(len(set(r["truth"]) & set(r[key])) for r in rows)
    fp = sum(len(set(r[key]) - set(r["truth"])) for r in rows)
    fn = sum(len(set(r["truth"]) - set(r[key])) for r in rows)
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "f1": 2 * tp / max(1, 2 * tp + fp + fn),
        "exact": sum(set(r["truth"]) == set(r[key]) for r in rows),
        "all_notes": sum(set(r["truth"]) <= set(r[key]) for r in rows),
        "n": len(rows),
    }


rows = []
for i, r in enumerate(refs):
    t = time.monotonic()
    y, _ = librosa.load(CACHE / r["id"], sr=22050, mono=True)
    env = np.sqrt(np.maximum(uniform_filter1d(y.astype(float) ** 2, size=265), 0))
    start = max(0, int(np.flatnonzero(env > max(env) * 0.12)[0]) - 1102)
    y = y[start : start + 44100]
    y = y / max(abs(y)) * 0.86
    hc = []
    for h in [0.5, 1, 2, 3, 4, 5]:
        z = np.abs(
            librosa.vqt(
                y=y,
                sr=22050,
                hop_length=512,
                fmin=librosa.note_to_hz("E2") * h,
                n_bins=144,
                bins_per_octave=36,
                gamma=0,
            )
        )
        hc.append(librosa.amplitude_to_db(z, ref=np.max) / 80 + 1)
    mel = librosa.feature.melspectrogram(
        y=y, sr=22050, n_mels=256, n_fft=2048, hop_length=512
    )
    mel = librosa.power_to_db(mel, ref=np.max) / 80 + 1
    n = min(min(z.shape[-1] for z in hc), mel.shape[-1])
    # predetermined 12 uniformly spaced frame centers, same for all chords
    idx = np.unique(
        np.clip(
            np.rint(np.linspace(0.12, 0.70, 12) * 22050 / 512).astype(int), 0, n - 1
        )
    )

    def window(x, n=n, idx=idx):
        x = np.pad(x[..., :n], [(0, 0), (0, 0), (9, 9)])
        return torch.from_numpy(
            np.stack([x[..., j : j + 19] for j in idx]).astype(np.float32)
        )

    inputs = {"hcqt": window(np.stack(hc)), "mel": window(mel[None])}
    with torch.no_grad():
        out = model(inputs)
    aux = out["multipitch_logits"].sigmoid().numpy()
    tab = out["tab_logits"].reshape(-1, 6, 21).softmax(-1).numpy()
    mp = np.median(aux, axis=0)
    tab_avg = np.mean(tab, axis=0)
    frets = tab_avg.argmax(axis=-1)
    for k in range(6):
        if frets[k] == 20 and tab_avg[k, :20].max() > 0.45:
            frets[k] = tab_avg[k, :20].argmax()
    paux = np.flatnonzero(mp > 0.5) + 40
    pt = [int(p + f) for p, f in zip([40, 45, 50, 55, 59, 64], frets) if f != 20]
    rows.append(
        dict(
            **r,
            aux=paux.tolist(),
            tab=sorted(set(pt)),
            pred_frets=frets.tolist(),
            seconds=round(time.monotonic() - t, 2),
        )
    )
    print(i, r["truth"], paux.tolist(), pt, rows[-1]["seconds"], flush=True)
    report = {"rows": rows, "metrics": {k: metric(rows, k) for k in ("aux", "tab")}}
    (MODEL / "results.json").write_text(json.dumps(report, indent=2))
print(report["metrics"])
