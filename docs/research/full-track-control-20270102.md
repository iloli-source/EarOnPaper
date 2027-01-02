# Full-track control A, 2027-01-02 (#157/#160)

Request: evaluate a song from start to finish; no title needed in results.
No protected music or YouTube download was used. Original composition published
in 1902 (historical public-domain score, [scan #44650](https://imslp.org/wiki/Gran_vals_(T%C3%A1rrega,_Francisco)));
the [commissioned 2024 recording](https://commons.wikimedia.org/wiki/File:Francisco_T%C3%A1rrega_-_Gran_Vals.ogg)
is explicitly CC0. Verified source SHA1 and size against the file page, SHA256
in JSON. Duration 182.316s, converted locally to mono 22.05 kHz PCM16.
No original audio, MIDI, score, or predicted note sequence is published here.

## Product CLI baseline

Basic Pitch poly normal, automatic tempo/grid: 1499 detected events, 1482 notes,
BPM105, raw MIDI 1482 notes ending 182.301s. Staff MusicXML read-back 1480
(untied + tie-start count also 1480; difference occurred before tie readback,
precise writer cause still unverified). Strict TAB failed closed due to 35
source notes outside standard guitar's current 40–83 range; first error at
beat20.6667. Removing out-of-range pitches in a *diagnostic-only* solver
test still fails at beat7. Staff and MIDI remain, no strict TAB or silent
note deletion. This is not an accuracy score; actual score-to-performance
event alignment remains unavailable.

## Whole-file fixed candidate comparison

Previous frozen SoundShed, Harmonica medium, JIT-MPE S seed1, Basic Pitch
TFLite .5/.3 thresholds; full-track inference, no tuning. Candidate note
events >=50ms; BP confidence >=.15. Prior 3-of-4 consensus retains only
40–88 range and uses fixed 100ms match grouping. Diagnostic quantization
120 BPM 1/16 beat (31.25ms) for all candidates, not the product tempo estimate.

| Candidate | >=50ms notes | Outside strict guitar range | Strict TAB |
|---|---:|---:|---|
| Basic Pitch independent raw | 1539 | 20 | rejected |
| SoundShed | 1108 | 0 | rejected |
| Harmonica medium | 921 | 0 | rejected |
| JIT-MPE | 791 | 5 | rejected |
| Frozen 3-of-4 | 872 | 0 | rejected |

Harmonica/SoundShed onset agreement F1 0.796, offset 0.359, **not accuracy**
against ground truth. Strong count differences and unstable duration remain.
The consensus has 208 overlapping same-pitch event pairs; this is not a count
of verified erroneous notes (different strings may share a pitch). At first
failure it has 5 concurrent events, only 3 unique pitches. Snapshot infeasible,
even wider 1024 state beam fails. SoundShed first failed 4-note snapshot itself
can play, but sequence with held notes fails, even with beam1024. Harmonica's
six-note snapshot is infeasible within the solver constraints. Fixed
50ms overlapping/near-onset same-pitch merge diagnostic changed zero events;
no repair adopted. **None produces complete strict TAB**.

No valid TAB exists to run independent full-song TAB playback comparison
from these predictions. Raw MIDI output is available locally, but replay
against unaligned recording cannot establish note accuracy. Tsumugi was
not run because its pinned checkpoint is unavailable in the current mount.
Next: align a rights-confirmed historical reference score to the actual
performance (no labels to inference), restore permissively licensed pinned
Tsumugi, investigate note overlap/offset confusion and staff count difference.
Keep issue open; no production defaults changed.
