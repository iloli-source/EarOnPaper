"""Original basic diagnostic notes; no external composition."""
from collections import Counter

import mido
import pretty_midi
import pytest

from earpipe.contracts import QuantizedNote
from earpipe.pipeline import main
from earpipe.services.notate.faithful_midi import write_faithful_grid_midi
from earpipe.services.notate.faithful_staff import write_faithful_musicxml
from earpipe.services.notate.musicxml_read import notes_from_musicxml
from earpipe.services.notate.score import to_score, write_musicxml


def n(start, dur, pitch):
    return QuantizedNote(start, dur, pitch, 1.0)


def expected(notes):
    return Counter((x.midi, round(x.start_beats*960),
                    round((x.start_beats+x.dur_beats)*960)) for x in notes)


def actual(path):
    pm = pretty_midi.PrettyMIDI(str(path))
    assert pm.resolution == 960
    return Counter((x.pitch, pm.time_to_tick(x.start), pm.time_to_tick(x.end))
                   for inst in pm.instruments if not inst.is_drum for x in inst.notes)


def overlapping():
    return [n(0, 2, 60), n(.5, .5, 60), n(1, .5, 60),
            n(0, 1/3, 67), n(0, 1/3, 67), n(2, .25, 60)]


def test_overlap_legacy_channel_ambiguous_and_faithful_exact(tmp_path):
    notes = overlapping()
    old = tmp_path / "ambiguous.mid"
    mf = mido.MidiFile(ticks_per_beat=960)
    track = mf.add_track()
    prev = 0
    for tick, on, pitch in sorted(
        e for p, a, b in expected(notes).elements() for e in ((a, 1, p), (b, 0, p))
    ):
        track.append(mido.Message("note_on" if on else "note_off", note=pitch,
                                  velocity=90 if on else 0, time=tick-prev))
        prev = tick
    mf.save(old)
    assert actual(old) != expected(notes)
    out = write_faithful_grid_midi(notes, tmp_path / "exact.mid", bpm=105)
    assert actual(out) == expected(notes)
    channels = {m.channel for tr in mido.MidiFile(out).tracks for m in tr if m.type == "note_on"}
    assert 9 not in channels and len(channels) >= 2


def test_over_capacity_keeps_previous_file(tmp_path):
    p = tmp_path / "exact.mid"
    write_faithful_grid_midi([n(0, 1, 60)], p, bpm=120)
    before = p.read_bytes()
    with pytest.raises(ValueError, match="15 overlapping"):
        write_faithful_grid_midi([n(0, 1, 60)] * 16, p, bpm=120)
    assert p.read_bytes() == before


def test_render_faithful_grid_only_from_faithful_staff(tmp_path):
    notes = overlapping()
    a = write_faithful_musicxml(notes, tmp_path / "faithful.musicxml", bpm=105)
    out = tmp_path / "from_xml.mid"
    assert main(["render", "--from-musicxml", str(a), "--faithful-midi", str(out)]) == 0
    assert actual(out) == expected(notes)
    b = tmp_path / "legacy.musicxml"
    write_musicxml(to_score(notes, 105, beats_per_measure=4), b)
    with pytest.raises(ValueError, match="requires faithful staff"):
        main(["render", "--from-musicxml", str(b), "--faithful-midi", str(out)])
    assert actual(out) == expected(notes)


def test_actual_transcribe_faithful_grid_midi(simple_wav, tmp_path):
    wav, _, _ = simple_wav
    staff, mid = tmp_path / "staff.musicxml", tmp_path / "score.mid"
    assert main(["transcribe", str(wav), "-o", str(staff), "--engine", "mono",
                 "--faithful-staff", "--timing", "grid", "--midi", str(mid)]) == 0
    notes, _ = notes_from_musicxml(staff)
    assert actual(mid) == expected(notes)
