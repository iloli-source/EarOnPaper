import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import pytest
import verovio
from lxml import etree

from earpipe.contracts import QuantizedNote
from earpipe.services.notate.musicxml_read import notes_from_musicxml
from earpipe.services.notate.tab_musicxml import write_tab_musicxml
from earpipe.services.notate.tab_playability import UnplayableTabError


def q(m, s, d):
    return QuantizedNote(s, d, m, 0.9)


@pytest.mark.parametrize(
    "notes",
    [
        [q(48, 0, 1), q(52, 1, 1), q(55, 2, 2)],
        [q(48, 0, 3), q(52, 0, 1), q(55, 1, 1)],
        [q(48, 3, 2), q(55, 4, 1)],
        [q(48, 0, 0.5), q(52, 2, 1)],
        [q(48, 0, 1), q(52, 0, 2), q(55, 0, 4)],
        [q(48, 0, 1 / 3), q(52, 1 / 3, 2 / 3), q(55, 1, 1.5)],
    ],
)
def test_musicxml_roundtrip_preserves_pitches_and_durations(tmp_path, notes):
    path = write_tab_musicxml(notes, tmp_path / "tab.musicxml")
    back, bpm = notes_from_musicxml(path)
    signature = lambda ns: Counter(
        (n.midi, round(n.start_beats, 6), round(n.dur_beats, 6)) for n in ns
    )
    assert signature(back) == signature(notes)
    assert bpm == 120
    root = ET.parse(path)
    assert root.findtext(".//clef/sign") == "TAB"
    assert [x.findtext("tuning-step") for x in root.findall(".//staff-tuning")] == [
        "E",
        "A",
        "D",
        "G",
        "B",
        "E",
    ]
    assert [x.get("line") for x in root.findall(".//staff-tuning")] == list(
        map(str, range(1, 7))
    )


def test_musicxml_xsd_and_verovio_tab_render(tmp_path):
    path = write_tab_musicxml(
        [q(40, 0, 2), q(64, 0, 1), q(65, 1, 1)], tmp_path / "tab.musicxml"
    )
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
    toolkit = verovio.toolkit()
    assert toolkit.loadFile(str(path))
    assert toolkit.getPageCount() > 0
    assert 'class="tabGrp"' in toolkit.renderToSVG(1)
    doc = ET.parse(path)
    pairs = {
        (
            n.findtext("pitch/step"),
            n.findtext("pitch/octave"),
            n.findtext("notations/technical/string"),
            n.findtext("notations/technical/fret"),
        )
        for n in doc.findall(".//note")
        if n.find("pitch") is not None
    }
    assert ("E", "2", "6", "0") in pairs
    assert ("E", "4", "1", "0") in pairs


def test_invalid_input_leaves_old_file_untouched(tmp_path):
    target = tmp_path / "tab.musicxml"
    target.write_text("old")
    with pytest.raises(UnplayableTabError):
        write_tab_musicxml([q(30, 0, 1)], target)
    assert target.read_text() == "old"
    assert list(tmp_path.iterdir()) == [target]


def test_pipeline_note_to_tabxml(simple_wav, tmp_path, capsys):
    import json

    from earpipe.pipeline import main

    wav, _, _ = simple_wav
    staff = tmp_path / "staff.musicxml"
    path = tmp_path / "tab.musicxml"
    rc = main(
        [
            "transcribe",
            str(wav),
            "-o",
            str(staff),
            "--engine",
            "mono",
            "--format",
            f"tabxml={path}",
        ]
    )
    assert rc == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["formats"][0]["key"] == "tabxml"
    assert path.is_file()
    assert len(notes_from_musicxml(path)[0]) == summary["n_notes"]


def test_dispatch_respects_explicit_meter(tmp_path):
    from earpipe.services.notate.dispatch import DispatchContext, dispatch_format

    path = tmp_path / "three.musicxml"
    notes = [q(48, 0, 1), q(52, 1, 1), q(55, 2, 1)]
    dispatch_format(
        "tabxml", DispatchContext(notes, 120, "test", time_signature="3/4"), path
    )
    assert ET.parse(path).findtext(".//time/beats") == "3"
    with pytest.raises(ValueError, match="四分音符"):
        dispatch_format(
            "tabxml",
            DispatchContext(notes, 120, "test", time_signature="6/8"),
            tmp_path / "six.musicxml",
        )


def test_multi_measure_interleaved_ties_and_empty_strings(tmp_path):
    # Long simultaneous notes, unequal releases, short retrigger and gap;
    # two voices interleave across measures. This is a diagnostic exercise.
    notes = [
        q(40, 0.0625, 7.5625),
        q(64, 0.125, 6.125),
        q(59, 8.125, 7.0),
        q(52, 8.25, 5.125),
        q(64, 16.125, 0.125),
        q(64, 17.0, 6.625),
        q(40, 16.0, 7.5),
    ]
    path = write_tab_musicxml(notes, tmp_path / "long.musicxml")
    back, bpm = notes_from_musicxml(path)
    sig = lambda ns: Counter(
        (n.midi, round(n.start_beats, 6), round(n.dur_beats, 6)) for n in ns
    )
    assert sig(back) == sig(notes)
    assert bpm == 120
