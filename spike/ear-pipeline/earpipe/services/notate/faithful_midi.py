"""Opt-in lossless grid MIDI: isolate overlapping occurrences of one pitch.

MIDI note-off addresses channel and pitch, not an individual note ID. Distinct
overlapping notes of the same pitch therefore need distinct melodic channels.
Never quietly discard notes when the MIDI channel limit is exceeded.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from math import isfinite
from pathlib import Path
import os
import tempfile

from earpipe.contracts import QuantizedNote
from earpipe.services.notate.faithful_staff import _signature, _ticks
from earpipe.services.notate.tab_musicxml import DIVISIONS

_CHANNELS = tuple(c for c in range(16) if c != 9)


def write_faithful_grid_midi(notes: Sequence[QuantizedNote], path: str | Path,
                            *, bpm: float, program: int = 0) -> Path:
    """Serialize the exact quantized event multiset at a constant tempo.

    Same-pitch overlapping notes use separate channels; other pitches may share
    a channel. Verify the serialized MIDI through an independent reader before
    replacing the destination. Rendering timbre and original audio accuracy are
    out of scope; raw performance seconds are not the grid contract.
    """
    import mido
    import pretty_midi

    if not isfinite(bpm) or bpm <= 0 or not isinstance(program, int) or not 0 <= program <= 127:
        raise ValueError("Invalid faithful MIDI tempo or program")
    tempo = mido.bpm2tempo(bpm)
    if not 1 <= tempo <= 0xffffff:
        raise ValueError("Faithful MIDI tempo cannot be represented")
    if not notes:
        raise ValueError("Faithful MIDI requires at least one note")
    items = []
    for n in notes:
        start, dur = _ticks(n.start_beats), _ticks(n.dur_beats)
        if dur <= 0 or not isinstance(n.midi, int) or not 0 <= n.midi <= 127:
            raise ValueError("Invalid faithful MIDI note")
        items.append((start, start + dur, n.midi))

    # Track end of the last event *per pitch and channel*. Touching endpoints
    # can share a channel because note-off is ordered before note-on.
    occupied: dict[tuple[int, int], int] = {}
    events: dict[int, list[tuple[int, int, int]]] = {}
    for start, end, pitch in sorted(items):
        channel = next((c for c in _CHANNELS if occupied.get((c, pitch), 0) <= start), None)
        if channel is None:
            raise ValueError("Faithful MIDI exceeds 15 overlapping instances of one pitch")
        occupied[(channel, pitch)] = end
        events.setdefault(channel, []).extend(((start, 1, pitch), (end, 0, pitch)))

    midi = mido.MidiFile(type=1, ticks_per_beat=DIVISIONS)
    conductor = midi.add_track("Tempo")
    conductor.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))
    for channel, rows in sorted(events.items()):
        tr = midi.add_track(f"Voice {channel + 1}")
        tr.append(mido.Message("program_change", channel=channel, program=program, time=0))
        previous = 0
        for tick, on, pitch in sorted(rows):
            tr.append(mido.Message("note_on" if on else "note_off", channel=channel,
                                   note=pitch, velocity=90 if on else 0, time=tick - previous))
            previous = tick

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(suffix=".mid", dir=out.parent)
    os.close(fd)
    temp = Path(name)
    try:
        midi.save(temp)
        decoded = pretty_midi.PrettyMIDI(str(temp))
        actual = Counter((n.pitch, int(decoded.time_to_tick(n.start)),
                          int(decoded.time_to_tick(n.end)) - int(decoded.time_to_tick(n.start)))
                         for inst in decoded.instruments if not inst.is_drum for n in inst.notes)
        if decoded.resolution != DIVISIONS or actual != _signature(notes):
            raise ValueError("Faithful MIDI event round-trip verification failed")
        os.replace(temp, out)
    finally:
        temp.unlink(missing_ok=True)
    return out
