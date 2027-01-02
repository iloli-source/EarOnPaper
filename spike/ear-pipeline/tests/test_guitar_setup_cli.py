from collections import Counter
import xml.etree.ElementTree as ET
import pytest
from earpipe.contracts import QuantizedNote
from earpipe.pipeline import main
from earpipe.services.notate.faithful_staff import write_faithful_musicxml
from earpipe.services.notate.musicxml_read import notes_from_musicxml

def sig(notes):
    return Counter((n.midi, round(n.start_beats, 6), round(n.dur_beats, 6)) for n in notes)

def test_render_explicit_drop_d_and_capo(tmp_path):
    source, dest = tmp_path / "原譜 練習.musicxml", tmp_path / "TAB 出力.musicxml"
    notes = [QuantizedNote(0, 1, 40, .9), QuantizedNote(0, 1, 66, .9)]
    write_faithful_musicxml(notes, source, bpm=120)
    assert main(["render", "--from-musicxml", str(source), "--format", f"tabxml={dest}",
                 "--guitar-tuning", "38,45,50,55,59,64", "--guitar-capo", "2",
                 "--guitar-max-fret", "22"]) == 0
    root = ET.parse(dest)
    assert root.findtext(".//staff-details/capo") == "2"
    assert root.findtext(".//staff-tuning[@line='1']/tuning-step") == "D"
    assert sig(notes_from_musicxml(dest)[0]) == sig(notes)

@pytest.mark.parametrize("args", [
    ["--guitar-capo", "-1"], ["--guitar-tuning", "38,45"], ["--guitar-max-fret", "25"],
])
def test_bad_setup_fails_before_write(tmp_path, args):
    dest = tmp_path / "out.musicxml"
    with pytest.raises(ValueError, match="ギター設定"):
        main(["render", "--from-musicxml", str(tmp_path / "absent.musicxml"),
              "--format", f"tabxml={dest}", *args])
    assert not dest.exists()

def test_non_tab_format_rejects_explicit_setup(tmp_path):
    with pytest.raises(ValueError, match="厳密TAB MusicXML専用"):
        main(["render", "--from-musicxml", str(tmp_path / "absent.musicxml"),
              "--guitar-capo", "2", "--format", f"gp5={tmp_path / 'out.gp5'}"])

def test_transcribe_flags_reach_pipeline(monkeypatch, tmp_path):
    from earpipe import pipeline
    captured = {}
    def fake(*a, **kw):
        captured.update(kw)
        return {}
    monkeypatch.setattr(pipeline, "transcribe_file", fake)
    assert main(["transcribe", str(tmp_path / "in.wav"), "--format", "tabxml",
                 "--guitar-capo", "3", "--guitar-max-fret", "22",
                 "--guitar-tuning", "38,45,50,55,59,64"]) == 0
    setup = captured["guitar_setup"]
    assert setup.capo == 3 and setup.max_fret == 22 and setup.tuning[0] == 38
