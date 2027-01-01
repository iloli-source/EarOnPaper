"""Fixed symbolic exercise comparison of the optional release-aware shift cost.

This is an ergonomic-proxy benchmark, not a recording or human playability
assessment. It deliberately does not use a protected composition.
"""
import json
from collections import Counter
from random import Random

from earpipe.contracts import QuantizedNote
from earpipe.services.notate.tab_playability import UnplayableTabError, solve_playable


def run():
    rng = Random(20270102)
    totals = Counter()
    for _ in range(80):
        bpm = rng.choice([60, 120, 180])
        notes = [QuantizedNote(j, rng.choice([.25, .5, 1.]),
                               rng.randrange(40, 84), .9) for j in range(8)]
        results = []
        for release_aware in (False, True):
            try:
                result = solve_playable(notes, bpm=bpm, release_aware=release_aware)
            except UnplayableTabError:
                results.append(None)
                continue
            shifts, weighted = 0, 0.0
            for j, (a, b) in enumerate(zip(result, result[1:])):
                movement = abs(a.position - b.position)
                free_beats = (notes[j + 1].start_beats - notes[j].start_beats
                              - (notes[j].dur_beats if a.fret else 0))
                shifts += movement
                weighted += movement * (1 + .2 / max(.12, free_beats * 60 / bpm))
            results.append((weighted, shifts, sum(a.fret for a in result)))
        old, new = results
        if old is None or new is None:
            totals.update({"fail_old": old is None, "fail_new": new is None})
            continue
        totals["n"] += 1
        totals["better"] += new[0] < old[0] - 1e-8
        totals["worse"] += new[0] > old[0] + 1e-8
        totals["equal"] += abs(new[0] - old[0]) <= 1e-8
        for j, key in enumerate(("tight", "shifts", "frets")):
            totals[key + "_old"] += old[j]
            totals[key + "_new"] += new[j]
    return dict(totals)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
