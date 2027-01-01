"""Full (pre-threshold) note probabilities with independent CC0 archtop blind test."""

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_blind_chords import PITCHES, SR, metric
from bench_external_poly_detector import infer
from bench_real_sample_chords import clip
from fetch_cc0_diagnostic_samples import fetch
from scipy.optimize import minimize
from scipy.special import expit

from earpipe.contracts import QuantizedNote
from earpipe.services.ear.poly import detect_events_poly
from earpipe.services.notate.tab_playability import UnplayableTabError, solve_playable

BASE = "https://raw.githubusercontent.com/sfzinstruments/karoryfer.shinyguitar/57243cca85277dbcc120ce17c6178032f93c80f3"


def fixtures(root, out):
    cache = root / "shiny-audit"
    cache.mkdir(exist_ok=True)
    fetch(BASE + "/LICENSE", cache / "LICENSE")
    fetch(BASE + "/Programs/acoustic.sfz", cache / "acoustic.sfz")
    assert "CC0 1.0 Universal" in (cache / "LICENSE").read_text()
    assets = {}
    for group in (cache / "acoustic.sfz").read_text().split("<group>"):
        m = re.search(r"pitch_keycenter=(\d+)", group)
        if not m:
            continue
        p = int(m[1])
        if p not in PITCHES:
            continue
        for fname in re.findall(r"sample=(acoustic\\[^\r\n]+)", group):
            name = "Samples/" + fname.replace("\\", "/")
            if re.fullmatch(
                r"Samples/acoustic/[a-g][b#]?\d_vl[23]_rr[12]_1\.wav", name
            ):
                assets.setdefault(p, []).append(name)
    rng = np.random.default_rng(642819)
    rows = []
    known = set()
    for i in range(4000):
        ps = tuple(
            sorted(
                rng.choice(
                    sorted(assets), int(rng.integers(2, 7)), replace=False
                ).tolist()
            )
        )
        if ps in known:
            continue
        try:
            solve_playable([QuantizedNote(0, 2, p, 1) for p in ps])
        except UnplayableTabError:
            continue
        known.add(ps)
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

    def download(n):
        assert re.fullmatch(r"Samples/acoustic/[a-g][b#]?\d_vl[23]_rr[12]_1\.wav", n)
        fetch(BASE + "/" + n, cache / n)
        return n, hashlib.sha256((cache / n).read_bytes()).hexdigest()

    with ThreadPoolExecutor(max_workers=6) as e:
        hashes = dict(e.map(download, sorted(names)))
    for i, r in enumerate(rows):
        stems = {
            p: clip(
                cache / r["sources"][str(p)],
                0.2 + (j * 0.04 if i % 3 == 0 else 0),
                float(rng.uniform(0.7, 1.2))
                * (0.16 if i % 4 == 0 and j == len(r["truth"]) - 1 else 1),
            )
            for j, p in enumerate(r["truth"])
        }
        y = sum(stems.values())
        scale = 0.86 / max(abs(y))
        sf.write(out / f"{r['id']}.wav", y * scale, SR, subtype="FLOAT")
        for p, v in stems.items():
            sf.write(out / f"{r['id']}_truth_{p}.wav", v * scale, SR, subtype="FLOAT")
    (out / "manifest.json").write_text(
        json.dumps(
            {"rows": rows, "sha256": hashes, "source": BASE, "license": "CC0-1.0"},
            indent=2,
        )
    )
    return rows


def posterior(exe, y, sr):
    with tempfile.NamedTemporaryFile(suffix=".f32") as f:
        np.asarray(y, dtype="<f4").tofile(f.name)
        data = subprocess.check_output(
            [str(exe), f.name, str(sr)], text=True, timeout=30
        )
    a = np.loadtxt(data.splitlines(), delimiter=",")
    assert a.shape[1] == 1 + 2 * len(PITCHES)
    return a[:, 0], a[:, 1::2], a[:, 2::2]


