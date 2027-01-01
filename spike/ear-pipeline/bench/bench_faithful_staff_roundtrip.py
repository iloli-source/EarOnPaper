"""Compare an explicitly authorized frozen quantized JSON fixture to XML.

Does not fetch audio or persist note content in the report. Supply a local
rights-approved fixture, with JSON array of QuantizedNote fields.
"""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import tempfile

import music21

from earpipe.contracts import QuantizedNote
from earpipe.services.notate.faithful_staff import write_faithful_musicxml
from earpipe.services.notate.musicxml_read import notes_from_musicxml


def signature(notes):
    return Counter((round(n.start_beats * 960), round(n.dur_beats * 960), n.midi)
                   for n in notes)


def independent_music21(path):
    notes = []
    score = music21.converter.parse(str(path))
    for part in score.parts:
        voices = {}
        for measure in part.getElementsByClass(music21.stream.Measure):
            for voice in measure.voices or [measure]:
                key = voice.id if voice is not measure else "single"
                st = voices.setdefault(key, music21.stream.Stream())
                for note in voice.notes:
                    st.insert(float(part.offset + measure.offset + note.offset), deepcopy(note))
        for st in voices.values():
            for el in st.stripTies().flatten().notes:
                notes.extend(QuantizedNote(float(el.offset), float(el.quarterLength),
                                           int(p.midi), 1.0) for p in el.pitches)
    return notes


def compare(expected, actual):
    a, b = signature(expected), signature(actual)
    return {"input": len(expected), "readback": len(actual),
            "missing": sum((a-b).values()), "extra": sum((b-a).values())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("frozen_json", type=Path)
    ap.add_argument("--bpm", type=float, required=True)
    ap.add_argument("--meter", type=int, default=4)
    args = ap.parse_args()
    expected = [QuantizedNote(**x) for x in json.loads(args.frozen_json.read_text())]
    with tempfile.TemporaryDirectory(prefix="faithful-audit-") as temp:
        out = write_faithful_musicxml(expected, Path(temp) / "audit.musicxml",
                                      bpm=args.bpm, beats_per_measure=args.meter)
        actual, tempo = notes_from_musicxml(out)
        report = {"product_visible_xml": compare(expected, actual), "tempo": tempo,
                  "independent_music21": compare(expected, independent_music21(out))}
        print(json.dumps(report, indent=2))
        return int(any(r["missing"] or r["extra"] for r in
                       (report["product_visible_xml"], report["independent_music21"])))


if __name__ == "__main__":
    raise SystemExit(main())
