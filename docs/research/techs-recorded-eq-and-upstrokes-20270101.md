# Independently captured string MIDI + attack direction checks (#155, 2027-01-01)

## New audio source — real chord exercises, not song recordings

Hegel Pedroza et al., [Guitar-TECHS, ICASSP 2025](https://guitar-techs.github.io/), [original dataset](https://zenodo.org/records/14963133), CC BY 4.0. The direct Zenodo ZIP was unavailable, but the [Guitar Chord Mix mirror](https://huggingface.co/datasets/ryangowe/guitar-chord-mix), pinned revision `4448053ced18e67a9f66bfab47ac2de3cc0b4521`, provides 22.05 kHz mono PCM and per-string note MIDI JAMS. Original authors used a Fishman Triple Play Connect multitrack MIDI pickup alongside recorded audio. The mirror converts that information to JAMS; original archive cross-validation is unavailable, and occasional trigger artifacts are possible. No unrelated music excerpts were downloaded.

Before inference selected all first ten consecutive fixed four-second cells of P1/P2 Set1_maj, Set4_maj, Set2_m7, Drop3_m7, eight files, 80 windows. Each cell is cropped from fixed start to start+3.75s, no reference-driven crop or key. There are 288 labelled unique pitches with at least .20 sec overlap in a window; 33 very short reference events excluded before evaluation (not proof that they are all glitches). No sample discarded, including atypical 2/5/6-pitch windows (nominal exercises have 3/4 pitches; extra MIDI values within a window are not necessarily simultaneous). Retain intended start/end times in result JSON. Both models receive anonymously named WAVs, no MIDI, no string index, no chord name, note count or key. All output sets restricted to MIDI 40–88 for standard guitar. A fixed first-order 180 Hz high-pass tests whether reducing bass dominance helps. No thresholds adjusted to this set. Batch BP uses same TFLite model, onset .5, frame .3, confidence .15, minimum .05 sec as the product worker. SoundShed default standalone model; AGPL code/weights excluded from repo.

| Model | TP | FP | FN | F1 | exact | all true present |
|---|---:|---:|---:|---:|---:|---:|
| Basic Pitch | 280 | 148 | 8 | .782 | 17/80 | 73/80 |
| SoundShed | 278 | 34 | 10 | .927 | 46/80 | 71/80 |
| Both agree | 278 | 7 | 10 | .970 | 65/80 | 71/80 |
| Both agree, high pass | 279 | 10 | 9 | .967 | 63/80 | 72/80 |
| SoundShed, high pass | 279 | 35 | 9 | .927 | 45/80 | 72/80 |
| SoundShed + agreed high pass candidates | 279 | 39 | 9 | .921 | 44/80 | 72/80 |

**Direct harmonic-overlap test.** In 20/80 windows, independent string MIDI labels confirm that a higher reference note overlaps a lower note on another string by at least .20 sec, and the pitch frequency ratio is within .025 of an integer >= 2 (equal-tempered frequency criterion; this is not direct measurement of exact partial phase). All 20 such upper pitches detected by both existing models and their intersection; 12/20 full pitch-set exact in intersection (one extra pitch total, remaining cases have omitted other pitches). Highpass agreement: 13/20 exact, 20/20 target higher pitches. This is demonstrable evidence that pitch identity can be recovered despite near-coincident harmonic frequencies in these recordings, not universal identifiability or recovery of each original waveform. P1 agreement 139 TP / 6 FP / 10 FN, 26/40 exact; P2 139 TP / 1 FP / 0 FN, 39/40 exact. Model performance varies strongly with player or hardware. No guarantee model pretraining excluded Guitar-TECHS (training provenance incomplete). No threshold changes, production changes or claim of completion.

## Paired 5/6-pitch attack-direction diagnostic

Same OGCP project as previous downstroke study, all 30 five- and six-pitch intended fret shapes, new upstroke take 002 vs old downstroke take 001, same chord/position, exact JAMS fretboard checked. Actual recordings, but intended frets rather than independent string capture. Only isolated chord samples from pinned public project. Reference contains 165 pitches, equal per-string except low E 15 vs other strings 30. This tests attack direction *and take variation*, not randomized causal intervention. Two-second window after first loud onset as before, same 180Hz filter as Guitar-TECHS.

| Model | TP | FP | FN | exact |
|---|---:|---:|---:|---:|
| Down BP | 129 | 10 | 36 | 8/30 |
| Down SoundShed | 124 | 19 | 41 | 5/30 |
| Up BP | 134 | 10 | 31 | 9/30 |
| Up SoundShed | 147 | 13 | 18 | 15/30 |
| Up SoundShed HP | 148 | 12 | 17 | 15/30 |
| Up SoundShed + agreed HP candidates | 149 | 13 | 16 | 15/30 |
| Up raw union | 151 | 18 | 14 | 13/30 |

SoundShed's highest string intended misses fell from 24/30 to 3/30 and second highest 10/30 to 1/30. The low strings had some additional misses. This corroborates that high-string omissions of downstrokes are recording/performance-dependent. Higher-weighted treble alone does not solve it: improvements in total true pitch count are small and exact-set does not improve consistently. To distinguish actual weak notes from unplayed strings in these particular 5/6-note takes, need true per-string acoustic reference.

## Decision and reproducibility

The narrow harmonic-overlap case is feasible (20/20 actual labelled overlap pitches on the 80-window TECHS sample) and raw agreement is useful in that distribution, but 65/80 full sets and 15/30 upstroke full sets leave the original product acceptance unresolved. Keep uncertainty instead of deleting or inventing notes. No high-pass adoption; two-view rescue shrinks false-negative count slightly but worsens exact or precision in TECHS. Next test should specifically target actual five/six-string simultaneous playing with independent measured reference (user-provided diagnostic or explicitly open isolated sample). Test timing and physical fingering separately. Do not derive high-fidelity note waveforms from the inferred pitch list as if they were original isolated strings.

`bench_techs_recorded_eq.py`, `techs_bp_batch_worker.py`, `bench_ogcp_upstroke_eq.py` in ear-pipeline. Run with local BP env and isolated SoundShed executable as prior. OGCP up requires previous down `manifest.json`, `info.json`, `combined-results.json`; dataset files downloaded only at fixed paths. Results in `techs-recorded-eq-results-20270101.json` and `ogcp-upstroke-eq-results-20270101.json`. All primary model pitch predictions and reference labels/sha256s preserved. No audio, external model weights or vendored AGPL code in PR.
