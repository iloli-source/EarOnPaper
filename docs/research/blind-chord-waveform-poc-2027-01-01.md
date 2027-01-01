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

### Iteration 5: diverse synthetic calibration (10:39 JST)
48 training clips (24 original + 24 independent waveguide), 24 validation clips, 24 new waveguide test clips, including 6 negative clips, distinct seeds. Threshold 0.60 selected only on validation (19/24 exact, F1 .965). Test: new mixed-domain model TP53 FP5 FN5, F1 .914, exact15/24, all true20/24. BP raw TP54 FP6 FN4, F1 .915, exact16/24, all true21/24. Zero/silence no longer crashes; 5/6 negative clips rejected, one noise clip falsely emitted MIDI48 by both BP and fusion. No improvement over BP overall and NOT a directly paired comparison with earlier failed 32-clip transfer set.

### Harkn official model evaluation
| Diagnostic dataset | TP | FP | FN | F1 | Exact | All true |
|---|---:|---:|---:|---:|---:|---:|
| Additive 15 defined voicings | 47 | 5 | 7 | .887 | 9/15 | 10/15 |
| Additive 18 random voicings | 30 | 20 | 33 | .531 | 3/18 | 6/18 |
| Waveguide 30 tonal + 2 negatives | 64 | 58 | 39 | .569 | 5/32 | 13/32 |

Not a reliable replacement. Direct TAB output does not compensate for missed/extra pitches. The 15-case favorable exact-set result did not generalize.

