# Track A score-grounded onset probe, 2027-01-02 (held-out measures 5–10)

## Source and scope
Only an explicitly public-domain historical score (1902 edition, plate A.y.T.360; Boije archive page 12, contemporary registration 1903) and the previously verified CC0 performance of Track A. No protected music fetched, no raw audio, score note sequences, song name, or prediction files committed. Same recording as initial four-measure exploratory check, but the following six measures were independently read from the historical score before inspecting model results; no threshold tuning. This is a **held-out section, not an independent performer or complete performance ground truth**.

18 beat positions derived from broadband spectral flux, 36 score candidates; 31/36 had a >/=3 dB F0 amplitude rise comparing 105ms Hann windows ending 30ms before the attack and beginning 20ms after, with fixed ±1% pitch tolerance. Shared harmonics may contribute energy; five unsupported candidates cannot be adjudicated as certain performance attacks. Grace notes and between-beat events were outside scope; duration/offset and precise performer fingering not verified. MIDI/source events shorter than 50ms not counted (same as prior full-track diagnostics). Multiset pitch comparison in nonoverlapping ±50/100ms beat windows, no prediction-based alignment.

| Model | Matched / 36 (50ms) | Matched / 36 (100ms) | Supported matched /31 (100ms) | Extra near beat (100ms) | Exact score pitch sets /18 (100ms) |
|---|---:|---:|---:|---:|---:|
| Basic Pitch | 32 | 35 | 30 | 18 | 5 |
| SoundShed | 24 | 28 | 25 | 4 | 9 |
| Harmonica medium | 35 | 35 | 30 | 1 | 16 |
| JIT-MPE | 22 | 22 | 22 | 1 | 8 |
| frozen four-model consensus | 31 | 32 | 29 | 1 | 13 |
| Tsumugi guitar_v1_5 | 35 | 35 | 31 | 1 | 17 |

Observed: compared to Basic Pitch, Harmonica/Tsumugi have fewer extra score-near-beat events (18→1), not a proven count of harmonic false positives in the whole performance. Tsumugi's unmatched candidate lacks a clear F0 restrike rise; Harmonica missed one supported upper note. Tsumugi has 17/18 complete beat pitch sets; one beat has a substituted/additional note. A score alone cannot determine every performance ornament/duration; no full-song precision, perfect polyphony, or universal success claim. Continue independent real performance/duration probes before model promotion, gate commercial weights independently. No production defaults modified.
