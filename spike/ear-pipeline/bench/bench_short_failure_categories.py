"""Research-only diagnostic: distinguish emitted short-note candidate failures.

This examines frozen event outputs, not hidden neural activations. Ground truth
is used only for retrospective scoring; no model parameters or thresholds change.
Reports counts only, not source recordings or note sequences.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from bench_four_model_fusion import MODELS, fusion
from bench_harmonica_comparison import cut
from bench_techs_holdout_events import matches
from bench_tsumugi_guitarml_fusion import SUBSETS, conflict, raw_refs, source_events


def category(ref_index, truth, t, old, guitar, model_events, t_on, t_off):
    """Mutually exclusive categories; only emitted predictions are observable."""
    if ref_index in t_off.values():
        return "base_onset_and_offset"
    if ref_index in t_on.values():
        return "base_onset_wrong_offset"

    # Match one-to-one across the complete annotated clip rather than credit
    # multiple short truths for a single nearby repeated-pitch prediction.
    def matching_event(events):
        return next(
            (events[j] for j, i in matches(truth, events).items() if i == ref_index),
            None,
        )

    candidate = matching_event(guitar)
    if candidate is not None and 0.05 <= candidate[2] - candidate[1] < 0.20:
        if conflict(candidate, t) or conflict(candidate, old):
            return "short_candidate_conflicts"
        return "short_candidate_available"
    if candidate is not None or any(
        matching_event(events) is not None for events in model_events.values()
    ):
        return "other_emitted_candidate"
    return "no_other_emitted_onset"


def audit(base, tsumugi_dir, guitarml_file):
    guitar = json.loads(guitarml_file.read_text())
    out = {}
    for subset in SUBSETS:
        root = base / subset
        refs = json.loads((root / "refs.json").read_text())
        previous = {
            m: json.loads((root / (m + "-events.json")).read_text()) for m in MODELS
        }
        counts = Counter()
        for r in refs:
            k = r["key"]
            t = source_events(tsumugi_dir / subset / (k + ".mid"))
            model_events = {m: cut(v[k]) for m, v in previous.items()}
            old = fusion(model_events)
            g = cut(guitar[subset + "-" + k]["event2"])
            truth = raw_refs(root, r)
            t_on, t_off = matches(truth, t), matches(truth, t, True)
            for i, event in enumerate(truth):
                if event[2] - event[1] < 0.20:
                    counts[
                        category(i, truth, t, old, g, model_events, t_on, t_off)
                    ] += 1
        out[subset] = {"true_short": sum(counts.values()), "categories": dict(counts)}
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--base", type=Path, required=True)
    cli.add_argument("--tsumugi-dir", type=Path, required=True)
    cli.add_argument("--guitarml-events", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    result = audit(a.base, a.tsumugi_dir, a.guitarml_events)
    a.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
