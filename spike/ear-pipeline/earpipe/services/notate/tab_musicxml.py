"""Strict standard-guitar TAB MusicXML interchange with independent read-back.

Unlike the legacy GP5 and PDF rhythm band, each string has its own voice;
unequal durations and notes spanning bars are encoded without alteration.
This is an experimental interchange format; import/display in every notation
application is not guaranteed. No copyrighted score or recording is bundled.
"""

from __future__ import annotations

import math
import os
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from earpipe.contracts import QuantizedNote
from earpipe.services.notate.tab import assign_frets_playable
from earpipe.services.notate.tab_playability import BEAM_WIDTH, DEFAULT_SETUP, GuitarSetup, UnplayableTabError

DIVISIONS = 960
# Exact normal/dotted/triplet durations, from whole to 64th notes.
_VALUES = sorted(
    {
        (ticks * numerator // denominator, name, dot, triplet)
        for name, ticks in (
            ("whole", 3840),
            ("half", 1920),
            ("quarter", 960),
            ("eighth", 480),
            ("16th", 240),
            ("32nd", 120),
            ("64th", 60),
        )
        for numerator, denominator, dot, triplet in (
            (1, 1, False, False),
            (3, 2, True, False),
            (2, 3, False, True),
        )
    },
    reverse=True,
)
_STEP_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_PITCHES = (
    ("C", 0),
    ("C", 1),
    ("D", 0),
    ("E", -1),
    ("E", 0),
    ("F", 0),
    ("F", 1),
    ("G", 0),
    ("G", 1),
    ("A", 0),
    ("B", -1),
    ("B", 0),
)


def _el(parent, tag, value=None, **attrs):
    node = ET.SubElement(parent, tag, {k: str(v) for k, v in attrs.items()})
    if value is not None:
        node.text = str(value)
    return node


def _ticks(beats: float) -> int:
    value = float(beats) * DIVISIONS
    if not math.isfinite(value) or abs(value - round(value)) > 1e-3 or value < 0:
        raise UnplayableTabError(
            "TAB MusicXML cannot represent this beat position exactly"
        )
    return round(value)


def _pitch(parent, midi: int, prefix: str = ""):
    name, alter = _PITCHES[midi % 12]
    _el(parent, prefix + "step", name)
    if alter:
        _el(parent, prefix + "alter", alter)
    _el(parent, prefix + "octave", midi // 12 - 1)


@lru_cache(maxsize=256)
def _duration_parts(ticks: int):
    # Shortest exact decomposition (the domain is at most one supported bar).
    # Avoid greedily choosing a large dotted value that leaves an impossible remainder.
    values = sorted(_VALUES, key=lambda v: (v[0], not v[3], not v[2]), reverse=True)
    solutions = {0: ()}
    for remaining in range(1, ticks + 1):
        candidates = [
            (v, solutions[remaining - v[0]])
            for v in values
            if remaining >= v[0] and remaining - v[0] in solutions
        ]
        if candidates:
            v, tail = min(candidates, key=lambda x: (len(x[1]), x[0][3], x[0][2]))
            solutions[remaining] = (v, *tail)
    if ticks not in solutions:
        raise UnplayableTabError(
            "TAB MusicXML cannot engrave this duration without alteration"
        )
    return solutions[ticks]


def _note(measure, midi, string, fret, finger, part, stop, start):
    length, kind, dotted, triplet = part
    node = _el(measure, "note")
    _pitch(_el(node, "pitch"), midi)
    _el(node, "duration", length)
    if stop:
        _el(node, "tie", type="stop")
    if start:
        _el(node, "tie", type="start")
    _el(node, "voice", string)
    _el(node, "type", kind)
    if dotted:
        _el(node, "dot")
    if triplet:
        tm = _el(node, "time-modification")
        _el(tm, "actual-notes", 3)
        _el(tm, "normal-notes", 2)
    notations = _el(node, "notations")
    if stop:
        _el(notations, "tied", type="stop")
    if start:
        _el(notations, "tied", type="start")
    tech = _el(notations, "technical")
    if finger:
        _el(tech, "fingering", finger)
    _el(tech, "string", string)
    _el(tech, "fret", fret)


def _forward(measure, length, voice):
    # Explicit invisible rests preserve full measure length in independent
    # notation readers that otherwise ignore a trailing <forward>.
    if length:
        for ticks, kind, dotted, triplet in _duration_parts(length):
            node = _el(measure, "note", **{"print-object": "no"})
            _el(node, "rest")
            _el(node, "duration", ticks)
            _el(node, "voice", voice)
            _el(node, "type", kind)
            if dotted:
                _el(node, "dot")
            if triplet:
                tm = _el(node, "time-modification")
                _el(tm, "actual-notes", 3)
                _el(tm, "normal-notes", 2)


def _readback(path: Path, bar: int, *, setup: GuitarSetup = DEFAULT_SETUP):
    """Independent XML cursor/tie parser verifies physical note identity and timing."""
    root = ET.parse(path).getroot()
    tuning = {}
    for s in root.findall(".//staff-tuning"):
        p = (
            12 * (int(s.findtext("tuning-octave")) + 1)
            + _STEP_PC[s.findtext("tuning-step")]
        )
        tuning[7 - int(s.attrib["line"])] = p + int(s.findtext("tuning-alter", "0"))
    capo = int(root.findtext(".//staff-details/capo", "0"))
    if tuning != dict(zip(range(6, 0, -1), setup.tuning)) or capo != setup.capo:
        raise ValueError("incorrect TAB staff tuning")
    open_ties = {}
    out = Counter()
    for mi, m in enumerate(root.findall("./part/measure")):
        cursor = mi * bar
        for el in m:
            if el.tag in ("forward", "backup"):
                cursor += int(el.findtext("duration")) * (
                    1 if el.tag == "forward" else -1
                )
            elif el.tag == "note":
                d = int(el.findtext("duration"))
                if el.find("rest") is not None:
                    cursor += d
                    if not (mi * bar <= cursor <= (mi + 1) * bar):
                        raise ValueError("TAB rest cursor outside measure")
                    continue
                string = int(el.findtext("notations/technical/string"))
                fret = int(el.findtext("notations/technical/fret"))
                finger = int(el.findtext("notations/technical/fingering", "0"))
                pitch = el.find("pitch")
                midi = (
                    12 * (int(pitch.findtext("octave")) + 1)
                    + _STEP_PC[pitch.findtext("step")]
                    + int(pitch.findtext("alter", "0"))
                )
                if (midi != tuning[string] + capo + fret or not 0 <= fret <= setup.relative_max_fret
                        or int(el.findtext("voice")) != string):
                    raise ValueError("pitch and string/fret mismatch")
                key = (string, fret, midi, finger)
                ties = {t.attrib["type"] for t in el.findall("tie")}
                if "stop" in ties:
                    on, end = open_ties.pop(key)
                    if end != cursor:
                        raise ValueError("non-contiguous TAB tie")
                else:
                    if key in open_ties:
                        raise ValueError("unclosed TAB tie")
                    on = cursor
                if "start" in ties:
                    open_ties[key] = (on, cursor + d)
                else:
                    out[(midi, on, cursor + d - on, string, fret, finger)] += 1
                cursor += d
            if not (mi * bar <= cursor <= (mi + 1) * bar):
                raise ValueError("TAB measure cursor outside measure")
    if open_ties:
        raise ValueError("unclosed TAB ties")
    return out


def write_tab_musicxml(
    notes: Sequence[QuantizedNote],
    out_path: str | Path,
    *,
    bpm: float = 120.0,
    title: str = "Guitar TAB",
    beats_per_measure: int = 4,
    setup: GuitarSetup = DEFAULT_SETUP,
    beam_width: int = BEAM_WIDTH,
) -> Path:
    """Write exact quantized pitches/timing/string/fret/finger, or fail before replacement."""
    if (
        not math.isfinite(bpm)
        or bpm <= 0
        or beats_per_measure not in (2, 3, 4, 5, 6, 7)
    ):
        raise ValueError("unsupported tempo or quarter-note meter")
    tabs = assign_frets_playable(notes, bpm=bpm, setup=setup, beam_width=beam_width)
    bar = beats_per_measure * DIVISIONS
    sections = defaultdict(lambda: defaultdict(list))
    expected = Counter()
    last_end = 0
    for t in tabs:
        start = _ticks(t.start_beats)
        duration = _ticks(t.dur_beats)
        if duration <= 0:
            raise UnplayableTabError("zero duration")
        midi = setup.sounding_tuning[t.string_index] + t.fret
        string = 6 - t.string_index
        finger = t.finger or 0
        end = start + duration
        last_end = max(last_end, end)
        expected[(midi, start, duration, string, t.fret, finger)] += 1
        cursor = start
        while cursor < end:
            stop = min(end, (cursor // bar + 1) * bar)
            for part in _duration_parts(stop - cursor):
                sections[cursor // bar][string].append(
                    (
                        cursor % bar,
                        midi,
                        t.fret,
                        finger,
                        part,
                        cursor > start,
                        cursor + part[0] < end,
                    )
                )
                cursor += part[0]
    source = Counter(
        (n.midi, _ticks(n.start_beats), _ticks(n.dur_beats)) for n in notes
    )
    derived = Counter()
    for (m, s, d, *_), count in expected.items():
        derived[m, s, d] += count
    if source != derived:
        raise UnplayableTabError("strict TAB changed original notes")
    root = ET.Element("score-partwise", version="4.0")
    _el(root, "movement-title", title)
    pl = _el(root, "part-list")
    sp = _el(pl, "score-part", id="P1")
    _el(sp, "part-name", "Guitar TAB")
    p = _el(root, "part", id="P1")
    for mi in range(max(1, (last_end + bar - 1) // bar)):
        m = _el(p, "measure", number=mi + 1)
        if mi == 0:
            a = _el(m, "attributes")
            _el(a, "divisions", DIVISIONS)
            tm = _el(a, "time")
            _el(tm, "beats", beats_per_measure)
            _el(tm, "beat-type", 4)
            clef = _el(a, "clef")
            _el(clef, "sign", "TAB")
            _el(clef, "line", 5)
            sd = _el(a, "staff-details", **{"show-frets": "numbers"})
            _el(sd, "staff-lines", 6)
            for i, midi in enumerate(setup.tuning, 1):
                _pitch(_el(sd, "staff-tuning", line=i), midi, "tuning-")
            if setup.capo:
                _el(sd, "capo", setup.capo)
            dr = _el(m, "direction", placement="above")
            dt = _el(dr, "direction-type")
            met = _el(dt, "metronome")
            _el(met, "beat-unit", "quarter")
            _el(met, "per-minute", bpm)
            _el(dr, "sound", tempo=bpm)
        # A string keeps its voice across every measure including rests.
        voices = [(string, sections[mi].get(string, [])) for string in range(1, 7)]
        for vi, (string, parts) in enumerate(voices):
            if vi:
                _el(_el(m, "backup"), "duration", bar)
            cursor = 0
            for onset, midi, fret, finger, part, stop, start in sorted(parts):
                if onset < cursor:
                    raise ValueError("overlapping notes in TAB string voice")
                _forward(m, onset - cursor, string)
                _note(m, midi, string, fret, finger, part, stop, start)
                cursor = onset + part[0]
            _forward(m, bar - cursor, string)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(suffix=".musicxml", dir=out.parent)
    os.close(fd)
    temp = Path(name)
    try:
        ET.indent(root)
        ET.ElementTree(root).write(temp, encoding="utf-8", xml_declaration=True)
        if _readback(temp, bar, setup=setup) != expected:
            raise ValueError("TAB MusicXML round-trip verification failed")
        os.replace(temp, out)
    finally:
        temp.unlink(missing_ok=True)
    return out
