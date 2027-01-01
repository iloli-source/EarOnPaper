"""Direct multi-label pitch estimation from diagnostic note mixtures (no BP input).
CC0 isolated guitar recordings only. Emily guitar is an unseen electric instrument;
no test labels or recordings used in training or threshold selection.
"""

import argparse
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from bench_blind_chords import PITCHES, SR, N, metric
from bench_real_sample_chords import TUNING, clip
from fetch_cc0_diagnostic_samples import fetch
from scipy.signal import resample_poly
from torch import nn

from earpipe.contracts import QuantizedNote
from earpipe.services.ear.poly import detect_events_poly
from earpipe.services.notate.tab_playability import UnplayableTabError, solve_playable

EMILY = "https://raw.githubusercontent.com/sfzinstruments/karoryfer.emilyguitar/b4920dc662fd9cad6dcaccdeecffdd91c8725d8c"
FFT = 8192
# Three bins per semitone, enough for tuning deviations; harmonics to 8 kHz.
GRID = 440 * 2 ** ((np.arange(36 * 3, 120 * 3) / 3 - 69) / 12)
BINS = GRID * FFT / SR
WIN = np.hanning(4096).astype(np.float32)


def features(y):
    # Find attack from input only. Use short, middle, tail spectra to preserve temporal evidence.
    y = np.asarray(y, np.float32)
    if max(abs(y)) < 1e-7:
        return np.zeros((4, len(GRID)), np.float32)
    first = int(np.flatnonzero(abs(y) > 0.035 * max(abs(y)))[0])
    blocks = []
    for start, end in [(0, 0.18), (0.18, 0.42), (0.42, 0.8), (0.8, 1.4)]:
        a = max(0, first + int(start * SR) - 1024)
        b = min(len(y), first + int(end * SR))
        frames = [y[j : j + 4096] for j in range(a, max(a + 1, b - 4096 + 1), 2048)]
        z = np.stack(
            [
                np.abs(np.fft.rfft(np.pad(f, (0, 4096 - len(f))) * WIN, n=FFT))
                for f in frames
            ]
        )
        zz = z.max(axis=0)
        blocks.append(np.interp(BINS, np.arange(len(zz)), zz))
    s = np.stack(blocks)
    return np.log1p(80 * s / max(s.max(), 1e-10)).astype(np.float32)


def emily_test(root, out):
    cache = root / "emily-audit"
    cache.mkdir(exist_ok=True)
    for f in ["LICENSE", "emily_clean.sfz"]:
        fetch(EMILY + "/" + f, cache / f)
    assert "CC0 1.0 Universal" in (cache / "LICENSE").read_text()
    assets = {}
    for group in (cache / "emily_clean.sfz").read_text().split("<group>"):
        m = re.search(r"pitch_keycenter=(\d+)", group)
        if not m:
            continue
        p = int(m[1])
        if p not in PITCHES:
            continue
        for name in re.findall(r"sample=(notes\\[^\r\n]+)", group):
            name = name.replace("\\", "/")
            if re.fullmatch(r"notes/[a-g][b#]?\d_(?:mf|p)_rr[12]\.wav", name):
                assets.setdefault(p, []).append(name)
    rng = np.random.default_rng(725101)
    rows = []
    voicings = set()
    for i in range(4000):
        ps = tuple(
            sorted(
                rng.choice(
                    sorted(assets), int(rng.integers(2, 6)), replace=False
                ).tolist()
            )
        )
        if ps in voicings:
            continue
        try:
            solve_playable([QuantizedNote(0, 2, p, 1) for p in ps])
        except UnplayableTabError:
            continue
        voicings.add(ps)
        rows.append(
            {
                "id": str(len(rows)),
                "truth": list(ps),
                "sources": {str(p): str(rng.choice(assets[p])) for p in ps},
            }
        )
        if len(rows) == 24:
            break
    assert len(rows) == 24
    names = {n for v in rows for n in v["sources"].values()}

    def download(name):
        if not re.fullmatch(r"notes/[a-g][b#]?\d_(?:mf|p)_rr[12]\.wav", name):
            raise ValueError(name)
        fetch(EMILY + "/" + name, cache / name)
        return name, hashlib.sha256((cache / name).read_bytes()).hexdigest()

    with ThreadPoolExecutor(max_workers=6) as pool:
        hashes = dict(pool.map(download, sorted(names)))
    for i, r in enumerate(rows):
        stems = {
            p: clip(
                cache / r["sources"][str(p)],
                0.2 + (j * 0.05 if i % 3 == 0 else 0),
                float(rng.uniform(0.65, 1.15))
                * (0.22 if i % 4 == 0 and j == len(r["truth"]) - 1 else 1),
            )
            for j, p in enumerate(r["truth"])
        }
        y = sum(stems.values())
        scale = 0.86 / max(abs(y))
        sf.write(out / f"{r['id']}.wav", y * scale, SR, subtype="FLOAT")
        for p, s in stems.items():
            sf.write(out / f"{r['id']}_truth_{p}.wav", s * scale, SR, subtype="FLOAT")
    (out / "manifest.json").write_text(
        json.dumps(
            {"source": EMILY, "license": "CC0-1.0", "sha256": hashes, "rows": rows},
            indent=2,
        )
    )
    return rows


