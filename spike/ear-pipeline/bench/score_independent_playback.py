"""Score alphaTab playback events without changing the supplied score."""

import argparse
import json
from collections import Counter, defaultdict, deque
from pathlib import Path

from earpipe.services.notate.musicxml_read import notes_from_musicxml


def main():
    p = argparse.ArgumentParser()
    p.add_argument("xml_dir", type=Path)
    p.add_argument("events", type=Path)
    a = p.parse_args()
    rows = json.loads(a.events.read_text())
    for r in rows:
        notes, bpm = notes_from_musicxml(a.xml_dir / (r["key"] + "-consensus.musicxml"))
        division = r["division"]
        want = Counter(
            (
                n.midi,
                round(n.start_beats * division),
                round((n.start_beats + n.dur_beats) * division),
            )
            for n in notes
        )
        ons = defaultdict(deque)
        actual = Counter()
        unpaired = 0
        for typ, time, pitch, channel in r.pop("events"):
            if typ == "on":
                ons[channel, pitch].append(time)
            elif ons[channel, pitch]:
                actual[pitch, ons[channel, pitch].popleft(), time] += 1
            else:
                unpaired += 1
        unpaired += sum(map(len, ons.values()))
        r.update(
            expected=sum(want.values()),
            actual=sum(actual.values()),
            exact_events=sum((want & actual).values()),
            unpaired=unpaired,
            exact=want == actual and not unpaired and r["tempo"] == bpm,
        )
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
