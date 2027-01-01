"""Physical constraints and no silent changes in strict TAB (#154).

The note material below consists of isolated pitches/chords and original
technical exercises. No external music is needed.
"""
from itertools import combinations
from pathlib import Path

import pytest

from earpipe.contracts import QuantizedNote
from earpipe.services.notate.tab import (
    TUNING_GUITAR, assign_frets, assign_frets_playable, write_tab_pdf,
)
from earpipe.services.notate.tab_playability import UnplayableTabError


def note(start, duration, midi):
    return QuantizedNote(start, duration, midi, 0.9)


def assert_feasible(notes, tabs):
    assert len(notes) == len(tabs)
    # Match each input event without relying on output ordering.
    assert sorted((n.start_beats, n.dur_beats, n.midi) for n in notes) == sorted(
        (t.start_beats, t.dur_beats, TUNING_GUITAR[t.string_index] + t.fret)
        for t in tabs
    )
    assert all(t.octave_shift == 0 for t in tabs)
    for beat in sorted({t.start_beats for t in tabs}):
        active = [t for t in tabs if t.start_beats <= beat <
                  t.start_beats + t.dur_beats - 1e-6]
        assert len({t.string_index for t in active}) == len(active)
        fretted = [t for t in active if t.fret]
        assert all(t.finger == 0 for t in active if not t.fret)
        assert all(1 <= t.finger <= 4 for t in fretted)
        assert len({t.finger for t in fretted}) <= 4
        if fretted:
            assert max(t.fret for t in fretted) - min(t.fret for t in fretted) <= 3
        for a, b in combinations(fretted, 2):
            if a.finger == b.finger:
                assert a.fret == b.fret
                low, high = sorted((a.string_index, b.string_index))
                assert all(t.fret >= a.fret for t in active
                           if low <= t.string_index <= high)
            if a.fret < b.fret:
                assert a.finger < b.finger
            elif b.fret < a.fret:
                assert b.finger < a.finger


def test_sustained_string_requires_distinct_string():
    # E4 first rings for two beats; second E4 starts at beat 1.
    # Legacy algorithm assigns both to the same open string.
    notes = [note(0, 2, 64), note(1, 1, 64)]
    old = assign_frets(notes)
    assert old[0].string_index == old[1].string_index
    tabs = assign_frets_playable(notes)
    assert_feasible(notes, tabs)
    assert tabs[0].string_index != tabs[1].string_index


def test_released_string_can_be_reused():
    notes = [note(0, 1, 40), note(1, 1, 40)]
    tabs = assign_frets_playable(notes)
    assert_feasible(notes, tabs)
    assert tabs[0].string_index == tabs[1].string_index == 0


def test_impossible_sustained_same_low_e_rejected():
    notes = [note(0, 2, 40), note(1, 1, 40)]
    with pytest.raises(UnplayableTabError, match="beat 1"):
        assign_frets_playable(notes)


def test_out_of_range_fails_not_folds():
    notes = [note(0, 1, 28)]
    with pytest.raises(UnplayableTabError, match="outside"):
        assign_frets_playable(notes)


def test_seven_notes_fail_not_drop():
    notes = [note(0, 1, pitch) for pitch in (40, 45, 50, 55, 59, 64, 67)]
    with pytest.raises(UnplayableTabError, match="beat 0"):
        assign_frets_playable(notes)


def test_five_distinct_fretted_notes_without_open_strings_rejected():
    # Distinct frets on separate strings cannot all be played with four fingers.
    # Here the forced low/high notes also exceed the four-fret hand window.
    notes = [note(0, 1, pitch) for pitch in (41, 47, 53, 58, 63, 83)]
    assert len(assign_frets(notes)) > 0  # unsafe legacy fallback yields something
    with pytest.raises(UnplayableTabError):
        assign_frets_playable(notes)


def test_barre_shape_fits_four_fingers():
    # Ordinary isolated F chord. Six sounding strings, with legal barre.
    notes = [note(0, 1, m) for m in (41, 48, 53, 57, 60, 65)]
    tabs = assign_frets_playable(notes)
    assert_feasible(notes, tabs)
    assert all(t.fret > 0 for t in tabs)
    assert len({t.finger for t in tabs}) <= 4


