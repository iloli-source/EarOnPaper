"""Opt-in exact staff MusicXML. Visible voice events are the source of truth.

Interval coloring preserves every quantized pitch, duration, onset, and
multiplicity; ties split notes only for notation. No hidden event sidecar.
Unsupported timing fails closed rather than being rounded or shortened.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from heapq import heappop, heappush
from math import isfinite
from pathlib import Path
import os
import tempfile
import xml.etree.ElementTree as ET

from earpipe.contracts import QuantizedNote
from earpipe.services.notate.tab_musicxml import (
    DIVISIONS, _duration_parts, _el, _pitch, _STEP_PC,
)

MARKER = "earpipe-faithful-staff-v1"


def _ticks(beats: float) -> int:
    value = float(beats) * DIVISIONS
    if not isfinite(value) or value < 0 or abs(value - round(value)) > 1e-3:
        raise ValueError("Faithful staff cannot represent this beat position exactly")
    return round(value)


def _signature(notes: Sequence[QuantizedNote]):
    return Counter((n.midi, _ticks(n.start_beats), _ticks(n.dur_beats))
                   for n in notes)


def _voices(notes):
    """Deterministic minimum interval coloring; touching endpoints may reuse."""
    endings = []
    free = []
    voice_count = 0
    for start, dur, midi, index in sorted(notes):
        while endings and endings[0][0] <= start:
            _, voice = heappop(endings)
            heappush(free, voice)
        if free:
            voice = heappop(free)
        else:
            voice_count += 1
            voice = voice_count
        heappush(endings, (start + dur, voice))
        yield voice, start, dur, midi, index


def _notation(node, part):
    _, kind, dotted, triplet = part
    _el(node, "type", kind)
    if dotted:
        _el(node, "dot")
    if triplet:
        tm = _el(node, "time-modification")
        _el(tm, "actual-notes", 3)
        _el(tm, "normal-notes", 2)


def _rest(measure, length, voice):
    if length:
        for part in _duration_parts(length):
            node = _el(measure, "note", **({"print-object": "no"} if voice > 1 else {}))
            _el(node, "rest")
            _el(node, "duration", part[0])
            _el(node, "voice", voice)
            _notation(node, part)


def _note(measure, midi, voice, part, stop, start):
    node = _el(measure, "note")
    _pitch(_el(node, "pitch"), midi)
    _el(node, "duration", part[0])
    if stop:
        _el(node, "tie", type="stop")
    if start:
        _el(node, "tie", type="start")
    _el(node, "voice", voice)
    _notation(node, part)
    if stop or start:
        notations = _el(node, "notations")
        if stop:
            _el(notations, "tied", type="stop")
        if start:
            _el(notations, "tied", type="start")


def is_faithful_staff(root):
    return root.findtext(
        f"./identification/miscellaneous/miscellaneous-field[@name='{MARKER}']"
    ) == "1"


def read_faithful_staff(root):
    """Parse the actual visible notes (with per-voice ties), not metadata."""
    out = Counter()
    bpm = None
    for part in root.findall("part"):
        attrs = part.find("./measure/attributes")
        if attrs is None or int(attrs.findtext("divisions", "0")) != DIVISIONS:
            raise ValueError("Invalid faithful staff divisions")
        bar = int(attrs.findtext("time/beats")) * DIVISIONS
        if bar <= 0 or attrs.findtext("time/beat-type") != "4":
            raise ValueError("Invalid faithful staff meter")
        ties = {}
        for mi, measure in enumerate(part.findall("measure")):
            start = mi * bar
            cursor = start
            last_in_voice = defaultdict(lambda: start)
            for el in measure:
                if el.tag == "backup":
                    cursor -= int(el.findtext("duration"))
                elif el.tag == "direction":
                    tempo = el.find("sound")
                    if tempo is not None and tempo.get("tempo"):
                        bpm = float(tempo.get("tempo"))
                elif el.tag == "note":
                    dur = int(el.findtext("duration"))
                    voice = el.findtext("voice")
                    if dur <= 0 or not voice or el.find("chord") is not None:
                        raise ValueError("Invalid faithful staff note")
                    if cursor != last_in_voice[voice]:
                        raise ValueError("Noncontiguous faithful staff voice")
                    if el.find("rest") is None:
                        p = el.find("pitch")
                        midi = (12 * (int(p.findtext("octave")) + 1)
                                + _STEP_PC[p.findtext("step")]
                                + int(p.findtext("alter", "0")))
                        key = (voice, midi)
                        kinds = {t.get("type") for t in el.findall("tie")}
                        if "stop" in kinds:
                            onset, prev_end = ties.pop(key)
                            if prev_end != cursor:
                                raise ValueError("Noncontiguous faithful staff tie")
                        else:
                            if key in ties:
                                raise ValueError("Unclosed faithful staff tie")
                            onset = cursor
                        if "start" in kinds:
                            ties[key] = (onset, cursor + dur)
                        else:
                            out[(midi, onset, cursor + dur - onset)] += 1
                    cursor += dur
                    last_in_voice[voice] = cursor
                if not start <= cursor <= start + bar:
                    raise ValueError("Faithful staff cursor outside measure")
            if any(end != start + bar for end in last_in_voice.values()):
                raise ValueError("Incomplete faithful staff voice")
        if ties:
            raise ValueError("Unclosed faithful staff ties")
    notes = [QuantizedNote(s / DIVISIONS, d / DIVISIONS, midi, 1.0)
             for (midi, s, d), count in out.items() for _ in range(count)]
    notes.sort(key=lambda n: (n.start_beats, n.midi, n.dur_beats))
    return notes, bpm or 120.0


def write_faithful_musicxml(notes: Sequence[QuantizedNote], path: str | Path,
                           *, bpm: float, title: str = "Faithful staff",
                           beats_per_measure: int = 4) -> Path:
    """Exact quarter-note meter; pitch/duration/onset read-back before replace."""
    if not isfinite(bpm) or bpm <= 0 or beats_per_measure not in (2, 3, 4, 5, 6, 7):
        raise ValueError("Unsupported faithful staff tempo or meter")
    if not notes:
        raise ValueError("Faithful staff requires at least one note")
    bar = beats_per_measure * DIVISIONS
    staves = {"treble": [], "bass": []}
    last_end = 0
    for i, n in enumerate(notes):
        start, dur = _ticks(n.start_beats), _ticks(n.dur_beats)
        if dur <= 0 or not isinstance(n.midi, int) or not 0 <= n.midi <= 127:
            raise ValueError("Invalid faithful staff note")
        staves["treble" if n.midi >= 60 else "bass"].append((start, dur, n.midi, i))
        last_end = max(last_end, start + dur)

    root = ET.Element("score-partwise", version="4.0")
    _el(root, "movement-title", title)
    ident = _el(root, "identification")
    misc = _el(ident, "miscellaneous")
    _el(misc, "miscellaneous-field", "1", name=MARKER)
    pl = _el(root, "part-list")
    active_staves = [(staff, events) for staff, events in staves.items() if events]
    if len(active_staves) == 2:
        group = _el(pl, "part-group", type="start", number=1)
        _el(group, "group-symbol", "brace")
        _el(group, "group-barline", "yes")
    for pi, (staff, _) in enumerate(active_staves, 1):
        sp = _el(pl, "score-part", id=f"P{pi}")
        _el(sp, "part-name", staff.title())
    if len(active_staves) == 2:
        _el(pl, "part-group", type="stop", number=1)
    for pi, (staff, events) in enumerate(active_staves, 1):
        sections = defaultdict(lambda: defaultdict(list))
        voice_count = 0
        for voice, start, dur, midi, _ in _voices(events):
            voice_count = max(voice_count, voice)
            end, cursor = start + dur, start
            while cursor < end:
                boundary = min(end, (cursor // bar + 1) * bar)
                for value in _duration_parts(boundary - cursor):
                    sections[cursor // bar][voice].append(
                        (cursor % bar, midi, value, cursor > start,
                         cursor + value[0] < end))
                    cursor += value[0]
        p = _el(root, "part", id=f"P{pi}")
        for mi in range(max(1, (last_end + bar - 1) // bar)):
            m = _el(p, "measure", number=mi + 1)
            if mi == 0:
                a = _el(m, "attributes")
                _el(a, "divisions", DIVISIONS)
                time = _el(a, "time")
                _el(time, "beats", beats_per_measure)
                _el(time, "beat-type", 4)
                clef = _el(a, "clef")
                _el(clef, "sign", "G" if staff == "treble" else "F")
                _el(clef, "line", 2 if staff == "treble" else 4)
                if pi == 1:
                    dr = _el(m, "direction", placement="above")
                    met = _el(_el(dr, "direction-type"), "metronome")
                    _el(met, "beat-unit", "quarter")
                    _el(met, "per-minute", bpm)
                    _el(dr, "sound", tempo=bpm)
            for voice in range(1, voice_count + 1):
                if voice > 1:
                    _el(_el(m, "backup"), "duration", bar)
                cursor = 0
                for onset, midi, value, stop, start in sorted(sections[mi][voice]):
                    if onset < cursor:
                        raise ValueError("Overlapping notes in faithful staff voice")
                    _rest(m, onset - cursor, voice)
                    _note(m, midi, voice, value, stop, start)
                    cursor = onset + value[0]
                _rest(m, bar - cursor, voice)
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(suffix=".musicxml", dir=out.parent)
    os.close(fd)
    temp = Path(name)
    try:
        ET.indent(root)
        ET.ElementTree(root).write(temp, encoding="utf-8", xml_declaration=True)
        actual, actual_bpm = read_faithful_staff(ET.parse(temp).getroot())
        if _signature(actual) != _signature(notes) or actual_bpm != bpm:
            raise ValueError("Faithful staff visible-event round-trip verification failed")
        os.replace(temp, out)
    finally:
        temp.unlink(missing_ok=True)
    return out
