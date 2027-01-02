# Full-track fingering diagnostic (2027-01-02)

Issues #154, #157, #160; research-only, no release or automatic profile change. Same previously identified public-domain composition and CC0 performance Track A; fixed candidate notes of duration >=50 ms. No new inference or audio retrieval. No score truth supplied to the models.

## Static feasibility

Enumerate all valid string/fret choices per onset snapshot on standard EADGBE tuning, fret 0–19; retain distinct strings, calculate minimum positive-fret span, then use the existing four-finger/barre enumeration. Compare raw-time snapshots and the previously frozen 31.25 ms quantization grid. This ignores the order/held-note constraints and therefore cannot establish entire-track playability. Counts are onset snapshots, not unique musical mistakes.

| Candidate | Raw feasible / snapshots | Grid feasible / snapshots | Grid invalid reasons |
|---|---:|---:|---|
| Basic Pitch | 779/930 | 669/794 | range 38, span 68, >6 strings 8, string collision 10, finger/barre 1 |
| SoundShed | 905/1013 | 716/803 | span 77, >6 strings 1, collision 6, finger/barre 3 |
| Harmonica medium | 588/601 | 588/601 | span 12, collision 1 |
| JIT-MPE | 609/697 | 582/659 | range 9, span 59, >6 strings 2, collision 7 |
| Frozen 3-of-4 consensus | 356/593 | 403/592 | span 162, >6 strings 7, collision 20 |
| Tsumugi | 871/875 | 578/581 | span 3 |

Tsumugi's three grid snapshot failures need minimum positive-fret difference 4 (five fret numbers inclusive), not more than six strings or out-of-range notes. Consensus invalid grid snapshots include 94 with repeated pitches. Repeated pitches may be genuine unisons/restrikes; do not blindly delete. Feasibility is not transcription accuracy.

## Isolated stretch diagnostic, unchanged 907 Tsumugi events

Temporarily change the strict solver's max positive-fret difference in an isolated process, without changing any event. At difference 3 (default) and difference 4, beams 64 and 256 fail. At difference 5, beam 64 fails but beam 256 returns all 907 assignments; independent existing solver event-sweep verifier passes. Difference 5 means six fret numbers inclusive; it is **not** a default beginner-friendly shape, and the solver still cannot prove real-hand comfort. No TAB publication, no automatic relaxed fallback and no source edits. The existing hardcoded error wording still refers to the default window.

Penalty sweep with difference 5, cost increment penalty * max(0, span-3) on each shape, beams 256/1024: both widths returned identical span distribution per tested penalty. No penalty yields 44 of 581 snapshots above default span (11 at difference 5). Penalty 2 or 10 yields 8 (3 at difference 5), penalty 50 yields 7 (3 at difference 5). All 907 assignments retained and verified. Selected on this same recording; not independent validation. Hand placement, movement, native notation rendering, and source note truth remain unproven. This supports exploring an explicit advanced profile rather than weakening #154's strict default. Require real player feedback / independent recordings, maintain strict no-silent-note-change constraints; distinguish a possible wider hand position from incorrect sustained pitch/offset estimation.

Aggregate JSON records exact counts, failure beat and runtime. No per-note data or audio committed.

## Subsequent isolated full export/replay

Using the same exploratory six-fret window, beam 256 and penalty 50, the existing TAB MusicXML writer produced a full 122-measure, 3/4 diagnostic score. Its independent cursor/tie reader and music21 per-voice tie reader both matched **907/907** candidate pitch/start/duration events, missing 0 / extra 0. Verovio 6.2.1 loaded it (8 pages; first and last SVG rendered; no emitted warnings). alphaTab imported the MusicXML and generated MIDI with 907 note-ons; independently parsed MIDI matched **907/907** pitch/start/end at millisecond resolution. This is an internal roundtrip of the same inferred events, not original performance accuracy or a real-person playability guarantee. No production modification, no GP5 dependency, no automatic stretch, no music content published. Fixed 120 BPM diagnostic timing is not a score tempo estimate.
