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
