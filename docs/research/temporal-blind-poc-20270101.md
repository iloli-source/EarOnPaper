# Temporal blind spectral experiment (2027-01-01)

Issue #155 / draft PR #156. **Not a breakthrough; not a release candidate.**

## Protocol

New seed 728002; 24 unique, solver-playable random diagnostic chord voicings (12 steel, 12 nylon), assembled from 65 independent recorded single-note takes from pinned [Meta Open Sound](https://github.com/facebookincubator/Meta-open-sound/tree/a35af6ccc89efbb119778d41d12db03ecafb3889), CC0-1.0. Vel03 / Vel03Pick takes are disjoint in both filename and SHA-256 from prior Meta calibration/test and FreePats samples (65 vs 130 distinct hashes, zero intersection). These are digitally mixed notes, not simultaneously played guitar recordings. Individual pitches and onset truth are kept for evaluation only; no score is passed to inference.

Train on 30 previously observed Meta mixes; select threshold on 24 previously observed FreePats mixes, freeze, then test. Fit nonnegative spectral templates of all candidate pitches jointly per frame; combine amplitude dynamics, marginal residual increase without refitting, harmonic overlap and Basic Pitch confidence in regularized logistic regression. The physical solver checks the notes after inference and rejects infeasible fingering without deleting notes. Borderline candidate flags are diagnostic only. The method is not a new high-resolution phase estimator or an actual joint inference of fingerings and audio.

## Results (24 blind mixes, 105 distinct true pitches)

| Metric | Basic Pitch raw | Temporal spectral fusion |
|---|---:|---:|
| TP / FP / FN | 99 / 28 / 6 | 92 / 6 / 13 |
| Pitch F1 | .853 | .906 |
| Exact chords | 7/24 | 10/24 |
| All true pitches retained | 18/24 | 12/24 |
| False pitches at true-note harmonic locations | 23 | 6 |
| Other false pitches | 5 | 0 |

Raw repeated same-pitch events beyond the first: 64. This is **not** 64 proven distinct false attacks; the diagnostic clips have at most one ground-truth attack per pitch, and the statistic includes repeated false-pitch candidates. Full onset evaluation of both baselines is not implemented in this run.

Temporal fusion: 21/24 predicted sets passed the strict timing/fingering model; only 10/24 were exact pitch sets and playable. Onset matching against isolated-stem amplitude thresholds at ±50 ms: TP 81, FP 17, FN 24, F1 .798, exact and playable 6/24; at ±100 ms: TP 87, FP 11, FN 18, F1 .857, exact and playable 8/24. Fixed diagnostic 120 BPM grid, not general timing validation. Conditional on a recognized true pitch, demixing SI-SDR improved for 91/92 stems; median gain +13.59 dB, worst -1.80 dB, does not include lost/extra pitches. Borderline flags appeared in 21/24 clips and covered only 5/13 missing pitches.

## Decision

The new method reduces false positives, but doubles missed pitches and reduces all-pitch recall from 18/24 to 12/24. **Reject as a replacement** for Basic Pitch. Cannot claim the original #147/#149 real-performance failure is solved. No production engine changes. The next meaningful gate is known-fingering simultaneous real recordings, with repeated attacks/sympathetic resonance scored separately from harmonic false positives, followed by a fair event-level baseline and actual TAB evaluation. Do not draw conclusions from progressively tuning the same mixes.