def test_sustained_fretted_finger_and_open_string():
    notes = [note(0, 3, 41), note(0, 1, 64),
             note(1, 1, 48), note(2, 1, 53)]
    tabs = assign_frets_playable(notes)
    assert_feasible(notes, tabs)


def test_deterministic_low_movement():
    notes = [note(i * 0.5, 0.5, p)
             for i, p in enumerate((69, 73, 76) * 4)]
    first = assign_frets_playable(notes)
    assert first == assign_frets_playable(notes)
    assert_feasible(notes, first)
    frets = [t.fret for t in first if t.fret > 0]
    assert max(frets) - min(frets) <= 4


def test_strict_renderer_verifies_valid_pdf(tmp_path: Path):
    import pypdf
    notes = [note(0, 2, 64), note(1, 1, 64)]
    out = tmp_path / "strict.pdf"
    result = write_tab_pdf(notes, 120, out, strict_playability=True)
    assert out.exists() and len(pypdf.PdfReader(str(out)).pages) >= 1
    assert result["playability"] == "strict_model_validated"
    assert result["n_dropped"] == result["n_octave_shifted"] == 0
    assert result["n_notes_placed"] == 2


def test_strict_renderer_rejects_without_pdf(tmp_path: Path):
    out = tmp_path / "invalid.pdf"
    with pytest.raises(UnplayableTabError):
        write_tab_pdf([note(0, 2, 40), note(1, 1, 40)],
                      120, out, strict_playability=True)
    assert not out.exists()


def test_blocked_barre_needs_five_fingers():
    from earpipe.services.notate.tab_playability import _fingerings
    # Two second-fret strings separated by a ringing open string cannot
    # share a barre, and the other three frets each need another finger.
    positions = [(i, i, f) for i, f in enumerate((1, 2, 0, 2, 3, 4))]
    assert not list(_fingerings(positions, {}))


def test_explicit_melody_arrangement_is_reported(tmp_path: Path):
    out = tmp_path / "melody.pdf"
    notes = [note(0, 2, 64), note(0, 2, 55), note(1, 1, 67)]
    result = write_tab_pdf(notes, 120, out, strict_playability=True,
                           monophonic=True)
    assert result["n_arranged_notes_removed"] == 1
    assert result["n_arranged_durations_shortened"] == 1
    assert notes[0].dur_beats == 2
    assert result["n_notes_placed"] == 2
    import pypdf
    text = " ".join(p.extract_text() for p in pypdf.PdfReader(str(out)).pages)
    assert "Melody arrangement" in text


def test_release_aware_shift_cost_is_opt_in():
    from earpipe.services.notate.tab_playability import solve_playable

    # Original symbolic exercise; the prior high note is held until beat 4.
    # The alternative uses the quieter time before beat 3 to move the hand.
    notes = [note(0, .5, 49), note(1, 1, 53), note(2, .25, 60),
             note(3, 1, 77), note(4, .5, 79)]
    old = solve_playable(notes, bpm=120)
    explicit_old = solve_playable(notes, bpm=120, release_aware=False)
    new = solve_playable(notes, bpm=120, release_aware=True)
    assert old == explicit_old
    assert [a.position for a in old] == [9, 10, 10, 10, 12]
    assert [a.position for a in new] == [9, 10, 10, 12, 12]
    assert all(TUNING_GUITAR[a.string] + a.fret == n.midi
               for n, a in zip(notes, new))
    assert [a.note_id for a in new] == list(range(len(notes)))


def test_release_aware_time_distinguishes_sustain_from_rest_and_open_strings():
    from earpipe.services.notate.tab_playability import _movement_seconds, _State

    notes = [note(0, 1, 49)]
    fretted = _State(((0, 0, 9, 1),), 9, 0, (), None)
    assert _movement_seconds(fretted, notes, 1, 0, 120, False) == .5
    assert _movement_seconds(fretted, notes, 1, 0, 120, True) == 0
    assert _movement_seconds(fretted, notes, 2, 0, 120, True) == .5
    assert _movement_seconds(fretted, notes, 2, 0, 60, True) == 1
    opened = _State(((0, 0, 0, 0),), 9, 0, (), None)
    assert _movement_seconds(opened, [note(0, 2, 40)], 1, 0, 120, True) == .5
