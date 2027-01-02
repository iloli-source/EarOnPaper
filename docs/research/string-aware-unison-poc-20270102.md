# String-aware Unison PoC (2027-01-02)

Refs #157, #160. **Research only; not adopted.** A guitar-specific model predicting string/fret directly can theoretically distinguish unisons on different strings, unlike a pitch-only representation. This smoke test did not demonstrate that ability.

## Model and execution

- [Guitar-Transcription code](https://github.com/ErenReyhanlioglu/Guitar-Transcription/tree/ec63f36b3329020211665ae4be18a949647edf8f), MIT.
- [Weights](https://github.com/ErenReyhanlioglu/Guitar-Transcription-Weights/tree/a03b4470a69bffa7799b1926da8eea21b5d3c204), MIT license in repository. Fold 1 checkpoint `cnn_mtl_20260929_191206/fold_1/model_best.pt`, SHA-256 `3562b9fae650a407e8889d1bf860556dc82a7920e3b66fbc15d47c2cbcb5270e`, 26,763,099 bytes. Strict load with weights_only=True. Training provenance remains unverified.
- CPU PyTorch 2.11.0, librosa 0.11.0, 22.05 kHz, hop 512, 19-frame context, 500-frame chunks, HCQT (0.5, 1, 2, 3, 4, 5; 144 bins at 36/octave, E2) and 256-band mel (FFT 2048). Score-free feature adapter following author extraction/amt-tools 0.3.2 math; not an exact reproduction of the training extraction environment. Author fold-1 silence recovery .45, one-frame minimum; no threshold tuning. Model predicts six strings (0–19 frets + silence).
- Comparator: Tsumugi guitar_v1_5, MIT-labeled weights SHA256 `59c8335517d1faf7d735fef29e061181d87b96385f2e9a08332791e2b64affd4`, frozen defaults, CPU Torch semi-CRF.
- Input-only WAV, no score, notes, or string labels supplied at inference.

## Fixed diagnostic results

Eight original procedural basic-note tests and eight controlled mixes using four independently recorded isolated guitar notes (one/double-string unison, reattack, independently released overlap), 13 reference events per set. Match each event one-to-one by pitch and onset within 100 ms; offset additionally within max(50 ms, 20% of reference duration). Exact-string metric also requires the recorded string/fret. Simultaneous multiplicity is measured at the center of each reference cell. Multiple notes in the same pitch class are not collapsed.

| Set / model | onset TP / FP / FN | onset F1 | offset F1 | two-string unison cells exact |
|---|---:|---:|---:|---:|
| Procedural / string-aware | 0 / 3 / 13 | 0% | 0% | 0/4 |
| Procedural / Tsumugi | 10 / 0 / 3 | 86.96% | 69.57% | 0/4 |
| Recorded-note controlled mix / string-aware | 0 / 13 / 13 | 0% | 0% | 0/4 |
| Recorded-note controlled mix / Tsumugi | 6 / 0 / 7 | 63.16% | 63.16% | 0/4 |

The new model's exact string/fret onset matches were 0/13 for each set. With an additional 50 ms minimum-duration filter, results remain 0% (string-aware FP 1 and 12, respectively), and Tsumugi is unchanged. Both fail all double-unison probes. Single-active cells: 0/9 for the new model in both sets, versus 9/9 and 6/9 for Tsumugi. Entire reference-cell sequences exact: 0/8, 4/8, 0/8, 3/8 in table order.

Recorded-mix quality control: the first extraction using RMS alone contained noise and clipping; discarded it rather than reporting it as valid evidence. Re-extraction used 80 ms windows / 10 ms hop and first window with expected labeled fundamental near the dominant spectral peak (±3%, relative maximum >.75, RMS >30% of peak accepted window); normalize over all 1.65 s of source, then mix at 0.32 level with 6 ms attack/8 ms fade, peak <.44. Source-note labels used only to prepare fixtures (not inference), and sources had near-expected fundamental after extraction. These controlled mix offsets are imposed, acoustic envelope differs, source starts may already be ringing; **not genuine simultaneous guitar playing or an independent acceptance test**.

Source attribution: [collegefishiesd/guitar-fretboard-notes](https://huggingface.co/datasets/collegefishiesd/guitar-fretboard-notes), revision a33a26243e88e7ccd4893bee30eac3219ec8bef8, CC BY-SA 4.0, four individually labeled acoustic notes (rows 14, 21, 60, 65). No source audio or derivatives are distributed here.

## Actual recorded chord sanity check

Existing 12 isolated basic-chord recordings from [severyn-k/isolated-guitar-chords](https://huggingface.co/datasets/severyn-k/isolated-guitar-chords), CC BY 4.0. Coarse pitch-class union, >=50 ms, no exact per-string/time annotations or evidence of training independence: new model 3/12 exact, 31 TP/16 FP/5 FN, F1 74.70%; prior Basic Pitch 11/12 exact, F1 98.63%; prior Tsumugi 7/12 exact, F1 89.23%. Do not equate with note-level accuracy or author's frame metrics.

## Decision

Do not use this checkpoint/adapter for production. No model integration or merge. Results are limited to tested inputs and this standalone adapter; cannot attribute the failure solely to the architecture. Independent real guitar with known strings, frets, attack and release (including same-pitch two-string unisons) remains necessary. The physically playable TAB optimizer does not prove actual string identity. Tsumugi remains the current stronger pitch baseline; it does not solve duplicate-pitch string multiplicity. No change to #157/#160 acceptance status.
