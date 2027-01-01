# Independent recorded-chord check (#155, 2027-01-01)

## Test data and blindness

Qin Qiao, [Open Guitar Chord Project Pilot](https://github.com/Zaosusu/ogcp-pilot), linked [data](https://huggingface.co/datasets/Zaosusu/ogcp-pilot), revision `385308323c32aa493965e3a2d30df1c93f4917b6`. The project repository's LICENSE is CC BY 4.0. Only isolated, basic diagnostic downstroke chords were acquired, no musical excerpts; no audio or external model weights are stored in this project.

All 54 available `down-enya-direct-001.wav` samples were selected before examining outputs, 21 chord classes; 54 unique WAV hashes and 54 associated JAMS fret annotations. Intended standard-tuning fretboard gives 240 distinct-pitch occurrences (21 three-, 3 four-, 15 five-, 15 six-pitch examples). This is a real strummed chord recording, unlike digital mixtures of separately recorded notes. Labels indicate intended voicing, not independently measured string-level acoustics. One guitar/recording domain, may include bleed or a missed intended string. No onset truth or individual-note waveform truth.

Prediction receives mono audio only, normalized peak 0.86, first loud onset minus 50ms then at most 2 seconds. Input is anonymously named; labels are read by evaluator only. Neither original model is given key, chord name, fingering, note count or MIDI. The original Basic Pitch wrapper and an isolated SoundShed runner were first run through 13 copies; batched identical settings matched all 13 exactly and then completed 54. No threshold optimization on the evaluation set. Standard-tuning 40–88 fixed range was compared separately; raw results count every predicted pitch.

## Results (240 intended pitches, 54 recordings)

| Model | TP | FP | FN | F1 | exact pitch sets | all intended pitches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Basic Pitch raw | 195 | 65 | 45 | .780 | 0 | 23 |
| Basic Pitch range 40–88 | 195 | 25 | 45 | .848 | 15 | 23 |
| SoundShed default | 190 | 33 | 50 | .821 | 17 | 22 |
| Range union | 204 | 38 | 36 | .846 | 16 | 29 |
| Intersection | 181 | 20 | 59 | .821 | 15 | 17 |
| Range parent veto | 186 | 35 | 54 | .807 | 11 | 18 |
| HCQT + Mel fold 1 auxiliary pitch head | 46 | 46 | 194 | .277 | 0 | 0 |
| HCQT + Mel fold 1 TAB-derived pitch | 36 | 53 | 204 | .219 | 0 | 0 |

Concrete example: the recorded open C shape (x32010) contains MIDI 48, 52, 55, 60, 64. SoundShed returned all five with no false note. BP returned those five plus impossible below-range MIDI 36. This is not a general solution: SoundShed only got 5/30 five- and six-pitch examples exactly right. Range union rescued nine extra true notes over BP range, but introduced 13 extra false notes and improved only one exact set. Parent veto worsened both misses and exact sets. In this domain false notes are mostly not simple upper integer harmonics: BP range has 2 such false notes out of 25 and SoundShed 1/33. Weak highs, lower suboctaves and unrelated false positives must be handled too. Do not tune or claim independent validation on this now-exposed set.

## New model audit

[Kesimal et al., Instrument-Informed Multi-Task Learning](https://github.com/ErenReyhanlioglu/Guitar-Transcription), code `ec63f36b3329020211665ae4be18a949647edf8f`; [weights](https://github.com/ErenReyhanlioglu/Guitar-Transcription-Weights), `a03b4470a69bffa7799b1926da8eea21b5d3c204`, fold 1 SHA256 `3562b9fae650a407e8889d1bf860556dc82a7920e3b66fbc15d47c2cbcb5270e`. Both MIT. The authors report unseen-player GuitarSet tablature F1 .776, pitch F1 .840 tab-derived / .858 auxiliary; manuscript under review, no demonstrated cross-device transfer. Weights were loaded strictly with weights_only=True locally. HCQT six harmonic planes and independent Mel spectrum, 22.05kHz/512 hop, 19-frame context, fixed 12 frame centers from .12-.70s, aggregate auxiliary median >.5 and TAB mean per-string probabilities with author fold-1 silence threshold .45. This independent implementation recreates the documented AMT-tools feature scaling, but exact original package evaluation pipeline was not installed/verified. This is a static pitch-set probe on DI rather than the training microphone domain, not a reproduction of the paper's frame-level scores. Poor transfer here; not adopted. Other folds not tested. No proprietary audio submitted to external AI.

## Reproduce

- `spike/ear-pipeline/bench/bench_ogcp_real_chords.py` with pinned HF dataset info JSON in cache, existing Basic Pitch env and isolated SoundShed executable, uses only isolated downstroke files. Standard range metrics can be recomputed from saved raw sets.
- `bench_ogcp_dual_representation.py --model-dir <audited vendor code and fold 1 weights/config> --cache <same cache>`. Run locally with PyTorch/Librosa/PyYAML; no training data needed.
- Results: `ogcp-real-chords-results-20270101.json` includes source hashes, raw predictions and aggregate summaries.

## Decision

Prioritize actual recordings with separate string-level MIDI references and another recording device. Guitar-TECHS (ICASSP 2025, https://guitar-techs.github.io/) has an independently recorded per-string pickup; its isolated chord ZIP endpoint returned HTTP 403 here, so no actual test on that dataset. Do not treat annotated intended shapes as proof of exact waveform separation. No production change, no merge, no claim that #147/#149 are solved.
