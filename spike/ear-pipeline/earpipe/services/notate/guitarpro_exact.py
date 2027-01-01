"""Experimental pitch/duration-preserving standard-guitar GP5 export.

Each note onset, release and barline is an event boundary. Continuing
strings become ties rather than new attacks. Never fall back to lossy TAB.
"""

from __future__ import annotations

import itertools
import os
import tempfile
from collections import Counter
from pathlib import Path

from earpipe.services.notate.guitarpro_export import _ensure_measures, _to_ascii
from earpipe.services.notate.tab import TUNING_GUITAR, assign_frets_playable
from earpipe.services.notate.tab_musicxml import DIVISIONS, _duration_parts, _ticks
from earpipe.services.notate.tab_playability import UnplayableTabError


def read_gp5_events(path):
    """Independent PyGuitarPro read-back: join ties only on contiguous strings."""
    import guitarpro as gp
    import guitarpro.models as gpm

    song = gp.parse(str(path))
    if len(song.tracks) != 1:
        raise ValueError("expected one GP5 guitar track")
    track = song.tracks[0]
    tuning = {s.number: s.value for s in track.strings}
    if tuning != dict(zip(range(6, 0, -1), TUNING_GUITAR, strict=True)):
        raise ValueError("GP5 tuning changed")
    origin = song.measureHeaders[0].start
    open_notes = {}
    result = Counter()
    for measure in track.measures:
        voice = measure.voices[0]
        if any(b.notes for v in measure.voices[1:] for b in v.beats):
            raise ValueError("unexpected additional GP5 voice")
        cursor = measure.header.start - origin
        for beat in voice.beats:
            start = beat.start - origin
            if start != cursor:
                raise ValueError("GP5 beat lost its time position")
            end = start + beat.duration.time
            seen = set()
            for note in beat.notes:
                string = note.string
                if string in seen:
                    raise ValueError("GP5 duplicated a string")
                seen.add(string)
                fret = note.value
                pitch = tuning[string] + fret
                finger = note.effect.leftHandFinger.value
                if note.type == gpm.NoteType.tie:
                    if string not in open_notes:
                        raise ValueError("GP5 tie without an active note")
                    p, a, b, f, fg = open_notes[string]
                    if (p, b, f, fg) != (pitch, start, fret, finger):
                        raise ValueError("GP5 tie is not contiguous")
                    open_notes[string] = (p, a, end, f, fg)
                elif note.type == gpm.NoteType.normal:
                    if string in open_notes:
                        p, a, b, f, fg = open_notes.pop(string)
                        result[p, a, b - a, string, f, fg] += 1
                    open_notes[string] = (pitch, start, end, fret, finger)
                else:
                    raise ValueError("unexpected GP5 note type")
            for string in set(open_notes) - seen:
                p, a, b, f, fg = open_notes.pop(string)
                result[p, a, b - a, string, f, fg] += 1
            cursor = end
        if cursor != measure.header.start - origin + measure.header.length:
            raise ValueError("GP5 measure length changed")
    for string, (p, a, b, f, fg) in open_notes.items():
        result[p, a, b - a, string, f, fg] += 1
    return result, song.tempo


def write_guitarpro_exact(notes, out_path, *, bpm=120, title="Guitar TAB"):
    import math

    import guitarpro as gp
    import guitarpro.models as gpm

    if not math.isfinite(bpm) or bpm < 1 or int(bpm) != bpm:
        raise ValueError("GP5 exact export requires integer BPM")
    tabs = assign_frets_playable(notes, bpm=bpm)
    events = []
    expected = Counter()
    for tab in tabs:
        a = _ticks(tab.start_beats)
        b = a + _ticks(tab.dur_beats)
        string = 6 - tab.string_index
        fret = tab.fret
        finger = tab.finger or -1
        pitch = TUNING_GUITAR[tab.string_index] + fret
        expected[pitch, a, b - a, string, fret, finger] += 1
        events.append((a, b, string, fret, finger))
    song = gpm.Song()
    song.title = _to_ascii(title)
    song.tempo = int(bpm)
    track = song.tracks[0]
    bar = 4 * DIVISIONS
    measures = max(1, (max((e[1] for e in events), default=0) + bar - 1) // bar)
    _ensure_measures(song, track, measures)
    for mi, measure in enumerate(track.measures):
        start, end = mi * bar, (mi + 1) * bar
        voice = measure.voices[0]
        bounds = sorted(
            {start, end} | {x for e in events for x in e[:2] if start < x < end}
        )
        for a, b in itertools.pairwise(bounds):
            active = [e for e in events if e[0] <= a < e[1]]
            cursor = a
            for ticks, *_ in _duration_parts(b - a):
                beat = gpm.Beat(voice)
                beat.duration = gpm.Duration.fromTime(ticks)
                if beat.duration.time != ticks:
                    raise UnplayableTabError("GP5 cannot preserve exact duration")
                beat.status = gpm.BeatStatus.normal if active else gpm.BeatStatus.rest
                for onset, _, string, fret, finger in active:
                    note = gpm.Note(beat)
                    note.value, note.string = fret, string
                    note.type = (
                        gpm.NoteType.normal if cursor == onset else gpm.NoteType.tie
                    )
                    note.effect.leftHandFinger = gpm.Fingering(finger)
                    beat.notes.append(note)
                voice.beats.append(beat)
                cursor += ticks
    out = Path(out_path).with_suffix(".gp5")
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(suffix=".gp5", dir=out.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            gp.write(song, stream, version=(5, 1, 0))
        got, tempo = read_gp5_events(temp)
        if got != expected or tempo != bpm:
            raise ValueError("GP5 exact pitch/duration/finger read-back failed")
        os.replace(temp, out)
    finally:
        temp.unlink(missing_ok=True)
    return out
