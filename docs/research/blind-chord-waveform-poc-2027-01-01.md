# Blind chord recognition and note-wise WAV PoC (2027-01-01)

## Decision gate
Not solved. A mixture with no supplied pitch list or aligned MIDI must recover the exact pitch set, including low-amplitude notes sharing harmonics with other notes. A method requiring the true pitch sequence does not satisfy the gate. Truly identical waveforms with different underlying interpretations cannot be uniquely identified.

## Reproduction
From `spike/ear-pipeline`:
```sh
OPENBLAS_NUM_THREADS=1 python bench/bench_blind_chords.py --output-dir /tmp/chords
EARPIPE_FORBID_NET=1 EARPIPE_BP_PYTHON=/path/to/isolated/basic-pitch/python OPENBLAS_NUM_THREADS=1 python bench/bench_blind_bp.py --case-dir /tmp/chords
OPENBLAS_NUM_THREADS=1 python bench/bench_blind_chord_variants.py --output-dir /tmp/chords
OPENBLAS_NUM_THREADS=1 python bench/bench_harmonic_peaks.py --output-dir /tmp/chords
EARPIPE_FORBID_NET=1 EARPIPE_BP_PYTHON=/path/to/isolated/basic-pitch/python OPENBLAS_NUM_THREADS=1 python bench/bench_blind_fusion.py --output-dir /tmp/fusion
```
All WAVs are original generated diagnostic string plucks, not songs or recordings. No external music or target MIDI supplied. Separate calibration templates and development/holdout seeds. Basic Pitch 0.4.0 TFLite executed with its isolated Python environment. Tests are pitch-set presence over one clip, NOT duration/onset event F1, NOT the July real-recording benchmark. No comparison to real recordings yet.

### First independent holdout, 15 clips / 54 pitches
| Method | TP | FP | FN | F1 | Exact set | All true pitches (FP allowed) |
|---|---:|---:|---:|---:|---:|---:|
| Basic Pitch raw | 52 | 14 | 2 | .867 | 7/15 | 13/15 |
| Existing default postprocess | 52 | 20 | 2 | .825 | 4/15 | 13/15 |
| Existing opt-in full postfilter | 48 | 5 | 6 | .897 | 8/15 | 10/15 |
| Blind independent template NNLS | 47 | 6 | 7 | .879 | 6/15 | 9/15 |
| Harmonic peak + template union | 49 | 8 | 5 | .883 | 5/15 | 10/15 |

Raw BP recognizes more true pitches, but also too many overtones. Full postfilter improves precision while deleting real notes. The new approach does not yet beat the existing best exact-set rate.

The NNLS method estimates amplitudes of simultaneously present pitches by non-negative least squares against independently generated calibration spectra, then jointly fits STFT frames and masks the mixed complex spectrum. It emits single-note WAV estimates for every predicted pitch (no reference note list). On 47 recovered true pitches, median SI-SDR improvement vs unseparated mixture was +8.0 dB, minimum -57.4 dB; conditional on recovered pitches, so misses are excluded. Output quality is inconsistent and NOT proof of successful general waveform separation. Some estimates are worse than mixture.

### Iteration 2: multi-window whitening and thresholds
Development-only optimization: F1 .944 exact 12/15. New seed 34519: F1 .822 exact 5/15, all true 8/15. Does not generalize; do not adopt. Comparison with original method on the same seed below.

### Iteration 3: physical harmonic-series peaks (no extra training)
High-resolution FFT in separate windows; pitch/detuning/inharmonicity grid fits low and high partials, independently matched peak energy used to choose pitches; union with template method selected only on development seed. Reuse of initial two holdout seeds is diagnostic; last seed 61843 is new.
| Holdout seed | Original template F1 | Original exact | Peak+template F1 | Peak+template exact | Original all true | Peak+template all true |
|---|---:|---:|---:|---:|---:|---:|
| 8273 | .879 | 6/15 | .883 | 5/15 | 9/15 | 10/15 |
| 34519 | .926 | 9/15 | .919 | 7/15 | 11/15 | 12/15 |
| 61843 | .897 | 6/15 | .927 | 9/15 | 9/15 | 12/15 |
| Pooled | .901 | 21/45 | .910 | 21/45 | 29/45 | 34/45 |

Pooled original TP145 FP15 FN17; peak+template TP151 FP19 FN11. Recovering more true pitches is useful but extra detections leave exact-set accuracy unchanged. System is not ready to generate reliable TAB from unknown mixed recordings. These three seeds use the same predefined chord pitch sets, varying the audio realization; different random voicings are a stronger test.

### NoteSep
Primary paper: https://arxiv.org/html/2609.29071v1 ; code: https://github.com/ben2002chou/notesep ; official model weights: https://huggingface.co/ben2002chou/notesep .
NoteSep uses harmonic/percussive decomposition, conditioned U-Nets with cross-stream attention, and joint allocation of mixture energy across notes using estimated magnitude, phase and harmonic proximity. It requires a temporally aligned score, so oracle separation cannot establish blind recognition. Code AGPL-3.0-only; separate weights license not explicit in model card. No model weight download/execution or product integration. A score-proposal stage cannot be assumed correct; false-candidate rejection and missing notes remain separate tests.