def bank(root):
    cache = root / "real-note-audit"
    sources = json.loads((cache / "calibration-request.json").read_text())
    for item in json.loads((root / "real-sample-chords/manifest.json").read_text())[
        "rows"
    ]:
        sources.extend(
            {"instrument": s["instrument"], "pitch": s["midi"], "file": s["file"]}
            for s in item["sources"]
        )
    seen = set()
    result = {}
    hashes = {}
    for s in sources:
        p = s["pitch"]
        path = cache / s["instrument"] / s["file"]
        if path in seen:
            continue
        seen.add(path)
        hashes[str(path.relative_to(cache))] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        v = clip(path, 0, 1).astype(np.float32)
        result.setdefault(s["instrument"], {}).setdefault(p, []).append(v)
    return result, hashes


def train_features(root, count):
    b, hashes = bank(root)
    rng = np.random.default_rng(196411)
    X = []
    Y = []
    for i in range(count):
        ins = list(b)[i % len(b)]
        samples = b[ins]
        if i % 20 == 0:
            y = rng.normal(0, 0.005, N).astype(np.float32)
            ps = []
        else:
            size = int(rng.integers(1, 7))
            ps = sorted(rng.choice(PITCHES, size, replace=False).tolist())
            # A mixture of arbitrary and physically constrained pitch combinations, no song excerpts.
            if i % 2 == 0:
                ss = rng.choice(6, size, replace=False)
                f = rng.integers(0, 8, size=size)
                ps = sorted({TUNING[s] + int(j) for s, j in zip(ss, f)})
            y = np.zeros(N, np.float32)
            for j, p in enumerate(ps):
                if p not in samples:
                    continue
                v = samples[p][int(rng.integers(len(samples[p])))]
                # Pitch-preserving label under cents jitter; alter attack and decay, broad EQ.
                u = int(rng.choice([995, 998, 1000, 1002, 1005]))
                z = resample_poly(v, u, 1000)[:N] if u != 1000 else v.copy()
                z = z * np.exp(-np.arange(len(z)) / SR * rng.uniform(0, 1.5))
                tilt = rng.uniform(-0.4, 0.6)
                z[1:] += tilt * (z[1:] - z[:-1])
                on = round(
                    SR * (0.18 + (j * rng.uniform(0, 0.035) if i % 3 == 0 else 0))
                )
                amp = float(rng.uniform(0.25, 1.25))
                n = min(len(z), N - on)
                y[on : on + n] += z[:n] * amp
            y += rng.normal(0, 0.003 * max(abs(y)), N)
        X.append(features(y))
        Y.append(np.isin(PITCHES, ps))
        if (i + 1) % 250 == 0:
            print("generated", i + 1, flush=True)
    return np.stack(X), np.stack(Y).astype(np.float32), hashes


