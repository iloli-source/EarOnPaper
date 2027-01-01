import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_four_model_fusion import fusion
from bench_harmonica_comparison import cut, scores
from scipy.signal import find_peaks, stft


def hz(p):
    return 440 * 2 ** ((p - 69) / 12)


def harmonic(p, q):
    r = 2 ** ((q - p) / 12)
    return r >= 1.95 and abs(r - round(r)) < 0.045 and round(r) <= 6


def targeted(path, events):
    y, sr = sf.read(path)
    y = y.mean(axis=1) if y.ndim > 1 else y
    baseline = fusion(events)
    # Long parent must have at least two independent agreeing model evidence, with ≥.35s sustain.
    H = events["medium"]
    S = events["sound"]
    J = events["jit"]
    events["bp"]
    parents = [
        e
        for e in H
        if e[2] - e[1] >= 0.35
        and any(
            s[0] == e[0] and abs(s[1] - e[1]) <= 0.1 and s[2] - s[1] >= 0.35
            for s in S + J
        )
    ]
    if not parents:
        return baseline, []
    _f, t, z = stft(y, sr, nperseg=440, noverlap=330, nfft=2048)
    a = abs(z)
    log = np.log1p(2500 * a / max(a.max(), 1e-12))
    pos = np.pad(np.maximum(0, log[:, 2:] - log[:, :-2]).sum(axis=0), (1, 1))
    neg = np.pad(np.maximum(0, log[:, :-2] - log[:, 2:]).sum(axis=0), (1, 1))
    if max(pos) <= 0:
        return baseline, []
    peaks = find_peaks(
        pos, distance=12, prominence=max(pos) * 0.025, height=max(pos) * 0.12
    )[0]
    negpeaks = find_peaks(
        neg, distance=6, prominence=max(pos) * 0.015, height=max(pos) * 0.03
    )[0]
    f2, t2, z2 = stft(y, sr, nperseg=882, noverlap=772, nfft=4096)
    energy = abs(z2)
    repairs = []
    for i in peaks:
        at = float(t[i])
        active = [e for e in parents if e[1] + 0.15 < at < e[2] - 0.05]
        if not active:
            continue
        # If lower parent really restarts according to H or S, do not assign its attack to child.
        if any(
            abs(q[1] - at) < 0.065 and q[0] in {p[0] for p in active} for q in H + S
        ):
            continue
        votes = Counter(
            p
            for m, es in events.items()
            if m in ("medium", "sound", "bp", "jit")
            for p in {int(e[0]) for e in es if e[1] < at + 0.1 and e[2] > at - 0.09}
        )
        candidates = {
            q
            for q, n in votes.items()
            if n >= 2 and any(harmonic(p[0], q) for p in active)
        }
        if not candidates:
            continue
        pre = energy[:, (t2 >= at - 0.09) & (t2 <= at - 0.025)]
        post = energy[:, (t2 >= at + 0.005) & (t2 <= at + 0.045)]
        if pre.shape[1] < 3 or post.shape[1] < 3:
            continue
        pre = np.median(pre, axis=1)
        post = np.mean(post, axis=1)
        gains = []
        for p in active:
            idx = abs(f2 - hz(p[0])) <= 12
            gains.append(post[idx].max() / (pre[idx].max() + 1e-9))
        gain = np.clip(np.median(gains), 0.4, 1.5)
        d = np.maximum(0, post - gain * pre)
        norm = np.linalg.norm(d) + 1e-8
        rank = {}
        for q in candidates:
            val = np.array(
                [
                    d[abs(f2 - hz(q) * k) <= max(9, hz(q) * k * 0.004)].max()
                    for k in range(1, 7)
                ]
            )
            rank[q] = float(np.sum(val / np.sqrt(np.arange(1, 7))) / norm)
        best = max(rank, key=rank.get)
        q = min(k for k, s in rank.items() if s >= 0.95 * rank[best])
        if rank[q] < 0.14:
            continue
        # Only short-event treatment: require a separated release (not just attack transient).
        releases = [
            k
            for k in negpeaks
            if at + 0.055 <= t[k] <= at + 0.25
            and neg[k] >= 0.10 * pos[i]
            and not any(abs(t[k] - t[j]) < 0.025 for j in peaks)
        ]
        if not releases:
            continue
        off = float(t[max(releases, key=lambda k: neg[k])])
        on = max(0, at - 0.010)
        repairs.append([q, on, off])
    # Replace a longer overlapping candidate only when two independent attacks and two releases of same pitch found.
    # Single repair only adds a missing note, never deletes a long held harmonic.
    result = [e.copy() for e in baseline]
    for q, n in Counter(e[0] for e in repairs).items():
        fixes = sorted([e for e in repairs if e[0] == q], key=lambda e: e[1])
        if n >= 2:
            result = [
                e
                for e in result
                if e[0] != q
                or not any(e[1] < b[2] + 0.07 and e[2] > b[1] - 0.07 for b in fixes)
            ]
        for b in fixes:
            if not any(e[0] == q and abs(e[1] - b[1]) <= 0.1 for e in result):
                result.append(b)
    result = sorted(result, key=lambda e: e[1])
    return result, repairs


def run(root):
    refs = json.loads((root / "refs.json").read_text())
    raw = {
        m: json.loads((root / f"{m}-events.json").read_text())
        for m in ("medium", "sound", "bp", "jit")
    }
    report = {}
    for r in refs:
        k = r["key"]
        e = {m: cut(v[k]) for m, v in raw.items()}
        e["consensus"] = fusion(e)
        e["attack_rescue"], rep = targeted(root / "blind" / f"{k}.wav", e)
        for m, v in e.items():
            report.setdefault(m, []).append(
                {
                    "source": r["source"],
                    **scores(r["ref"], v),
                    "prediction": v,
                    **({"repairs": rep} if m == "attack_rescue" else {}),
                }
            )
    out = {}
    for m, rows in report.items():
        total = {
            k: sum(r[k] for r in rows)
            for k in rows[0]
            if k not in ("source", "prediction", "repairs")
        }
        for k in ("on", "off"):
            total[k + "_f1"] = 2 * total[k] / max(1, total["pred"] + total["ref"])
        out[m] = {"summary": total, "rows": rows}
    return out


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