### Independent recorded-note evaluation (running)
[Meta Open Sound](https://github.com/facebookincubator/Meta-open-sound), pinned commit `a35af6ccc89efbb119778d41d12db03ecafb3889`; [catalog and license](https://github.com/facebookincubator/Meta-open-sound/blob/a35af6ccc89efbb119778d41d12db03ecafb3889/catalog.json) identifies steel/nylon guitar isolated notes as CC0-1.0 public domain. Downloaded only 34 individual note samples from those instrument folders (OGG copies, not songs), assembled 30 diagnostic mixtures with exact isolated stems using standard-tuning string/fret voicings; includes octave-doubling and weak/strummed cases. These are real individual guitar recordings digitally mixed, not live multi-string guitar recordings, so shared body/string coupling, live articulation, and microphone dynamics still need user-provided real performances. No external music or copyrighted recordings were fetched. No training labels passed during evaluation. The frozen original and diverse models, BP raw/default/full-postfilter and Harkn are tested on identical fixtures. Waveform extraction also compared using 74 additional independent note takes covering all 37 MIDI pitches for steel+nylon (different attack/velocity layers, no shared test file), using fixed NNLS threshold .25 selected previously. No calibration on test mixture truth; note stems are used only for objective SI-SDR after inference.

Reproduce from `spike/ear-pipeline`:
```sh
python bench/fetch_cc0_diagnostic_samples.py --cache /tmp/cc0-guitar
python bench/bench_real_sample_chords.py --cache /tmp/cc0-guitar --output-dir /tmp/recorded-chords
EARPIPE_FORBID_NET=1 EARPIPE_BP_PYTHON=/path/to/basic-pitch/python python bench/bench_recorded_sample_eval.py --case-dir /tmp/recorded-chords --original-model /tmp/fusion/fusion-results.json --diverse-model /tmp/diverse/diverse-results.json
OPENBLAS_NUM_THREADS=1 python bench/bench_recorded_sample_separation.py --cache /tmp/cc0-guitar --case-dir /tmp/recorded-chords
```

### Recorded-note blind results (10:43 JST, 30 mixtures, 108 true pitches)
| Method | TP | FP | FN | F1 | Exact | All true |
|---|---:|---:|---:|---:|---:|---:|
| BP raw | 106 | 19 | 2 | .910 | 14/30 | 28/30 |
| BP default | 105 | 22 | 3 | .894 | 14/30 | 27/30 |
| BP full postfilter | 98 | 6 | 10 | .925 | 16/30 | 20/30 |
| Original fusion | 80 | 0 | 28 | .851 | 12/30 | 12/30 |
| Diverse fusion | 84 | 0 | 24 | .875 | 13/30 | 13/30 |
| Harkn | 88 | 15 | 20 | .834 | 9/30 | 15/30 |
| Independent recorded-take template NNLS | 96 | 22 | 12 | .850 | 11/30 | 20/30 |

Steel samples: original fusion exact11/15 vs BP raw 2/15 and BP filtered 7/15, but nylon: original fusion exact1/15 vs BP raw 12/15 and filtered 9/15. Severe instrument-domain variance: don't indiscriminately suppress BP notes. Neither fusion model improves over best existing comparator across the two guitars. Missing true notes matters more than a cosmetic zero-FP result.

Independent recorded-take NNLS waveform separation on 94 correctly recognized pitches in 28 polyphonic mixtures (conditioned on recovered notes, not supplied target pitches): 90/94 improved vs mixture; median SI-SDR improvement +10.0 dB, median absolute SI-SDR +5.4 dB, worst absolute -10.5 dB, worst improvement -3.6 dB. 12 missed pitch targets and 22 false detections from entire suite are excluded from paired waveform-quality statistic; two already-isolated single notes have near-perfect mixture SI-SDR and small reconstruction errors cause huge relative dB reductions. This demonstrates partial real-recorded-note waveform recovery, not general audio separation nor reliable TAB. Mutually cancelling/identical waveforms are still not physically identifiable.

### Third independent recorded guitar transfer (running)
[FreePats Spanish classical guitar](https://freepats.zenvoid.org/Guitar/acoustic-guitar.html) recorded in 2008, CC0 public-domain dedication, FLAC archive 2019-06-18, SHA-256 `903916921a21662d2237ade7f0e98e55de93cb7b86da219e4e10f4ad385b8f5e`. Extracted only isolated note samples and metadata (no songs), exact named pitch files without pitch shifting; recording is not per-string and only pitch-set inference is scored. Test fixtures generated from these notes, include new random diagnostic voicings. Now that Meta results are exposed, use Meta 20 mixes for learning and 10 grouped validation (each voicing kept on one side across both timbres). Calibrate a new lightweight fusion with raw/filtered BP votes, previous fusion votes and independent recorded-note templates. FreePats is not used in calibration or model fitting. Compare against all frozen methods on the identical new inputs. Script `bench_freepats_transfer.py`. True simultaneous live guitar recordings remain a separate necessary validation.

### Third guitar (10:46 JST): independent CC0 FreePats note mixes, 24 clips / 90 pitches
| Method | TP | FP | FN | F1 | Exact | All true |
|---|---:|---:|---:|---:|---:|---:|
| BP raw | 89 | 29 | 1 | .856 | 2/24 | 23/24 |
| BP full postfilter | 85 | 14 | 5 | .899 | 8/24 | 20/24 |
| Original fusion | 77 | 0 | 13 | .922 | 13/24 | 13/24 |
| Diverse fusion | 80 | 0 | 10 | .941 | 15/24 | 15/24 |
| Calibrated NNLS | 88 | 37 | 2 | .819 | 4/24 | 22/24 |
| New Meta-calibrated voting fusion | 86 | 15 | 4 | .901 | 9/24 | 21/24 |

Meta validation for new voting fusion 6/10 exact, F1 .928, threshold .70 selected before FreePats testing. New diverse fusion exact-set wins in this domain, but still drops 10 true pitches. Voting fusion retains more true pitches at a cost of false positives. The original design goal is BOTH exact set and high recall, not choosing a score that hides one failure. All tests are mixtures of real recorded individual notes, not actual simultaneous chords; no retuning on the FreePats test.

### End-to-end timing and playable TAB diagnostic
The independent recorded-sample NNLS predictions were converted into note events from their own estimated WAV envelopes (12 ms RMS window, 10% attack/4% tail thresholds; reference envelopes used only for evaluation), snapped to a fixed 120 BPM diagnostic grid (no tempo inference), and passed to strict MusicXML TAB. On 30 Meta mixes: pitch + onset ±50 ms TP93 FP25 FN15, F1 .823, exact pitch/onset 11/30. 24/30 yield strict playable TAB MusicXML; six rejected rather than inventing unplayable fingerings or modifying source pitches/durations. Exact pitch/onset and playable both 11/30. Acoustic envelope duration is not a verified musical note duration, and these clips contain only one chord/strummed event, not full passages. `bench_waveform_to_playable_tab.py`.

### Live single-chord data candidate
Freesound SpeedY [CC0 C thick strings](https://freesound.org/people/SpeedY/sounds/8470/), [C thin](https://freesound.org/people/SpeedY/sounds/8471/), [G thick](https://freesound.org/people/SpeedY/sounds/8501/), [G2 thin](https://freesound.org/people/SpeedY/sounds/8498/), [E minor thin](https://freesound.org/people/SpeedY/sounds/8494/), [Asus4 thin](https://freesound.org/people/SpeedY/sounds/8460/), [C full](https://freesound.org/people/SpeedY/sounds/8468/). Each is a single isolated basic chord performance with strings described (full C conventional voicing inferred). Retrieve only the publicly served preview URLs from the official pages; do not bypass the sign-in required for original files. Pitch reference is inferred from author's string description and standard open tuning, not independently recorded stems. No songs or protected music.

### Simultaneous live strum diagnostic — CC0 public previews (10:48 JST)
7 author-described isolated open chord recordings, selecting first substantial attack and fixed 2.0 s window without pitch inspection. 6 explicitly described string-subset examples + full C expected conventional voicing. Ground truth is inferred from author labels rather than independent per-string stems, so the apparent errors could include reference disagreement, sympathetic strings or noisy/MP3 preview artifacts; this is not a gold-standard benchmark. Source manifest records exact public URL, hash, CC0. No tuning to this set.
| Method | TP | FP | FN | F1 | Exact | All true |
|---|---:|---:|---:|---:|---:|---:|
| BP raw | 19 | 12 | 4 | .704 | 2/7 | 4/7 |
| BP full postfilter | 19 | 9 | 4 | .745 | 2/7 | 4/7 |
| Original fusion | 18 | 5 | 5 | .783 | 1/7 | 3/7 |
| Diverse fusion | 19 | 7 | 4 | .776 | 2/7 | 4/7 |
| Calibrated NNLS | 18 | 9 | 5 | .720 | 1/7 | 3/7 |
| Meta-calibrated vote | 19 | 7 | 4 | .776 | 2/7 | 4/7 |

On 6 explicit string-subset references, BP raw/filtered, diverse and vote all exact2/6, original fusion and NNLS exact1/6. The C thick-string reference C3/E3/G3 and G thick G2/B2/D3 were correctly identified by diverse fusion; additional live chord conditions fail. The user’s actual guitar recording with exact pressed string/fret labels and isolated per-note references is now the next meaningful evidence gate. Blind waveform identity does not imply arbitrary real recording accuracy. No product integration or merge.

Reproduction for live sources: `python bench/fetch_live_cc0_chords.py --manifest docs/research/cc0_live_chord_sources_20270101.json --source-dir /tmp/live-source` (run from correct working directory, adjust relative manifest path). Then `bench_cc0_live_chords.py` and `bench_cc0_live_vote.py` with the existing calibration and model result directories. Detailed case-level diagnostic metrics and metadata: `docs/research/blind-chord-poc-results-20270101.json`. No audio files committed.