class Direct(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(
            nn.Flatten(),
            nn.Linear(4 * len(GRID), 384),
            nn.LayerNorm(384),
            nn.GELU(),
            nn.Dropout(0.15),
            nn.Linear(384, 192),
            nn.GELU(),
            nn.Linear(192, len(PITCHES)),
        )

    def forward(self, x):
        return self.net(x)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--count", type=int, default=1800)
    a = p.parse_args()
    r = a.root
    out = r / "direct-new"
    out.mkdir(exist_ok=True)
    # Generate the locked test set first; never read it during training or threshold selection.
    refs = (
        emily_test(r, out)
        if not (out / "manifest.json").exists()
        else json.loads((out / "manifest.json").read_text())["rows"]
    )
    torch.set_num_threads(2)
    torch.manual_seed(21984)
    X, Y, hashes = train_features(r, a.count)
    valdir = r / "freepats-chords"
    val = json.loads((valdir / "manifest.json").read_text())["rows"]
    vx = torch.from_numpy(
        np.stack([features(sf.read(valdir / f"{v['id']}.wav")[0]) for v in val])
    )
    models = []
    for weight in [2.0, 5.0]:
        torch.manual_seed(21984)
        model = Direct()
        optim = torch.optim.AdamW(model.parameters(), lr=0.001, weight_decay=0.001)
        loss = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(weight))
        xt = torch.from_numpy(X)
        yt = torch.from_numpy(Y)
        for epoch in range(24):
            model.train()
            for ix in torch.randperm(len(xt)).split(64):
                l = loss(model(xt[ix]), yt[ix])
                optim.zero_grad()
                l.backward()
                optim.step()
            if (epoch + 1) % 8 == 0:
                print("trained", weight, epoch + 1, float(l.detach()), flush=True)
        model.eval()
        with torch.no_grad():
            prob = model(vx).sigmoid().numpy()
        options = []
        for t in np.arange(0.10, 0.91, 0.05):
            vv = [
                {"truth": v["truth"], "pred": PITCHES[pr >= t].tolist()}
                for v, pr in zip(val, prob)
            ]
            options.append((metric(vv), float(t)))
        # Include all-note coverage in model selection. Report both recall-oriented and exact-oriented settings.
        exact = max(
            options, key=lambda v: (v[0]["exact"], v[0]["all_notes"], v[0]["f1"])
        )
        recall = max(
            (x for x in options if x[0]["fp"] <= max(1, int(x[0]["tp"] * 0.27))),
            key=lambda v: (v[0]["all_notes"], v[0]["exact"], v[0]["f1"]),
            default=exact,
        )
        models.append((weight, model, exact, recall))
        print("validation", weight, exact, recall, flush=True)
    # Fresh instrument: inference receives WAV only. Comparison no test tuning.
    results = []
    for v in refs:
        wav = out / f"{v['id']}.wav"
        y, _ = sf.read(wav)
        x = torch.from_numpy(features(y)[None])
        row = dict(**v)
        raw = detect_events_poly(wav)
        row["bp"] = sorted({int(e.midi) for e in raw if e.midi in PITCHES})
        for weight, model, exact, recall in models:
            with torch.no_grad():
                pr = model(x).sigmoid().numpy()[0]
            for name, (_, t) in [("exact", exact), ("recall", recall)]:
                row[f"w{int(weight)}_{name}"] = PITCHES[pr >= t].tolist()
        results.append(row)
        print("test", v["id"], row["truth"], row["bp"], row["w5_recall"], flush=True)
        keys = ["bp", "w2_exact", "w2_recall", "w5_exact", "w5_recall"]
        report = {
            "train_count": a.count,
            "train_hashes": hashes,
            "validation": [
                {"weight": w, "exact": e, "recall": rr} for w, _, e, rr in models
            ],
            "metrics": {
                k: metric([{"truth": x["truth"], "pred": x[k]} for x in results])
                for k in keys
            },
            "rows": results,
        }
        (out / "results.json").write_text(json.dumps(report, indent=2))
    print("TEST", report["metrics"], flush=True)


if __name__ == "__main__":
    main()
