"""Regression tests using isolated notes and basic diagnostic exercises."""

from collections import Counter

import pytest

from earpipe.contracts import QuantizedNote
from earpipe.services.notate.guitarpro_exact import (
    read_gp5_events,
    write_guitarpro_exact,
)
from earpipe.services.notate.tab import assign_frets_playable
from earpipe.services.notate.tab_playability import UnplayableTabError

pytest.importorskip("guitarpro")


def q(p, a, d):
    return QuantizedNote(a, d, p, 0.9)


@pytest.mark.parametrize(
    "notes",
    [
        [q(48, 0, 1), q(52, 1, 1), q(55, 2, 2)],
        [q(48, 0, 3), q(52, 0, 1), q(55, 1, 1)],
        [q(48, 3, 2), q(55, 4, 1)],
        [q(48, 0, 0.5), q(52, 2, 1)],
        [q(48, 0, 1), q(52, 0, 2), q(55, 0, 4)],
        [
            q(40, 0.0625, 7.5625),
            q(64, 0.125, 6.125),
            q(59, 8.125, 7.0),
            q(52, 8.25, 5.125),
        ],
        [q(48, 0, 1 / 3), q(52, 1 / 3, 2 / 3), q(55, 1, 1.5)],
        [q(64, 0, 2), q(64, 1, 1)],
    ],
)
def test_exact_roundtrip(tmp_path, notes):
    p = write_guitarpro_exact(notes, tmp_path / "test.gp5", bpm=100)
    got, bpm = read_gp5_events(p)
    tabs = assign_frets_playable(notes, bpm=100)
    expected = Counter(
        (
            n.midi,
            round(n.start_beats * 960),
            round(n.dur_beats * 960),
            6 - t.string_index,
            t.fret,
            t.finger or -1,
        )
        for n, t in zip(notes, tabs, strict=True)
    )
    assert got == expected
    assert bpm == 100


def test_reject_impossible_and_preserve_existing(tmp_path):
    p = tmp_path / "test.gp5"
    p.write_bytes(b"keep")
    with pytest.raises(UnplayableTabError):
        write_guitarpro_exact([q(40, 0, 2), q(40, 1, 1)], p)
    assert p.read_bytes() == b"keep"


def test_no_silent_bpm_rounding(tmp_path):
    with pytest.raises(ValueError, match="integer BPM"):
        write_guitarpro_exact([q(40, 0, 1)], tmp_path / "test.gp5", bpm=121.5)
