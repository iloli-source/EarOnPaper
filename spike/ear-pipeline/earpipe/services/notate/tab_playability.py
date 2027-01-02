"""Conservative, pitch-preserving guitar fingering search (#154).

An explicit six-string tuning/capo and a conservative four-fret hand window are modelled. A bounded
beam searches simultaneous *and sustained* notes. Each surviving solution
satisfies the finger/string constraints; lack of a solution is reported, not
an invitation to widen the constraints or change the notes. This is a
playability model, not a promise about every human hand or playing technique.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations, product
from math import isfinite
from typing import Sequence

from earpipe.contracts import QuantizedNote

TUNING = (40, 45, 50, 55, 59, 64)
MAX_FRET = 19
MAX_SPAN = 3
EPS = 1e-6
BEAM_WIDTH = 64

# Note ID, string (low to high), fret, left-hand finger (0 means open).
Placement = tuple[int, int, int, int]


class UnplayableTabError(ValueError):
    """No pitch-preserving fingering was found under the stated model."""


@dataclass(frozen=True)
class GuitarSetup:
    """Open pitches before capo, low string to high; physical fret limit.

    A capo shortens the available relative fretboard. This config is passed
    explicitly rather than mutating global tuning.
    """
    tuning: tuple[int, ...] = TUNING
    capo: int = 0
    max_fret: int = MAX_FRET

    def __post_init__(self):
        try:
            object.__setattr__(self, "tuning", tuple(self.tuning))
        except TypeError as exc:
            raise ValueError("tuning must be a six-pitch sequence") from exc
        def integer(v):
            return isinstance(v, int) and not isinstance(v, bool)
        if (len(self.tuning) != 6 or any(not integer(n) or not 0 <= n <= 127 for n in self.tuning)
                or not integer(self.capo) or not integer(self.max_fret)
                or not 0 <= self.capo <= self.max_fret <= 24
                or any(n + self.max_fret > 127 for n in self.tuning)):
            raise ValueError("invalid six-string tuning/capo/fret limit")

    @property
    def sounding_tuning(self) -> tuple[int, ...]:
        return tuple(n + self.capo for n in self.tuning)

    @property
    def relative_max_fret(self) -> int:
        return self.max_fret - self.capo


DEFAULT_SETUP = GuitarSetup()


@dataclass(frozen=True)
class Fingering:
    note_id: int
    string: int
    fret: int
    finger: int
    position: int


@dataclass(frozen=True)
class _State:
    active: tuple[Placement, ...]
    pos: int
    cost: float
    added: tuple[Fingering, ...]
    previous: _State | None


def _positions(pitch: int, setup: GuitarSetup = DEFAULT_SETUP) -> tuple[tuple[int, int], ...]:
    return tuple((s, pitch - base) for s, base in enumerate(setup.sounding_tuning)
                 if 0 <= pitch - base <= setup.relative_max_fret)


def _barre_ok(fret: int, strings: Sequence[int],
              shape: dict[int, int]) -> bool:
    """A barre cannot cross a sounding open string or a lower fretted note."""
    return all(shape.get(s, fret) >= fret
               for s in range(min(strings), max(strings) + 1))


def _partitions(items: list[tuple[int, int, int]], shape: dict[int, int]):
    """Consecutive subsets of same-fret notes; a group uses one finger."""
    if not items:
        yield ()
        return
    for end in range(1, len(items) + 1):
        head = tuple(items[:end])
        if _barre_ok(head[0][2], [p[1] for p in head], shape):
            for tail in _partitions(items[end:], shape):
                yield (head,) + tail


def _fingerings(positions: Sequence[tuple[int, int, int]],
                held: dict[int, int]):
    """Enumerate feasible numbered fingers; no reassignment of held notes."""
    shape = {s: f for _, s, f in positions}
    opened = tuple((i, s, f, 0) for i, s, f in positions if f == 0)
    frets = sorted({f for _, _, f in positions if f > 0})
    if not frets:
        yield tuple(sorted(opened)), 0.0
        return
    if frets[-1] - frets[0] > MAX_SPAN:
        return
    groups = [list(_partitions(sorted(
        (p for p in positions if p[2] == fret), key=lambda p: p[1]),
        shape)) for fret in frets]
    for parts in product(*groups):
        blocks = tuple(block for part in parts for block in part)
        if len(blocks) > 4:
            continue
        for fingers in combinations(range(1, 5), len(blocks)):
            out = opened + tuple((i, s, f, finger)
                                 for block, finger in zip(blocks, fingers)
                                 for i, s, f in block)
            if any(i in held and held[i] != finger for i, _, _, finger in out):
                continue
            # Penalize more occupied fingers, wide/awkward bars and stretches.
            cost = 0.07 * len(blocks) + 0.10 * (frets[-1] - frets[0])
            for block, finger in zip(blocks, fingers):
                if len(block) > 1:
                    cost += 0.10 * (block[-1][1] - block[0][1])
                    if finger != 1:
                        cost += 0.15
            yield tuple(sorted(out)), cost


def _shape_candidates(new_ids: Sequence[int], notes: Sequence[QuantizedNote],
                      held: tuple[Placement, ...], setup: GuitarSetup = DEFAULT_SETUP):
    fixed = tuple((i, s, f) for i, s, f, _ in held)
    used = {s for _, s, _ in fixed}
    options = {i: _positions(notes[i].midi, setup) for i in new_ids}
    order = sorted(new_ids, key=lambda i: (len(options[i]), i))

    def recurse(k: int, shape: tuple[tuple[int, int, int], ...], occupied: set[int]):
        if k == len(order):
            yield shape
            return
        i = order[k]
        for s, f in options[i]:
            if s in occupied:
                continue
            frets = [p[2] for p in shape if p[2] > 0] + ([f] if f else [])
            if frets and max(frets) - min(frets) > MAX_SPAN:
                continue
            yield from recurse(k + 1, shape + ((i, s, f),), occupied | {s})

    yield from recurse(0, fixed, used)


def _idiom(shape: Sequence[Placement], setup: GuitarSetup = DEFAULT_SETUP) -> float:
    # Keep prior preference for root/fifth on adjacent strings.
    bonus = 0.0
    ordered = sorted(shape, key=lambda p: p[1])
    for a, b in combinations(ordered, 2):
        _, sa, fa, _ = a
        _, sb, fb, _ = b
        interval = setup.sounding_tuning[sb] + fb - setup.sounding_tuning[sa] - fa
        if sb - sa == 1 and interval == 7:
            bonus += 2.0
        elif sb - sa == 2 and interval == 12:
            bonus += 0.15
    return bonus


def _anchor_options(shape: Sequence[Placement], previous: int,
                    holding_fret: bool):
    frets = [f for _, _, f, _ in shape if f]
    if not frets:
        # An open string does not force the hand to a new position.
        yield previous
        return
    low = max(1, max(frets) - MAX_SPAN)
    high = min(frets)
    if holding_fret:
        if low <= previous <= high:
            yield previous
    else:
        yield from range(low, high + 1)


def solve_playable(notes: Sequence[QuantizedNote], *, bpm: float = 120.0,
                   beam_width: int = BEAM_WIDTH, setup: GuitarSetup = DEFAULT_SETUP) -> list[Fingering]:
    """Search valid fingerings in beat order without deleting/transposing notes.

    At each onset, previous notes whose durations have not ended retain their
    exact string, fret and finger. The cost prefers stationary hand positions,
    feasible conventional shapes, open strings and modest finger stretches.
    A bounded beam is approximate: failure means no solution was found, not
    mathematical impossibility. Never falls back to an invalid fingering.
    """
    if not isfinite(bpm) or bpm <= 0 or not isinstance(beam_width, int) or beam_width <= 0:
        raise ValueError("bpm and beam width must be positive")
    groups: dict[float, list[int]] = {}
    for i, n in enumerate(notes):
        if (not isfinite(n.start_beats) or not isfinite(n.dur_beats)
                or n.start_beats < 0 or n.dur_beats <= 0):
            raise UnplayableTabError(f"Invalid timing at note {i}")
        if not isinstance(n.midi, int) or not _positions(n.midi, setup):
            raise UnplayableTabError(
                f"Pitch {n.midi} at beat {n.start_beats:g} is outside configured guitar range")
        groups.setdefault(round(n.start_beats, 6), []).append(i)
    if not groups:
        return []
    states = [_State((), 1, 0.0, (), None)]
    previous_beat: float | None = None
    for beat, new_ids in sorted(groups.items()):
        new_set = set(new_ids)
        next_states: dict[tuple[tuple[Placement, ...], int], _State] = {}
        # Released notes cannot constrain the next hand shape. Merge equivalent
        # histories and cache enumerations for identical retained fingerings.
        prior: dict[tuple[tuple[Placement, ...], int], _State] = {}
        for state in states:
            held = tuple(p for p in state.active
                         if notes[p[0]].start_beats + notes[p[0]].dur_beats > beat + EPS)
            key = (held, state.pos)
            if key not in prior or state.cost < prior[key].cost:
                prior[key] = state
        shapes: dict[tuple[Placement, ...], list[tuple[tuple[Placement, ...], float]]] = {}
        for (held, _), state in prior.items():
            if len(held) + len(new_ids) > len(setup.tuning):
                continue
            if held not in shapes:
                held_fingers = {i: finger for i, _, _, finger in held}
                shapes[held] = [
                    (shape, effort) for candidate in _shape_candidates(new_ids, notes, held, setup)
                    for shape, effort in _fingerings(candidate, held_fingers)
                ]
            for shape, effort in shapes[held]:
                for pos in _anchor_options(shape, state.pos,
                                           any(f > 0 for _, _, f, _ in held)):
                    # Short inter-onset intervals penalize large hand jumps.
                    elapsed = (beat - previous_beat) * 60.0 / bpm if previous_beat is not None else 1.0
                    movement = abs(pos - state.pos) if previous_beat is not None else 0
                    cost = (state.cost + movement * (1.0 + 0.2 / max(0.12, elapsed))
                            + effort + 0.025 * pos
                            + 0.015 * sum(f for _, _, f, _ in shape)
                            + 0.04 * sum(abs(f - (pos + finger - 1))
                                         for _, _, f, finger in shape if f)
                            - _idiom(shape, setup))
                    key = (shape, pos)
                    old = next_states.get(key)
                    if old is None or cost < old.cost:
                        added = tuple(Fingering(i, s, f, finger, pos)
                                      for i, s, f, finger in shape if i in new_set)
                        next_states[key] = _State(shape, pos, cost, added, state)
        if not next_states:
            raise UnplayableTabError(
                f"No playable TAB fingering found at beat {beat:g} "
                "(configured tuning/capo, four fingers, four-fret window, sustained-note constraints); "
                "source pitches and durations were not changed.")
        states = sorted(next_states.values(), key=lambda s: (s.cost, s.pos, s.active))[:beam_width]
        previous_beat = beat

    best = min(states, key=lambda s: (s.cost, s.pos, s.active))
    result: list[Fingering] = []
    while best is not None:
        result.extend(best.added)
        best = best.previous
    result.sort(key=lambda r: r.note_id)
    _verify_result(notes, result, setup=setup)
    return result

def _verify_result(notes: Sequence[QuantizedNote], result: Sequence[Fingering], *, setup: GuitarSetup = DEFAULT_SETUP) -> None:
    """Fail closed with an independent event sweep before publishing a TAB."""
    if [r.note_id for r in result] != list(range(len(notes))):
        raise RuntimeError("TAB solver lost or duplicated a note")
    groups: dict[float, list[Fingering]] = {}
    for a in result:
        n = notes[a.note_id]
        if (not 0 <= a.string < len(setup.tuning) or not 0 <= a.fret <= setup.relative_max_fret
                or setup.sounding_tuning[a.string] + a.fret != n.midi
                or (a.fret == 0 and a.finger != 0)
                or (a.fret > 0 and not 1 <= a.finger <= 4)):
            raise RuntimeError("TAB solver produced an invalid note/finger")
        groups.setdefault(round(n.start_beats, 6), []).append(a)
    active: list[Fingering] = []
    for beat, arriving in sorted(groups.items()):
        active = [a for a in active
                  if notes[a.note_id].start_beats + notes[a.note_id].dur_beats > beat + EPS]
        active.extend(arriving)
        if len({a.string for a in active}) != len(active):
            raise RuntimeError("TAB solver produced simultaneous notes on one string")
        fretted = [a for a in active if a.fret > 0]
        if not fretted:
            continue
        positions = {a.position for a in fretted}
        if len(positions) != 1:
            raise RuntimeError("TAB solver moved the hand while a fretted note was held")
        pos = next(iter(positions))
        if any(not pos <= a.fret <= pos + MAX_SPAN for a in fretted):
            raise RuntimeError("TAB solver exceeded hand span")
        shape = {a.string: a.fret for a in active}
        for finger in range(1, 5):
            held = [a for a in fretted if a.finger == finger]
            if not held:
                continue
            fs = {a.fret for a in held}
            if len(fs) != 1 or not _barre_ok(held[0].fret, [a.string for a in held], shape):
                raise RuntimeError("TAB solver assigned one finger to incompatible frets")
        for a, b in combinations(fretted, 2):
            if a.fret < b.fret and a.finger >= b.finger:
                raise RuntimeError("TAB solver produced crossed fingers")
            if b.fret < a.fret and b.finger >= a.finger:
                raise RuntimeError("TAB solver produced crossed fingers")
