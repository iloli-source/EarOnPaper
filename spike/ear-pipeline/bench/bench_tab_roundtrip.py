"""Round-trip audit on existing basic diagnostic chord recordings, not songs."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_four_model_fusion import MODELS, fusion
from bench_harmonica_comparison import cut

from earpipe.contracts import QuantizedNote
from earpipe.services.notate.musicxml_read import notes_from_musicxml
from earpipe.services.notate.tab_musicxml import write_tab_musicxml
from earpipe.services.notate.tab_playability import UnplayableTabError

SR = 16000
BPM = 120


def quantize(events):
    out = []
    for p, on, off in events:
        a = round(on * 32) / 16
        b = max(a + 1 / 16, round(off * 32) / 16)
        out.append(QuantizedNote(a, b - a, p, 1.0, on, off))
    return out


def signature(notes):
    return Counter(
        (n.midi, round(n.start_beats, 6), round(n.dur_beats, 6)) for n in notes
    )


def events(notes):
    return [
        (n.midi, n.start_beats / 2, (n.start_beats + n.dur_beats) / 2) for n in notes
    ]


def pitch_time(events_, length):
    # 10ms pitch occupancy; avoids declaring a short miss harmless.
    grid = np.zeros((49, round(length * 100)), dtype=bool)
    for p, a, b in events_:
        grid[p - 40, max(0, round(a * 100)) : max(0, round(b * 100))] = True
    return grid


def metrics(ref, pred, length):
    r, p = pitch_time(ref, length), pitch_time(pred, length)
    adjacency = [
        [
            j
            for j, b in sorted(enumerate(pred), key=lambda x: abs(x[1][1] - a[1]))
            if a[0] == b[0] and abs(a[1] - b[1]) <= 0.05
        ]
        for a in ref
    ]
    pairs = {}

    def augment(i, seen):
        for j in adjacency[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in pairs or augment(pairs[j], seen):
                pairs[j] = i
                return True
        return False

    for i in range(len(ref)):
        augment(i, set())
    short = {i for i, e in enumerate(ref) if e[2] - e[1] < 0.2}
    return {
        "ref": len(ref),
        "pred": len(pred),
        "tp50": len(pairs),
        "short": len(short),
        "short_tp50": len(short & set(pairs.values())),
        "intersection": int((r & p).sum()),
        "union": int((r | p).sum()),
    }


def synth(notes, length):
    """Same diagnostic sine renderer for reference and read-back, not guitar timbre."""
    y = np.zeros(round(SR * length), dtype=np.float64)
    for p, a, b in sorted(events(notes)):
        start = max(0, round(a * SR))
        end = min(len(y), round(b * SR))
        if end <= start:
            continue
        t = np.arange(end - start) / SR
        env = np.minimum(
            1, np.minimum((t + 1 / SR) / 0.005, (t[-1] - t + 1 / SR) / 0.005)
        )
        y[start:end] += 0.12 * env * np.sin(2 * np.pi * 440 * 2 ** ((p - 69) / 12) * t)
    return y


def run(root, out):
    out.mkdir(parents=True, exist_ok=True)
    predictions = {
        m: json.loads((root / f"{m}-events.json").read_text()) for m in MODELS
    }
    rows = []
    for row in json.loads((root / "refs.json").read_text()):
        key = row["key"]
        truth = cut(row["ref"])
        pred = fusion({m: cut(p[key]) for m, p in predictions.items()})
        audio_path = root / "blind" / f"{key}.wav"
        info = sf.info(audio_path)
        length = info.duration
        results = {
            "source": row["source"],
            "duration": length,
            "raw": metrics(truth, pred, length),
        }
        ref_render = synth(quantize(truth), length)
        for label, raw in (("oracle", truth), ("consensus", pred)):
            notes = quantize(raw)
            path = out / f"{key}-{label}.musicxml"
            result = {"input": metrics(truth, events(notes), length)}
            try:
                write_tab_musicxml(notes, path, bpm=BPM, title="Diagnostic exercise")
                back, bpm = notes_from_musicxml(path)
                y = synth(back, length)
                x = synth(notes, length)
                sf.write(out / f"{key}-{label}-readback.wav", y, SR, subtype="FLOAT")
                result.update(
                    exported=True,
                    exact=signature(notes) == signature(back) and bpm == BPM,
                    render_exact=bool(np.array_equal(x, y))
                    if signature(notes) == signature(back)
                    else False,
                    re_render_max_difference=float(np.max(np.abs(x - y))),
                    output=metrics(truth, events(back), length),
                    reference_render_rmse=float(
                        np.sqrt(np.mean((ref_render - y) ** 2))
                    ),
                )
            except (UnplayableTabError, ValueError) as exc:
                result.update(exported=False, error=str(exc))
            results[label] = result
        rows.append(results)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.root, args.out)
    (args.out / "results.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
