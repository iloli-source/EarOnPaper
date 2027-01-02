"""Research-only model disagreement and physical-veto comparison.

Input predictions are already inferred from blind diagnostic WAVs; reference
notes are used only for scoring. All diagnostic recordings were viewed in
prior tests, so this is exploratory, not an independent holdout claim.
No external music or third-party weights included.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pretty_midi
import soundfile as sf
from bench_four_model_fusion import MODELS, fusion
from bench_harmonica_comparison import cut, scores
from bench_techs_holdout_events import matches, playable

SUBSETS = ("techs-continuous", "techs-fusion-fresh")
TOL = 0.10000001


def agree(a, b):
    return a[0] == b[0] and abs(a[1] - b[1]) <= TOL


def conflict(a, others):
    # A new event should not create spurious same-pitch reattacks or overlap.
    return any(
        a[0] == b[0] and (agree(a, b) or a[1] < b[2] and b[1] < a[2]) for b in others
    )


def add_events(base, candidates, require_feasible=False):
    out = [e[:] for e in base]
    accepted = 0
    for e in sorted(candidates, key=lambda x: (x[1], x[0], x[2])):
        if conflict(e, out):
            continue
        new = sorted([*out, list(e)], key=lambda x: (x[1], x[0]))
        if require_feasible and playable(new) is None:
            continue
        out = new
        accepted += 1
    return out, accepted


def has_independent_transient(audio, sr, event):
    """Conservative, fixed dual-sided harmonic-envelope evidence for review.

    30 ms Hann projections at the first five harmonics, 10 ms spacing;
    require >=3 dB rise AND >=3 dB release in at least two harmonics.
    Do not use a right-censored candidate whose post-context is unavailable.
    This is not proof of a source identity when harmonics overlap.
    """
    pitch, on, off = event
    if on < 0.075 or off + 0.075 > len(audio) / sr:
        return False
    width = max(3, round(0.030 * sr))
    window = np.hanning(width)
    t = (np.arange(width) - width / 2) / sr
    f0 = 440.0 * 2.0 ** ((pitch - 69.0) / 12.0)
    freqs = f0 * np.arange(1, 6)
    kernel = np.exp(-2j * np.pi * freqs[:, None] * t[None, :]) * window

    def energy(centres):
        frames = []
        for c in centres:
            mid = round(c * sr)
            left = mid - width // 2
            frames.append(audio[left : left + width])
        amp = np.abs(kernel @ np.stack(frames).T) ** 2
        return np.median(amp, axis=1)

    before = energy(np.arange(on - 0.06, on - 0.029, 0.01))
    during = energy(np.linspace(on + 0.015, off - 0.015, 3))
    after = energy(np.arange(off + 0.03, off + 0.061, 0.01))
    eps = 1e-12
    rise = 10 * np.log10((during + eps) / (before + eps))
    fall = 10 * np.log10((during + eps) / (after + eps))
    return bool(np.count_nonzero((rise >= 3.0) & (fall >= 3.0)) >= 2)


def source_events(path):
    midi = pretty_midi.PrettyMIDI(str(path))
    return cut(
        [
            [int(n.pitch), float(n.start), min(40.0, float(n.end))]
            for i in midi.instruments
            if not i.is_drum
            for n in i.notes
            if n.start < 40.0
        ]
    )


def raw_refs(root, ref):
    annotations = json.loads((root / (ref["source"] + ".jams")).read_text())[
        "annotations"
    ]
    truth = []
    for a in annotations:
        for n in a["data"]:
            on = float(n["time"])
            dur = float(n["duration"])
            pitch = int(n["value"])
            if 0 <= on < 40 and 40 <= pitch <= 88 and dur >= 0.05:
                truth.append([pitch, on, on + dur])
    return truth


def run(base, tsumugi_dir, guitarml_file):
    guitar = json.loads(guitarml_file.read_text())
    output = {}
    for subset in SUBSETS:
        root = base / subset
        references = json.loads((root / "refs.json").read_text())
        previous = {
            m: json.loads((root / (m + "-events.json")).read_text()) for m in MODELS
        }
        modes = {}
        for r in references:
            k = r["key"]
            t = source_events(tsumugi_dir / subset / (k + ".mid"))
            old = fusion({m: cut(v[k]) for m, v in previous.items()})
            g = cut(guitar[subset + "-" + k]["event2"])
            # Freeze simple hypotheses before evaluating; no one-to-one truth
            # matching when creating candidates. No threshold optimization.
            orphan_c = [e for e in old if not conflict(e, t)]
            corroborated = [e for e in orphan_c if any(agree(e, x) for x in g)]
            short_review = [
                e
                for e in g
                if 0.05 <= e[2] - e[1] < 0.20
                and not conflict(e, t)
                and not conflict(e, old)
            ]
            audio, sr = sf.read(root / "blind" / (k + ".wav"), always_2d=True)
            audio = audio.mean(axis=1)
            acoustic_review = [
                e for e in short_review if has_independent_transient(audio, sr, e)
            ]
            acoustic, f = add_events(t, acoustic_review, True)
            union, a = add_events(t, orphan_c)
            strict, b = add_events(t, orphan_c, True)
            corroborated_strict, c = add_events(t, corroborated, True)
            direct_short, d = add_events(t, short_review, True)
            combined, e = add_events(corroborated_strict, short_review, True)
            truth = raw_refs(root, r)
            short = {i for i, x in enumerate(truth) if x[2] - x[1] < 0.20}
            for mode, p, adds in [
                ("old_consensus", old, 0),
                ("tsumugi", t, 0),
                ("tsumugi_orphan_consensus", union, a),
                ("tsumugi_orphan_consensus_physical", strict, b),
                ("tsumugi_corroborated_consensus_physical", corroborated_strict, c),
                ("tsumugi_guitarml_short_review_physical", direct_short, d),
                ("tsumugi_both_physical", combined, c + e),
                ("tsumugi_acoustic_short_physical", acoustic, f),
            ]:
                s = scores(r["ref"], p)
                onset = matches(truth, p)
                offset = matches(truth, p, True)
                s.update(
                    full_duration_ref=len(truth),
                    full_duration_tp=len(onset),
                    true_short=len(short),
                    true_short_on=len(short & set(onset.values())),
                    true_short_off=len(short & set(offset.values())),
                    added=adds,
                )
                modes.setdefault(mode, []).append(s)
        output[subset] = {}
        for mode, rows in modes.items():
            agg = {k: sum(r[k] for r in rows) for k in rows[0]}
            agg.update(
                n=len(rows),
                onset_f1=2 * agg["on"] / max(1, agg["ref"] + agg["pred"]),
                offset_f1=2 * agg["off"] / max(1, agg["ref"] + agg["pred"]),
                full_duration_onset_f1=2
                * agg["full_duration_tp"]
                / max(1, agg["full_duration_ref"] + agg["pred"]),
                fp=agg["pred"] - agg["on"],
                fn=agg["ref"] - agg["on"],
            )
            output[subset][mode] = agg
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--base", type=Path, required=True)
    cli.add_argument("--tsumugi-dir", type=Path, required=True)
    cli.add_argument("--guitarml-events", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    result = run(a.base, a.tsumugi_dir, a.guitarml_events)
    a.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
