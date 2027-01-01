"""MusicXML → 量子化ノート列の復元(#116)。

採譜済みの中間物(MusicXML)から派生形式(簡譜/度数/移動ド/GP5/UST/ABC 等)を
再生成する際、音声からのフル再採譜(Demucs 分離 + basic-pitch 多声検出)を
やり直すのは遅く状態も共有されない。本モジュールは MusicXML を music21 で
読み直して QuantizedNote 列とテンポを復元し、dispatch_format/dispatch_analysis
がそのまま使える中間物を提供する(採譜処理を再実行しない)。
"""

from __future__ import annotations

from pathlib import Path

from earpipe.contracts import QuantizedNote

_DEFAULT_BPM = 120.0


def notes_from_musicxml(path: str | Path) -> tuple[list[QuantizedNote], float]:
    """MusicXML を読み、(QuantizedNote 列, bpm) を返す。

    - start_beats/dur_beats は music21 の offset/quarterLength(四分音符=1.0)。
    - 和音(Chord)は構成音を同一 start_beats の個別ノートへ展開する。
    - confidence は記譜由来のため 1.0(確定値)とする。
    - テンポは最初の MetronomeMark。無ければ既定 120。

    Raises:
        FileNotFoundError: パスが存在しない。
        ValueError: music21 が解析できない/音符が1つも無い。
    """
    import music21

    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"MusicXML が見つかりません: {p}")
    # EarOnPaper's explicit faithful staff writer emits visible persistent
    # voice/tie events. Read those directly rather than flatten then stripTies.
    import xml.etree.ElementTree as ET
    from earpipe.services.notate.faithful_staff import is_faithful_staff, read_faithful_staff

    try:
        root = ET.parse(p).getroot()
    except (ET.ParseError, OSError):
        root = None  # preserve existing music21 path (e.g. compressed .mxl)
    if root is not None and is_faithful_staff(root):
        return read_faithful_staff(root)
    try:
        score = music21.converter.parse(str(p))
    except Exception as e:  # music21 の多様な例外を単一の入力エラーへ畳む
        raise ValueError(f"MusicXML を解析できません: {p} ({e})") from e

    # A multivoice TAB can have interleaved ties across bars. music21's
    # score-wide stripTies does not reliably join these strings. Flatten
    # each persistent voice across the measures first, then join its ties.
    flat = score.flatten()
    is_tab = bool(list(flat.getElementsByClass(music21.clef.TabClef)))
    note_elements = []
    if is_tab:
        from copy import deepcopy

        for part in score.parts:
            voices = {}
            measures = list(part.getElementsByClass(music21.stream.Measure))
            if not measures:
                note_elements.extend(part.stripTies().flatten().notes)
                continue
            for measure in measures:
                for voice in measure.voices or [measure]:
                    key = voice.id if voice is not measure else "single"
                    stream = voices.setdefault(key, music21.stream.Stream())
                    for note in voice.notes:
                        start = float(part.offset + measure.offset + note.offset)
                        stream.insert(start, deepcopy(note))
            for stream in voices.values():
                note_elements.extend(stream.stripTies().flatten().notes)
    else:
        note_elements = list(score.stripTies().flatten().notes)
    bpm = _DEFAULT_BPM
    marks = list(flat.getElementsByClass(music21.tempo.MetronomeMark))
    if marks and marks[0].number:
        bpm = float(marks[0].number)

    notes: list[QuantizedNote] = []
    for el in note_elements:  # Note と Chord
        start = float(el.offset)
        dur = float(el.quarterLength)
        for pitch in el.pitches:
            notes.append(
                QuantizedNote(
                    start_beats=start,
                    dur_beats=dur,
                    midi=int(pitch.midi),
                    confidence=1.0,
                )
            )
    if not notes:
        raise ValueError(f"MusicXML に音符がありません: {p}")

    notes.sort(key=lambda n: (n.start_beats, n.midi))
    return notes, bpm
