"""Original diagnostics for exact staff event serialization (#164)."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import xml.etree.ElementTree as ET

import music21
import pytest
from lxml import etree

from earpipe.contracts import QuantizedNote
from earpipe.pipeline import main
from earpipe.services.notate.faithful_staff import write_faithful_musicxml
from earpipe.services.notate.musicxml_read import notes_from_musicxml
from earpipe.services.notate.score import to_score, write_musicxml


def n(start, duration, midi):
    return QuantizedNote(start, duration, midi, .9)


def signature(notes):
    return Counter((round(x.start_beats * 960), round(x.dur_beats * 960), x.midi)
                   for x in notes)


def assert_exact(notes, path):
    actual, bpm = notes_from_musicxml(path)
    assert bpm == 120
    assert signature(actual) == signature(notes)
    # Independent parser: rejoin ties separately for persistent voices.
    score = music21.converter.parse(str(path))
    actual = []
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
                actual.extend(n(float(el.offset), float(el.quarterLength), int(p.midi))
                              for p in el.pitches)
    assert signature(actual) == signature(notes)


def test_unequal_durations_and_small_gaps(tmp_path):
    notes = [n(0, 2, 60), n(0, .25, 64), n(1.5, .25, 67), n(2, .25, 71)]
    old = tmp_path / "legacy.xml"
    write_musicxml(to_score(notes, 120, beats_per_measure=4), old)
    assert signature(notes_from_musicxml(old)[0]) != signature(notes)
    new = write_faithful_musicxml(notes, tmp_path / "faithful.musicxml", bpm=120)
    assert_exact(notes, new)
    tab = tmp_path / "tab.musicxml"
    assert main(["render", "--from-musicxml", str(new), "--format", f"tabxml={tab}"]) == 0
    assert signature(notes_from_musicxml(tab)[0]) == signature(notes)


@pytest.mark.parametrize("meter", [3, 4])
def test_restrike_duplicate_pitch_and_triplet_bar_ties(tmp_path, meter):
    # Adjacent same-pitch dyads are distinct attacks even at touching endpoints.
    # Exact duplicate simultaneous pitches and overlapping same-pitch notes
    # require distinct voices, never deduplication.
    notes = [n(0, 2/3, 47), n(0, 2/3, 59), n(2/3, 2/3, 47),
             n(2/3, 2/3, 59), n(meter - 1/3, 7/3, 64),
             n(meter, .25, 64), n(meter, .25, 64),
             n(meter + 1/3, 1/3, 64)]
    path = write_faithful_musicxml(notes, tmp_path / "voices.musicxml", bpm=120,
                                   beats_per_measure=meter)
    assert_exact(notes, path)
    root = ET.parse(path).getroot()
    assert root.findall(".//time-modification")
    assert root.findall(".//tie[@type='start']")
    assert root.findall(".//tie[@type='stop']")


def test_verify_schema_and_display(tmp_path):
    import verovio

    path = write_faithful_musicxml(
        [n(0, 2, 55), n(0, .25, 64), n(.5, .25, 67), n(3.5, 1.5, 72)],
        tmp_path / "schema.musicxml", bpm=120)
    schema_dir = Path(__file__).parent / "schemas/musicxml40"

    class Resolver(etree.Resolver):
        def resolve(self, url, id, context):
            f = schema_dir / url.rsplit("/", 1)[-1]
            if f.is_file():
                return self.resolve_filename(str(f), context)

    parser = etree.XMLParser(no_network=True, resolve_entities=False)
    parser.resolvers.add(Resolver())
    schema = etree.XMLSchema(etree.parse(str(schema_dir / "musicxml.xsd"), parser))
    schema.assertValid(etree.parse(str(path), parser))
    tk = verovio.toolkit()
    assert tk.loadFile(str(path))
    assert tk.getPageCount() > 0
    assert 'class="note"' in tk.renderToSVG(1)


def test_preserve_leading_silence_and_fail_before_replace(tmp_path):
    notes = [n(8, .25, 64)]
    path = write_faithful_musicxml(notes, tmp_path / "lead.musicxml", bpm=120)
    assert_exact(notes, path)
    stored = path.read_bytes()
    with pytest.raises(ValueError):
        write_faithful_musicxml([n(0, 1/7, 64)], path, bpm=120)
    assert path.read_bytes() == stored


def test_cli_faithful_staff(simple_wav, tmp_path, capsys):
    import json

    wav, _, _ = simple_wav
    out = tmp_path / "staff.musicxml"
    assert main(["transcribe", str(wav), "-o", str(out), "--engine", "mono",
                 "--faithful-staff"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["staff_mode"] == "faithful"
    notes, _ = notes_from_musicxml(out)
    assert len(notes) == result["n_notes"]
