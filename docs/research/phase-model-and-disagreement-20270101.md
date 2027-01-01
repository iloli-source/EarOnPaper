# Independent phase-aware detector and disagreement experiments (2027-01-01)

Issue #155 / draft PR #156. No production changes or merge. **Not a claim of reliable automatic transcription.**

## New evidence: SoundShed PolyNoteDetector

[Upstream documentation](https://github.com/webprofusion/soundshed-guitar/blob/b25ed1153a15af84e352243d363116b9448a2c4b/docs/fx-library.md#polyphonic), AGPL-3.0; upstream 2026-11-16 evaluation reports recall 84%, precision 87% at onset tolerance -30/+100 ms for 6,536 notes from a held-out GuitarSet player (mostly chords); recall 74–75% for five/six-note chords, and 69% recall / 87% precision for electric DI. Not chord exact-match and not our independent evaluation. The implementation uses four input windows, phase-reassigned spectrum, shared per-note harmonic/neighbor model, sounding/attack heads. This is genuinely different from simple frequency subtraction.

For external research only, fetched pinned source files and generated weight data, not upstream audio or tabs. Built outside EarOnPaper, no third-party source/weights in this PR. Compiler: g++ -O3 -msse3 -std=c++20, include core/src; compile PolyNoteDetector.cpp, PolyNoteModel.cpp, PolySpectrum.cpp and a small external command wrapper. Wrapper takes little-endian mono float32 file and sample rate, uses PolyNoteDetector::Prepare(rate, poly_note_model::Model()), SetLowestNote(40), SetThresholdDb(-60), Process in 256-sample blocks, outputs CSV event type (0 start, 1 stop, 2 bend), MIDI, event time seconds. Optional two extra arguments set startThreshold and soundingThreshold. Default published onset/sounding thresholds compared with .75/.65 and .65/.55 on the two old test collections; all exceed our total FP cap of 30, default retained (highest exact match fallback). Candidate sets are collated only in previous test comparison range MIDI 40–76; out-of-band counts are reported separately. Event-level timing counts include any extra or repeated starts. No claim of licensing suitability for product integration.

Other reviewed sources: [TU Berlin guitar string separation](https://www.tu.berlin/en/ak/event-details/events/event/019fcbb3-616e-7701-9470-ce89a39b8206) reports 8.08 dB SDR with ground-truth annotations, not blind identification; [PitchNet](https://github.com/SessionLoops/PitchNet/blob/master/docs/polyphonic-editing.md) uses iterative multi-F0 and learned note filtering then pitch-informed NMF; [AutoTranscriber](https://github.com/GuyueHermit/AutoTranscriber) describes iterative harmonic subtraction, which can remove true upper notes; [AutoTab v2](https://github.com/chessfromthefuture/autotabv2) reports only 0.62 pitch F1 on two likely training excerpts, license not confirmed. No external protected recordings were fetched.

## Direct pitch learning

108 distinct CC0 Meta single-note takes from two instruments previously observed; 1,800 diagnostic mixtures including noise negatives, amplitude/attack/decay/EQ and cents-level tuning augmentation, four time-window log-spectrum features, MLP directly predicts note sets independent of Basic Pitch. Tested two BCE positive weights and validation-selected thresholds on previously observed FreePats classical guitar 24 mixtures. Frozen blind test: 24 fresh diagnostic mixes of 38 isolated [Karoryfer Emilyguitar](https://github.com/sfzinstruments/karoryfer.emilyguitar/tree/b4920dc662fd9cad6dcaccdeecffdd91c8725d8c) CC0 electric guitar recorded samples (exact SFZ root pitches, no pitch-shifted test source). Training/validation vs test SHA intersection 0; no real songs. The two weights and both threshold choices failed to improve Basic Pitch: precision/recall F1 .719–.779 vs .823, 8–14 missed true pitches vs 0. Do not adopt.

## Fixed candidate comparison (pitch-set only)

| Dataset | Basic Pitch exact / all true | SoundShed exact / all true | Both agree exact / all true | Union exact / all true |
|---|---:|---:|---:|---:|
| Earlier Meta 30 | 14/28 | 17/28 | 21/26 | 11/30 |
| Earlier FreePats classical 24 | 2/23 | 10/23 | 14/22 | 2/24 |
| Earlier third velocity Meta 24 | 7/18 | 6/17 | 8/14 | 3/21 |
| Earlier simultaneous live CC0 previews 7 | 2/4 | 3/4 | 4/4 | 2/4 |
| New Emily electric 24 | 6/24 | 10/22 | 19/22 | 2/24 |

Each row gives numbers of clips, not note percentages. Live previews reference is author-described voicing, not independently verified truth. The other rows are digitally mixed individual recorded notes, not actual joint performances. The Emily comparison yields TP/FP/FN 72/31/0 (BP), 70/16/2 (SoundShed), 70/3/2 (intersection) and 72/44/0 (union). The union is candidate recall only, **not a suitable final score**. Prefer retaining disagreements explicitly, never silently discard a real note. On Emily, SoundShed detected 50/72 within ±50 ms (event F1 .633) and 66/72 within ±100 ms (.835); 22 predicted scores fit the strict timing/fingering model, 10 exact pitch sets and feasible. No repeated start events there. Earlier Meta 30 repeated starts 8; earlier third velocity Meta 24 repeated starts 7. Low threshold settings recover almost no additional true notes while adding many false positives.

## Reproduction

From spike/ear-pipeline use the existing Basic Pitch isolated venv and CPU settings as in earlier reports. With local verified CC0 sources and the separately built SoundShed wrapper:
- bench_direct_pitch_learning.py --root <working directory>
- bench_external_poly_detector.py --root <working directory> --exe <external wrapper>
- bench_candidate_agreement.py --root <working directory>
- bench_disagreement_resolver.py --root <working directory> --exe <external wrapper>

Results include source fingerprints and case-level metrics, no audio/weights/vendor code committed.

## New held-out Fender clean electric guitar: disagreement resolver

The two models' union can contain missing or extra notes; evaluate candidate-generation errors separately from filtering errors. A regularized logistic model estimates whether disputed notes are real, using time-varying NNLS spectral strength, overlap, residual, and both predictors' agreement. Common notes remain unchanged. Train on 54 previously used Meta clips (30 + 24), 66 disputed note candidates; threshold choices learned on 48 old FreePats/Emily clips. No training or threshold selection on the new guitar.

Independent [FSBS Fender clean bridge small bank](https://freepats.zenvoid.org/ElectricGuitar/clean-electric-guitar.html), CC0 dated 2026-08-07; 10 distinct isolated samples with their exact SFZ root pitches and string labels, 24 new chord sets assembled with at most one note per string and fixed new seed 562789. Archive SHA-256 07c8cdf94dc9b4875ff6c43e51440d84f939a45530060c0761093a56d4a1f032. Zero source hash overlap with training and validation. Digitally mixed, repeated sample reuse across clips, not real simultaneously played strings.

| Method | TP/FP/FN | Exact /24 | All true /24 | Static playable /24 |
|---|---:|---:|---:|---:|
| BP raw | 82/17/7 | 9 | 17 | 20 |
| SoundShed | 87/14/2 | 11 | 22 | 22 |
| Candidate union | 87/23/2 | 6 | 22 | 17 |
| Intersection | 82/8/7 | 13 | 17 | 23 |
| Resolver exact threshold .90 | 83/8/6 | 13 | 18 | 23 |
| Resolver recall threshold .35 | 87/17/2 | 9 | 22 | 19 |

Static playability checks simultaneous pitch set only, not original fret/string identity, timing or waveform. Pitches missing from candidate-generation union: B3 in sample 16, E4 in sample 20. The exact resolver loses four more true notes; the recall resolver loses none from the union but introduces three more false pitches than SoundShed alone. False pitches on simplified harmonic positions: BP 17, SoundShed 13, union 22, intersection 8, resolver exact 8, resolver recall 16. Thus SoundShed is the strongest recall-oriented single predictor on this new domain and is a useful independent source of hypotheses, but the trained disagreement classifier is **not** a reliable improvement. Do not adopt as replacement. Neither "union" nor "intersection" proves correct final transcription. Existing issue #147/#149 remains unresolved, including same-pitch retriggers and other nonharmonic errors. Need independently annotated jointly played guitar, not further tuning exposed diagnostic clips.

## Full pre-threshold posterior fusion (new archtop holdout)

The two missing FSBS true pitches do have pre-threshold SoundShed responses (B3 case16 sounding max .779 / attack max .890; E4 case20 sounding max .810 / attack max .495). Test raw per-note time probability features rather than only the discrete candidate union. Separate external AGPL diagnostic wrapper exposes per-note sounding and start probabilities at 128-sample intervals (CSV time seconds then pairs sounding/attack for MIDI 40–76, no vendor sources or weights included). Regularized logistic model on all 37 pitches, with maximum, quantile, sustained fraction, onset window, lower harmonic timing correlation and discrete BP/SoundShed flags. Fit 54 old Meta mixes, choose thresholds .85 (exact) and .65 (recall constraint) on 48 old FreePats/Emily clips. No correct target pitches supplied at inference. FSBS is retrospective only, not a fresh test.

New independently held-out [Shinyguitar archtop](https://github.com/sfzinstruments/karoryfer.shinyguitar/tree/57243cca85277dbcc120ce17c6178032f93c80f3) CC0, microphone recorded isolated samples, 41 exact SFZ root note files, 24 new feasible mixed chord sets, 80 true notes. All 41 source SHA-256 values disjoint from Meta, FreePats, Emily, FSBS. No actual songs downloaded. Digital mixtures with exact generated ground truth, not jointly played strings.

| Method | TP/FP/FN | Exact /24 | All true /24 | Harmonic FP |
|---|---:|---:|---:|---:|
| Basic Pitch | 80/38/0 | 4 | 24 | 36 |
| SoundShed | 67/38/13 | 4 | 13 | 29 |
| Union | 80/57/0 | 1 | 24 | 46 |
| Soft exact .85 | 64/12/16 | 9 | 11 | 12 |
| Soft recall .65 | 68/21/12 | 9 | 14 | 20 |

**Not an improvement suitable for adoption.** Exact matches increase, but soft fusion suppresses real bass notes: every miss is MIDI 40, 42 or 45, not a harmonic of any lower permissible fundamental (standard tuning lowest E2/MIDI40). This is clear domain shift: reject automatic deletion based on a conflicting model probability. In retrospective FSBS both soft models still miss both candidate-generation-missing targets, and total FN rises from SoundShed 2 to 6. No recovery of missing notes outside union. The fix is not completed. Preserve this negative result, not an unrestricted threshold sweep.

Reproduce via bench_soft_posterior_fusion.py --root <working directory> --exe <external event wrapper> --post-exe <external posterior wrapper> with the same local verified CC0 sample dependencies and BP environment. Dataset manifest and individual cases in soft-posterior-results-20270101.json. No audio or third-party AGPL code/weights committed.

## Physical veto guard (fixed rules, new Gretsch holdout)

Frozen, deliberately no-learning comparison: standard guitar E2 is MIDI40, so no integer harmonic of an allowed lower note can be below MIDI52. Preserve BP candidates <52 in otherwise common/SoundShed sets; alternatively only suppress disputed notes when both models agree on an integer-harmonic-compatible lower note. Retain such disputed notes as explicitly ambiguous for review. These are conservative diagnostics, not theorems that a detected bass note is real; subharmonics, intermodulation, detuning, noise and mixed instruments remain possible.

New independent [Black And Green Guitars Gretsch](https://github.com/sfzinstruments/karoryfer.black-and-green-guitars/tree/b3b3249d37dc977a1a297bd2dc053e6d9b6b805c), license CC0, 63 distinct isolated ordinary picked samples (SFZ pitch_keycenter, not octave-up filenames), zero SHA overlap with six preceding sets. 24 digital mixtures/70 true pitches, new random seed 675817; 2 clips have five or six simultaneous true pitches. No labels provided to detectors.

| Method | TP/FP/FN | Exact /24 | All true /24 | Harmonic FP |
|---|---:|---:|---:|---:|
| BP | 65/21/5 | 11 | 19 | 17 |
| SoundShed | 69/7/1 | 17 | 23 | 6 |
| Union | 69/27/1 | 9 | 23 | 22 |
| Intersection | 65/1/5 | 19 | 19 | 1 |
| Guarded common | 65/2/5 | 18 | 19 | 1 |
| Guarded SoundShed | 69/8/1 | 16 | 23 | 6 |
| Parent veto | 67/7/3 | 16 | 21 | 2 |

No new reliable improvement: bass guard adds one false pitch (MIDI46) and saves no new true notes in this domain. Parent veto reduces harmonic-position FP from 6 to 2 vs SoundShed; it also loses two additional true pitches and adds four nonharmonic FP. 22 disputed harmonic-position candidates, of which 2 are genuine notes and 20 false; automatically discarding all is not safe. The two five/six-note cases are not solved exactly by any rule; the shared missing high note MIDI71 is entirely absent from the union. SoundShed has the best true-note recall, still not adequate proof of arbitrary mixed chord recognition. Intersection's higher exact score hides missing true notes. No threshold retuning on exposed holdouts, no integration or merger. This completes this round of isolated-note mixture tests; the next decisive validation needs independently annotated live simultaneous guitar diagnostic audio and comparison of genuinely different models. Reproduction: bench_physical_veto.py --root <working directory> --exe <external event wrapper>, with local BP environment; results and exact source manifest in physical-veto-results-20270101.json. No audio or external vendor code/weights committed.
