# Continuous isolated-chord exercise test (2027-01-01)

## Method

Independent held-out files from Guitar-TECHS ([project](https://guitar-techs.github.io/), CC BY 4.0, pinned mirror revision `4448053ced18e67a9f66bfab47ac2de3cc0b4521`): P1 and P2 Set1_m7, Set1_Maj7, Drop3_Maj7, Drop3_m7b5. These eight diagnostic exercise files differ from the earlier 160 window samples. Fixed first 40 seconds of each (320 s), no intermediate cuts or label-informed cropping. Mono 22,050 Hz audio only to external SoundShed and local Basic Pitch TFLite, no reference MIDI used for inference. Independently recorded string MIDI evaluated within 100 ms onset, additionally within max(50 ms,20% reference duration) offset; same standard range MIDI 40–88. Both reference and prediction duration thresholds 50/200ms cross-compared. The shorter reference may include pickup glitches. At 50ms: 339 events including 13 shorter than 200ms, 12 right-clipped; at 200ms: 326 events, 6 right-clipped. 5 start at zero. Source hashes and file-level scores in companion JSON.

## Fixed comparison

Against 339 reference events >=50 ms:
| Model | Onset TP/FP/FN | Onset F1 | Onset+offset F1 | TAB feasible files/8 | Potential false re-triggers |
|---|---|---:|---:|---:|---:|
| BP 50ms | 299/386/40 | .584 | .348 | 0 | 124 |
| SoundShed 50ms | 301/72/38 | .846 | .742 | 5 | 32 |
| SoundShed 200ms | 294/39/45 | .875 | .771 | 8 | 31 |
| BP-timing intersection 50ms | 291/30/48 | .882 | .503 | 8 | 24 |

Against 326 reference events >=200ms, SoundShed 200ms has 294 TP, 39 FP, 32 FN, onset F1 .892, onset+offset F1 .786, 8/8 solver-feasible. **No method gets any of the eight files completely correct** at either reference threshold. Strict solver also accepts all eight reference sequences at both thresholds. SoundShed 50ms matches 20/20 different-string harmonic-near events (same previously defined harmonic proximity and >=200ms simultaneous overlap); 200ms matches 19/20. 50ms detects 4/13 short reference MIDI events, 200ms detects 0/13. Cannot simply discard short notes. A potential false re-trigger is an unmatched predicted same-pitch onset strictly within a held reference note, excluding 100ms at each end; not proof of exact acoustic cause.

## Exploratory development variants (not independent validation)

After reviewing fixed results, compare preserving SoundShed interval for agreement and merging adjacent same-pitch SoundShed events with <=100ms gap only when BP does not confirm a new onset. Against 50ms reference, agreement preserves SoundShed intervals: onset TP291 FP30 FN48, F1 .882, offset F1 .773 (versus .503 when taking BP offsets), 8/8 physical feasibility, 20/20 harmonic-near, but only 1/13 short events. Guarded merge changed only one event, F1 .847/.743, unchanged 5/8 feasible. Neither is adopted. Need independent short-duration and high-polyphony data and non-oracle note-specific onset evidence, not tuning thresholds on these files.

**Decision:** Confirmed some actual overlapping notes can be recovered from continuous waveform without correct answer, but exact continuous transcription is not solved; timing, short-note recall and spurious re-trigger are key limitations. Physical solver pass does not prove correctness or all human playability. No original per-note waveform separation in this experiment. No product integration, no release. The external AGPL executable remains separate from this draft (no vendor files or weights copied); no protected tracks acquired. See `bench/bench_techs_continuous.py` for reproducibility.
