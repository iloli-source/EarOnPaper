# Held-out recorded chord events to conservative TAB (2027-01-01)

**Finding:** A different set of Guitar-TECHS diagnostic chord files provides stronger evidence that harmonic overlap is not an absolute obstacle. It does not demonstrate reliable general polyphonic transcription or separated original waveforms.

## Predeclared test

Guitar-TECHS (Pedroza et al., ICASSP 2025, CC BY 4.0; [project](https://guitar-techs.github.io/)). Isolated chord exercises only, mirror `ryangowe/guitar-chord-mix`, pinned revision `4448053ced18e67a9f66bfab47ac2de3cc0b4521`. P1/P2 Set1_7, Set1_aug, Set1_dim, Drop3_7 are eight different files from the previous 80-window experiment. Source hashes are recorded. First ten 3.75-second windows on fixed 4-second grid per file; not matched to the score. Ground truth is independent per-string MIDI pickup annotation, used only for scoring. Keep references lasting at least 0.20 s in window; detector thresholds 0.05 and 0.20 s assessed separately without tuning.

SoundShed executable externally used for research (AGPL, no vendor implementation or weights copied); Basic Pitch TFLite onset 0.5/frame 0.3/amplitude 0.15. Filter MIDI 40–88 as previously. Event agreement needs same pitch and onset within 100 ms, one-to-one; use BP interval for agreed events. Onset-only scoring uses 100 ms tolerance; offset additionally max(50 ms, 20% reference duration). Physical TAB uses 31.25 ms quantization at 120 BPM and existing independently checked standard-tuning four-finger/four-fret solver, holding sustained notes; it cannot silently change pitch or drop notes. No claims of original fingering recovery or all human techniques.

## Results (80 windows, 313 unique-per-window pitches, 314 events)

| Mode | Pitch exact | Pitch F1 | Onset F1 | Onset+offset F1 | TAB solver pass | Exact onset + TAB |
|---|---:|---:|---:|---:|---:|---:|
| BP 0.05 | 13/80 | .812 | .560 | .317 | 29/80 | 0/80 |
| SoundShed 0.05 | 67/80 | .976 | .905 | .771 | 79/80 | 54/80 |
| Event intersection 0.05 | 66/80 | .972 | .907 | .514 | 80/80 | 51/80 |
| BP 0.20 | 20/80 | .828 | .561 | .348 | 34/80 | 0/80 |
| SoundShed 0.20 | 73/80 | .987 | .920 | .787 | 80/80 | 60/80 |
| Event intersection 0.20 | 51/80 | .939 | .863 | .533 | 80/80 | 44/80 |

SoundShed 0.20: 309 TP, 4 FP, 4 FN distinct pitches. Note events: 289 TP, 25 FP, 25 FN; perfect timing including offset in 40/80 windows. All 22 higher reference events on a **different string**, near an integer harmonic of a concurrent low reference with overlap >=0.20 s (same harmonic_parent rule as prior test), matched with pitch and onset. This is not proof exact acoustic frequencies were identical. Reference solver also passed 80/80; passing physical constraints does not mean correct transcription. The comparison only covers diagnostic sustained chord exercises; shortening filter may remove actual short notes. Event intersection loses true notes and retaining BP duration damages offset scores. No reason to adopt that fusion.

## Limitations / decision

The fixed windows cut across chord changes: 143 reference events start at the left boundary, 54 end at the right boundary. These are clipped times, not observed attacks/releases. The onset score includes clipped pseudo-onsets; do not interpret it as a clean onset benchmark. Some windows span more than six distinct pitches in succession. MIDI pickup may have short glitches; 0.20 s reference exclusion is a previously fixed rule and not a clean ground-truth audit. Training exposure of public models is unknown. Previous 5–6-string upstroke/downstroke test remains a limitation. A stronger next benchmark is held-out full onset/offset scoring on continuous diagnostic exercises, not more threshold tuning on these windows. No actual per-note original WAV separation, live product integration, or release. The scripts and compact results are in this draft; no audio or external models committed.

Reproduction: `bench/bench_techs_holdout_events.py` with --cache, --bp-python and --exe pointing to the same pinned research environments as previous test. The script writes detailed event predictions, solver outputs and full score to cache.
