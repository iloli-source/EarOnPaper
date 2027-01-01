"""Local HCQT+Mel fold-1 inference, features reconstructed from published extract_features.py and amt-tools.
No training data/downloads; weights-only checkpoint, same isolated synthetic test cases as ab_harmonics.py.
"""

import argparse, sys, json, socket, time
from pathlib import Path
import numpy as np, soundfile as sf, librosa, yaml, torch
from scipy.optimize import linear_sum_assignment
from dataclasses import dataclass, asdict
import types

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--source-dir", required=True, type=Path)
parser.add_argument("--checkpoint", required=True, type=Path)
parser.add_argument("--config", required=True, type=Path)
parser.add_argument("--case-dir", required=True, type=Path)
args = parser.parse_args()
# Load inference subpackages only, not the training package initializer.
for name, path in [("src", "src"), ("src.utils", "src/utils")]:
    pkg = types.ModuleType(name)
    pkg.__path__ = [str(args.source_dir.resolve() / path)]
    sys.modules[name] = pkg
from src.models import get_model
from src.utils.config_helpers import process_config
# prevent Python library network use during inference


def no_net(*a, **kw):
    raise RuntimeError("network disallowed during benchmark")


socket.socket.connect = no_net
socket.create_connection = no_net
socket.getaddrinfo = no_net
torch.set_num_threads(2)
torch.set_num_interop_threads(1)
OUT = args.case_dir
SR = 22050
HOP = 512
WIN = 19
config = process_config(yaml.safe_load(args.config.read_text()))
config["training"]["device"] = "cpu"
model = get_model(config)
model.load_state_dict(
    torch.load(args.checkpoint, map_location="cpu", weights_only=True), strict=True
)
model.eval()
tuning = np.array(config["instrument"]["tuning"])
sil = 20


@dataclass
class E:
    midi: int
    onset: float
    offset: float
    confidence: float


def features(y):
    h = []
    for k in (0.5, 1, 2, 3, 4, 5):
        v = librosa.vqt(
            y=y,
            sr=SR,
            hop_length=HOP,
            fmin=librosa.note_to_hz("E2") * k,
            n_bins=144,
            bins_per_octave=36,
            gamma=0,
        )
        h.append(
            (librosa.amplitude_to_db(np.abs(v), ref=np.max) / 80 + 1).astype(np.float32)
        )
    mel = (
        librosa.power_to_db(
            librosa.feature.melspectrogram(
                y=y,
                sr=SR,
                n_mels=256,
                n_fft=2048,
                hop_length=HOP,
                center=True,
                htk=False,
            ),
            ref=np.max,
        )
        / 80
        + 1
    ).astype(np.float32)[None]
    n = min([x.shape[-1] for x in h] + [mel.shape[-1]])
    return {"hcqt": np.stack([x[..., :n] for x in h]), "mel": mel[..., :n]}, n


def predict(y):
    feat, n = features(y)
    windows = {
        k: torch.nn.functional.pad(torch.from_numpy(v)[None], (WIN // 2, WIN // 2))
        .unfold(3, WIN, 1)
        .permute(0, 3, 1, 2, 4)
        .squeeze(0)
        for k, v in feat.items()
    }
    outputs = []
    aux = []
    with torch.no_grad():
        for i in range(0, n, 32):
            result = model({k: v[i : i + 32] for k, v in windows.items()})
            outputs.append(result["tab_logits"].view(-1, 6, 21).cpu())
            aux.append(result["multipitch_logits"].cpu())
    logits = torch.cat(outputs)
    probs = torch.softmax(logits, dim=-1)
    pred = logits.argmax(-1)
    non = logits.clone()
    non[:, :, sil] = -float("inf")
    best = non.argmax(-1)
    p = probs.gather(2, best.unsqueeze(-1)).squeeze(-1)
    mask = (pred == sil) & (p > 0.45)
    pred[mask] = best[mask]
    # collapse strings to absolute pitch frame activation; no voicing reconstruction
    mat = np.zeros((n, 49), dtype=bool)
    prob = np.zeros_like(mat, dtype=float)
    for s, base in enumerate(tuning):
        a = pred[:, s].numpy()
        pos = np.where(a != sil)[0]
        mi = base + a[pos] - 40
        valid = (mi >= 0) & (mi < 49)
        pos = pos[valid]
        mi = mi[valid]
        mat[pos, mi] = True
        prob[pos, mi] = np.maximum(prob[pos, mi], probs[pos, s, a[pos]].numpy())
    am = torch.sigmoid(torch.cat(aux)).numpy()
    return mat, prob, am


def events(mat, prob):
    out = []
    for p in range(mat.shape[1]):
        edges = np.flatnonzero(np.diff(np.r_[False, mat[:, p], False].astype(int)))
        for a, b in zip(edges[::2], edges[1::2]):
            if (b - a) * HOP / SR >= 0.05:
                out.append(
                    E(40 + p, a * HOP / SR, b * HOP / SR, float(np.max(prob[a:b, p])))
                )
    return sorted(out, key=lambda e: (e.onset, e.midi))


def score(truth, pred, tol=0.10):
    if not truth or not pred:
        tp = 0
    else:
        cost = np.array(
            [
                [
                    abs(a[1] - p.onset)
                    if a[0] == p.midi and abs(a[1] - p.onset) <= tol
                    else 1000
                    for p in pred
                ]
                for a in truth
            ]
        )
        i, j = linear_sum_assignment(cost)
        tp = int(np.sum(cost[i, j] < 1000))
    fp = len(pred) - tp
    fn = len(truth) - tp
    return [tp, fp, fn, 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 1.0]


raw = json.loads((OUT / "results.json").read_text())
results = {}
for name, v in raw.items():
    t = time.monotonic()
    y, sr = sf.read(OUT / (name + ".wav"), dtype="float32")
    assert sr == SR
    mat, p, a = predict(y)
    e = events(mat, p)
    aux = events(a > 0.5, a)
    results[name] = {
        "tab": score(v["truth"], e),
        "aux": score(v["truth"], aux),
        "events": [asdict(x) for x in e],
        "aux_events": [asdict(x) for x in aux],
        "seconds": round(time.monotonic() - t, 3),
    }
    print(
        name,
        results[name]["tab"],
        results[name]["aux"],
        results[name]["seconds"],
        flush=True,
    )
    (OUT / "hcqt-results.json").write_text(json.dumps(results, indent=2))
for key in ("tab", "aux"):
    t, f, n = np.sum([v[key][:3] for v in results.values()], axis=0)
    print(key, "TP/FP/FN", t, f, n, "micro F1", 2 * t / (2 * t + f + n), flush=True)