### Next experiment
Small calibration classifier combining BP confidence, physically matched peak evidence and independent spectrum-template strength. Random fret voicings with disjoint seeds for train/validation/test, no songs or large-scale training. Do not tune on test. Additional real-guitar validation requires authorized diagnostic recordings with isolated reference stems or known ground-truth pitches. Do not conflate exact pitch sets with correct durations or playable timing.

### Iteration 4: small-data calibration (10:28 JST)
24 training clips, 12 validation clips, 18 disjoint random-voicing test clips (different seeds, domain parameter); all same underlying additive-pluck synthesizer, pitches restricted to MIDI 40–76 in both model and comparators. Logistic regression combines frozen Basic Pitch confidence, harmonic peaks from independent windows, lower-harmonic conflicts and template estimates. Validation selected threshold 0.45 (9/12 exact, F1 .970); test was only evaluated after selection.

| Method, same 18 unseen clips | TP | FP | FN | F1 | Exact set | All true |
|---|---:|---:|---:|---:|---:|---:|
| BP raw | 62 | 10 | 1 | .919 | 10/18 | 17/18 |
| BP default | 62 | 12 | 1 | .905 | 11/18 | 17/18 |
| BP full postfilter | 62 | 4 | 1 | .961 | 14/18 | 17/18 |
| Small-data fusion | 62 | 1 | 1 | .984 | 16/18 | 17/18 |

Meaningful reduction in spurious notes against the best existing comparator, not a recall improvement. Missed MIDI 64 in case 8; spurious MIDI 42 in case 16. Full exact set rate 88.9%; no verified real audio or note-level timing. Separate model-transfer stress test running with independent digital waveguide synthesis, body resonance, reverb and noise. Keep calibration frozen; do not tune against its outcomes.

## New research pass (10:30 JST)
- [VESPA, 2026-12-08](https://arxiv.org/abs/2612.13907) ([code](https://github.com/Junst/VESPA), MIT; [weights](https://huggingface.co/solbon1212/vespa), CC BY-NC 4.0): no external score, jointly predicts active voice count, pitch tracks and separate waveforms. Frozen M0TET pitch slots guide a 3.6M mask head. Singing ensembles only, up to five singers; 8.6 dB per-voice mean in abstract/model card, HTML abstract says 8.9 dB (version discrepancy). Use method concepts rather than non-commercial weights. Does not prove guitar-polyphony performance.
- [M0TET, 2026-12-05](https://arxiv.org/abs/2612.08680) ([code](https://github.com/Junst/M0TET)): multi-scale pitch-quantized STFT, phase-difference channels, pitch/activity/timbre slots with contrastive separation. F1 .813 on held-out choir corpus, .850 jaCappella, 50-cent metric; not note-exact chord score. Adapt the slot/temporal idea to six guitar strings, not direct adoption.
- [Randomized Scores and Diverse Timbres, 2026-10-08](https://arxiv.org/abs/2610.11197) ([code](https://github.com/Haiwen-Xia/randomscore-amt)): Peking/Tsinghua/CUHK research, independent diversity of note events and timbres; more timbre diversity improved transfer, although benefits modest and domain-dependent with strong offline training. Supports training on original diagnostic patterns and diverse sound production rather than collecting many songs. Real audio remains essential for domain confirmation.
- [Harkn Orchestra](https://huggingface.co/DavidAkh/Harkn-Orchestra) (MIT model and bundled source, snapshot ba304baff4f8f0c9362168ad67b95a30a8f6170d): independent developer report, not peer-reviewed. 8.7M parameters, trained on self-created guitar simulator, reported 4,949 held-out synthetic clips pitch F1 93.2%, TAB F1 89.9%, perfect clips 50%. Actual guitar single notes pitch 55/60; string-fret results on card internally inconsistent (20/60 reported as 54%); only one note output 41/60, real chords untested. Test locally on same diagnostic inputs, no user audio upload. Weight SHA-256 f704b8d3e266ebacced632e9e0615afc9de73df5625de66f8bc02ba490b969aa, 34,756,120 bytes expected. Do not call the model proven based on the card.

### Transfer stress test: failed (10:31 JST)
Frozen iteration-4 weights applied, without retuning, to a separate digital-waveguide string synthesizer (30 new diagnostic chord clips, 15 with shared room reflections and noise; plus exact silence and broadband noise). The underlying sound model differs from training. On the 30 tonal mixes: BP raw TP95 FP23 FN8, exact12/30; fusion TP97 FP64 FN6, exact6/30, F1 .735. Broadband noise produced all 37 possible pitches from fusion, and exact silence raised an IndexError (BP correctly returned no notes for both). This invalidates any general breakthrough claim. Add silence handling, negative examples and diverse acoustic training, then use fresh seeds and a genuinely separate model. Code `bench_blind_fusion_transfer.py`. Do not exclude the error or noise case when assessing production safety. Real guitar remains untested.

### Further experiments (running)
- `bench_blind_fusion_diverse.py`: adds disjoint digital waveguide train/validation clips, silence/noise negatives and absolute/global spectrum features; test with separate seed, stronger room/noise/nonlinearity. Original acoustic-domain calibration retained. No earlier transfer labels used to fit.
- `bench_harkn_chords.py`: downloaded exact MIT release weights, verified SHA-256 against LFS pointer; verified MLX CPU 0.33.0. Runs official inspected inference code with networking disabled, only against original generated diagnostic mixes. Evaluate on same holdouts. No protected music or external audio sent.
