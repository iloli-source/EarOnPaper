# Track A — independent score candidates and replay contract (2027-01-02)

The source is the previously verified PD composition/CC0 performance.
A second, independent check located the original 3-page 1902 edition in
the [Boije archive pp12–14](https://boijefiles.musikverket.se/Boije_0828.pdf#page=12),
plate A.y.T.360 and [1903 official registry entry 25.663](https://www.boe.es/gazeta/dias/1903/06/06/pdfs/GMD-1903-157.pdf#page=9).
No modern edition or protected audio acquired. The reviewer did not inspect
model predictions when reading the score and taking audio attack timings.

## Exploratory onset-reference control, not full performance ground truth

First four complete 3/4 bars after pickup, 12 beat attack positions, 24 expected
score attacks (guitar sounding octave checked, separate inner dyad attacks;
held bass/melody counted only at onset). STFT spectral flux: fs22050,
nperseg1024, noverlap896, log1p(abs(z)*1000), positive time diff mean;
peak height .02, prominence .013, distance .085s. Fundamental magnitude
rise compared in 120ms windows ending 20ms before and starting 10ms after
each beat: 21/24 expected pitches >3dB rise; 3 ambiguous including octave
harmonic overlap/restrike. No verified performed offsets or complete event truth.

| Fixed candidate | Score 24 within 50ms | F0-supported 21 within 50ms |
|---|---:|---:|
| Basic Pitch | 23 | 20 |
| SoundShed | 20 | 17 |
| Harmonica medium | 24 | 21 |
| JIT-MPE | 14 | 13 |
| Fixed consensus | 23 | 20 |
| Tsumugi | 24 | 21 |

At 100ms SoundShed 22/24 and 19/21; others unchanged. One-to-one matches
on pitch/onset; no false-positive or accuracy statement because score-to-
performance alignment and complete labels are absent. F0 rise is not
independent isolation proof. Later repeats/endings must be expanded to
performance order, not by concatenating printed pages. Offset annotation
and uncertainty review remain key work.

## Exact replay contract, not original accuracy

From frozen 1482 quantized input notes, legacy staff→alphaTab MIDI:
1480 note-ons/offs, matched complete pitch/start/end signatures 953,
missing529/extra527. Faithful staff (#164)→alphaTab: note-on/pitch and
note-off/pitch multisets each exact at 960 ticks; independent MIDI decode
pairs 1427/1482, mismatch55. All mismatches involve a source overlapping
same-pitch event; alphaTab assigns shared melodic channels across voices.
MIDI note-off addresses channel/pitch, not per-note ID. This is separate
from visual MusicXML, whose proven input readback is exact.

New #168 explicit faithful grid MIDI isolates concurrent same-pitch notes
on separate melodic channels (off before on at touching endpoints,
refuses exhausted channels). Actual product CLI on exact full-staff XML
returns independent MIDI decoding 1482/1482 pitch/start/end, no missing/extra,
channels0/1; preview WAV rendered 183.286s including tail, finite/nonzero.
This proves the internal quantized replay contract, not that original
recording decoding is correct or that TAB is playable. Raw seconds and
grid seconds remain separate. Original audio, score notes, output MIDI
and reconstructed audio are not published in the report.