def features(exe, y, sr, b, s):
    time, prob, attack = posterior(exe, y, sr)
    # Max, robust top, sustained duration, local onset and evidence before/after strongest attack.
    bvec = np.isin(PITCHES, b)
    svec = np.isin(PITCHES, s)
    rows = []
    for j, p in enumerate(PITCHES):
        q = prob[:, j]
        at = attack[:, j]
        low = [
            k
            for k, l in enumerate(PITCHES)
            if l < p and abs(2 ** ((p - l) / 12) - round(2 ** ((p - l) / 12))) < 0.025
        ]
        oth = prob[:, low].max(axis=1) if low else np.zeros(len(q))
        ix = int(np.argmax(at))
        window = (time >= time[ix]) & (time <= time[ix] + 0.15)
        delta = q - oth
        vals = [
            q.max(),
            np.quantile(q, 0.9),
            np.quantile(q, 0.75),
            at.max(),
            np.quantile(at, 0.95),
            *[(q >= t).sum() / len(q) for t in [0.3, 0.5, 0.7, 0.8]],
            np.mean(q[window]),
            max(delta),
            np.maximum(delta, 0).mean(),
            oth.max(),
            np.corrcoef(q, oth)[0, 1] if np.std(q) * np.std(oth) > 1e-9 else 0,
            bvec[j],
            svec[j],
        ]
        rows.append(vals)
    return np.nan_to_num(np.array(rows))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--exe", type=Path, required=True)
    p.add_argument("--post-exe", type=Path, required=True)
    a = p.parse_args()
    r = a.root
    out = r / "soft-new"
    out.mkdir(exist_ok=True)
    refs = (
        fixtures(r, out)
        if not (out / "manifest.json").exists()
        else json.loads((out / "manifest.json").read_text())["rows"]
    )
    old = json.loads((r / "soundshed-audit/ensemble-results.json").read_text())
    groups = {}
    for ds in ["real-sample-chords", "temporal-new", "freepats-chords", "direct-new"]:
        groups[ds] = []
        for v in old[ds]["rows"]:
            y, sr = sf.read(r / ds / f"{v['id']}.wav")
            groups[ds].append((v, features(a.post_exe, y, sr, v["bp"], v["sound"])))
        print("features", ds, flush=True)
    train = groups["real-sample-chords"] + groups["temporal-new"]
    val = groups["freepats-chords"] + groups["direct-new"]
    X = np.concatenate([x for v, x in train])
    Y = np.concatenate([np.isin(PITCHES, v["truth"]) for v, x in train]).astype(float)
    mean = X.mean(0)
    std = X.std(0) + 1e-6

    def norm(x):
        return np.column_stack([np.ones(len(x)), (x - mean) / std])

    X = norm(X)
    weight = np.where(Y == 1, 5.0, 1.0)

    def obj(w):
        z = X @ w
        g = X.T @ (weight * (expit(z) - Y)) / len(Y)
        g[1:] += 0.04 * w[1:]
        return np.mean(weight * (np.logaddexp(0, z) - Y * z)) + 0.02 * np.dot(
            w[1:], w[1:]
        ), g

    w = minimize(obj, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B").x

    def pred(x, t):
        return PITCHES[expit(norm(x) @ w) >= t].tolist()

    opts = []
    for t in np.arange(0.05, 0.96, 0.05):
        m = metric([{"truth": v["truth"], "pred": pred(x, t)} for v, x in val])
        opts.append((m, float(t)))
    exact = max(opts, key=lambda m: (m[0]["exact"], m[0]["all_notes"], m[0]["f1"]))
    fn_limit = sum(len(set(v["truth"]) - set(v["sound"])) for v, x in val)
    recall = max(
        (x for x in opts if x[0]["fn"] <= fn_limit),
        key=lambda m: (m[0]["exact"], m[0]["f1"]),
        default=min(opts, key=lambda m: m[0]["fn"]),
    )
    print("validation", exact, recall, fn_limit, flush=True)
    # Retrospective FSBS: NOT held-out, no threshold fit on it.
    fsbs = json.loads((r / "resolver-new/results.json").read_text())["rows"]
    retro = []
    for v in fsbs:
        y, sr = sf.read(r / "resolver-new" / f"{v['id']}.wav")
        x = features(a.post_exe, y, sr, v["bp"], v["sound"])
        retro.append(
            {
                "id": v["id"],
                "truth": v["truth"],
                "bp": v["bp"],
                "sound": v["sound"],
                "union": v["union"],
                "soft_exact": pred(x, exact[1]),
                "soft_recall": pred(x, recall[1]),
            }
        )
    keys = ["bp", "sound", "union", "soft_exact", "soft_recall"]

    def metrics(rows):
        return {
            k: metric([{"truth": v["truth"], "pred": v[k]} for v in rows]) for k in keys
        }

    print("RETRO", metrics(retro), flush=True)
    rows = []
    for v in refs:
        f = out / f"{v['id']}.wav"
        y, sr = sf.read(f)
        raw = detect_events_poly(f)
        b = sorted({int(e.midi) for e in raw if e.midi in PITCHES})
        ev = infer(a.exe, y, sr, [])
        s = sorted({p for typ, p, t in ev if typ == 0 and p in PITCHES})
        x = features(a.post_exe, y, sr, b, s)
        row = dict(
            **v,
            bp=b,
            sound=s,
            union=sorted(set(b) | set(s)),
            soft_exact=pred(x, exact[1]),
            soft_recall=pred(x, recall[1]),
        )
        row["missing_union"] = sorted(set(v["truth"]) - set(row["union"]))
        row["recovered_exact"] = sorted(
            set(row["missing_union"]) & set(row["soft_exact"])
        )
        row["recovered_recall"] = sorted(
            set(row["missing_union"]) & set(row["soft_recall"])
        )
        rows.append(row)
        report = {
            "train_n": len(train),
            "validation_n": len(val),
            "validation_exact": exact,
            "validation_recall": recall,
            "retrospective": {"metrics": metrics(retro), "rows": retro},
            "metrics": metrics(rows),
            "rows": rows,
        }
        (out / "results.json").write_text(json.dumps(report, indent=2))
        print(
            v["id"], v["truth"], b, s, row["soft_exact"], row["soft_recall"], flush=True
        )
    print("TEST", report["metrics"], flush=True)


if __name__ == "__main__":
    main()
