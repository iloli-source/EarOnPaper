# 2027-01-01: multiple independent AMT and note separation models

**Status: research only, no replacement approved.** Original goal from #147/#149/#154/#155 is blind WAV→correct pitches/timing→physically playable TAB, not simply plausible or reconstructed sound. The same-frequency ambiguity is not solved universally.

## Protocols

- FSBS: 24 previously frozen 2-second diagnostic mixtures of CC0 isolated guitar samples, 89 distinct true pitches across cases. The fixed first six (IDs 0–5, 25 true pitches) are reported separately for expensive separators. Ground truth is not provided to blind models. NoteSep oracle is explicitly only a control. F1 below is micro pitch-set F1 (time ignored); exact means every pitch and no extras.
- Guitar-TECHS: independently captured per-string MIDI, 8 diagnostic chord recordings × 40 seconds, 339 reference events after 50ms minimum. Onset tolerance 100ms, pitch exact; offset tolerance per existing scorer. Same existing pipeline for physical TAB, no silently deleted notes. These P1/P2 players are included in SoundShed's described training data (not an unseen-to-training claim). No song or music excerpt is retrieved.
- Harmonica package is an **independent reimplementation**, `harmonica-amt==0.3.0`, not the published authors' checkpoint. Source [paper](https://arxiv.org/abs/2609.04640), [code](https://github.com/z-huang/harmonica), MIT. Authors' research affiliation: BandLab Technologies, Singapore. Package author GitHub profile Taiwan. Harmonic/subharmonic shifts repeatedly aggregated through network layers; CQT, ResNet and temporal recurrent heads. Outputs note events, not per-note waveforms.
- JIT-MPE [official code](https://github.com/Frieve-A/jit-mpe), [paper](https://arxiv.org/abs/2610.33113), v1.0.0 source commit 08bbd5acbb223962895f847a86c2d47a36179896, MIT; S-s1 checkpoint SHA256 54c053610496ccc757551f718de97f70438b7c81044e71bba6e3e1be52cf4ae8. Published full-length head 160ms, min active 50ms; no score or waveform separation.
- NoteSep [official source](https://github.com/ben2002chou/notesep) source commit c8452e48901a71eeae4cd9e6e9571c57bb3a45fd, AGPL-3.0-only. HF model revision 68d4e73eb4a420797b7a3e5dae5becbd8b732ebc. Weights checksum verified before invocation. External source and weights not included in this repo.
- PitchNet [official source](https://github.com/SessionLoops/PitchNet) commit bfaedbf5497c51488f5e36d9e965e6260e0b1c70, AGPLv3. DSP harmonic detector and note masks; guided variant uses Basic Pitch TFLite posterior via supported external evidence, not byte-identical native ONNX; no training labels or protected demo audio. No optional vocoder.

## Frozen 24 FSBS mixtures

| Model | TP | FP | FN | F1 | Exact /24 |
|---|---:|---:|---:|---:|---:|
| Basic Pitch |82|17|7|.872|9|
| SoundShed |87|14|2|.916|11|
| Harmonica medium |75|4|14|.893|15|
| Harmonica x-large |64|9|25|.790|8|
| JIT-MPE S |86|35|3|.819|7|
| 3 of 4 (BP,S,H-medium,JIT), development |86|7|3|.945|15|

Consensus reduces extra pitches but sacrifices one true pitch vs SoundShed. It was examined on the same development set, so it is **not** an independent proof; a fixed transfer run is required. Large model does not automatically outperform medium in this reproduction. Continuous x-large also underperformed medium in onset F1 (0.917 vs 0.943), while inference CPU took roughly 72–94 seconds per 40s clip, compared with medium around 7–11 seconds.

## Continuous 8-recording initial comparison

| Model | onset F1 | onset TP/FP/FN | offset F1 | short <200ms | separate-string harmonic overlap | potential false reattacks | TAB feasible |
|---|---:|---|---:|---:|---:|---:|---:|
| BP |.584|299/386/40|.348|1/13|20/20|124|0/8|
| SoundShed |.846|301/72/38|.742|4/13|20/20|32|5/8|
| Harmonica medium |.943|320/20/19|.775|1/13|19/20|7|2/8|
| Harmonica x-large |.917|297/12/42|.775|1/13|18/20|5|5/8|
| H onset + S offset when matched (development) |.943|320/20/19|.834|1/13|19/20|7|2/8|

No complete exact event sequence among the eight in these five modes. H improves onset and reattack detection, but misses short notes and often fails playability as predicted events overlap. Hybrid duration improvement is exploratory, not evidence of generalization.

## Fixed six: note pitch versus waveform recovery

| Model | TP | FP | FN | F1 | Exact /6 |
|---|---:|---:|---:|---:|---:|
| Basic Pitch |24|2|1|.941|4|
| SoundShed |25|2|0|.962|4|
| Harmonica medium |21|1|4|.894|4|
| Harmonica x-large |20|1|5|.870|3|
| JIT-MPE |25|8|0|.862|2|
| PitchNet DSP |19|2|6|.826|2|
| PitchNet guided |21|0|4|.913|3|

PitchNet DSP per-note SI-SDR mean +7.112 dB vs mixture -4.299 dB on the 19 matched pitches; guided +4.909 dB vs -6.214 dB on 21 matched pitches. Cohorts differ, undetected notes are not scored and the means are not directly comparable. Guided case 4 all pitches correct but mean -12.94 dB separation. Detection correctness ≠ waveform separation.

NoteSep requires the pitch/time candidates, so it is **not a blind pitch detector**. On fixed six, SoundShed provides all 25 real notes and two false. Oracle note separation median SI-SDR +6.398 dB vs mix -5.853 dB (median paired gain +11.517 dB); with SoundShed predicted pitch and common blind onset, +4.866 dB (paired gain +11.028). False pitch 53 in case 3 and 60 in case 5 generate substantial stems at -10.66/-10.46 dB relative to mixture. In case 20 (additional missing-candidate test), pitch 64 is missing from SoundShed and never recovered by NoteSep, despite total summed reconstruction 131.96 dB. Even with oracle score the weak note 64 SI-SDR -13.71 dB; case 4 weak 64 -38.1 dB. Do not use sum-of-stems reconstruction alone as evidence of correct score. CPU ~12–14s per 2s clip, license reconsideration before product integration.

## Research beyond tested models

- [VESPA](https://arxiv.org/abs/2612.13907), Dec 2026, blind pitch/timbre/activity slots for voice-ensemble wave separation; guitar applicability not established.
- [Deep Guitar Separation](https://github.com/gbastas/deep-guitar-separation): 6 string-specific waveforms; weights not verified. Potentially useful because separate-string inference reduces harmonic ambiguity.
- [timbreAMT](https://github.com/madderscientist/timbreAMT), Chinese docs, ONNX timbre grouping and note detection, not note waveform separation.
- [Noise2Fret](https://arxiv.org/abs/2608.30854), fingering model; candidate for playability, not an AMT remedy.
- English and Chinese papers/GitHub reviewed. X/Grok sign-in blocked, no independent source verified on X; resume when authorized session available.
- No final breakthrough: use multiple stem/temporal/pitch metrics and fresh unseen performer. No protected music fetched or reconstructed. Original project material can be tested if user supplies authorized file. No merge to main.

## Frozen four-model event fusion transfer

Select clusters with at least 3 distinct models (same pitch and onset within 100ms of cluster anchor; one event per model; deterministic H/S/BP/JIT order), prefer H onset and S end when present. No reference passed to inference. This is a distinct event-level policy from pitch-set consensus. No tuning after the following newly downloaded files were scored.

| Corpus / mode | Onset F1 | Offset F1 | TP / FP / FN onset | Short | true overlap | false retrigger | feasible |
|---|---:|---:|---|---|---|---:|---:|
| Initial 8 / JIT |.788|.668|314/144/25|4/13|18/20|3|0/8|
| Initial 8 / consensus |.958|.844|320/9/19|1/13|20/20|2|8/8|
| Fresh 4 / BP |.543|.378|141/227/10|0/6|4/5|37|0/4|
| Fresh 4 / SoundShed |.922|.889|141/14/10|1/6|4/5|2|4/4|
| Fresh 4 / H medium |.927|.867|139/10/12|1/6|4/5|0|3/4|
| Fresh 4 / JIT |.838|.772|140/43/11|1/6|5/5|0|1/4|
| Fresh 4 / consensus |.952|.905|140/3/11|1/6|4/5|0|4/4|

Fresh fixed selection: P1_chords_Set1_min, P1_chords_Set2_Maj7, P1_chords_Set2_m7b5, P1_chords_Set3_maj (40s each at original recording start), public mirror pinned as in prior Guitar-TECHS experiment. Files had not been evaluated in this PoC; one player P1 remains training-exposed for SoundShed. 151 annotated events. Improvements reproduced on fresh recordings but not yet independent performer. Exact onsets+offsets 0/4. A playable predicted TAB can still be missing notes. Short-note recall 1/6 in both H and consensus. Need an independent short/retrigger diagnostic and a new performer, not another fit to these clips.

Reproduce score: see `bench/bench_four_model_fusion.py`, `bench/bench_harmonica_comparison.py`. Score outputs saved without audio, external models or their source code. For initial 8 and fresh 4 use detector JSON {clip_id:[[midi,onset,end],...]}; source names in results; each reference snapshot is scored using the same pitch, onset/offset and strict TAB constraints as prior experiments. Data/source pin and file hashes in JSON.

## Frozen short-note stress transfer

Public-domain CC0 [FreePats Spanish classical guitar](https://freepats.zenvoid.org/Guitar/acoustic-guitar.html) isolated notes. 12 fixed 2s diagnostic exercises: E2/E3, C3/C4, A2/E4, G3/G4; lower note sustained 1.25s, higher note attacks at .30/.62s, each held 80/120/180ms, relative peak amplitude .25. Labels generated only for scoring. Sharp truncation with 8ms fade is artificial, but challenges the short note/reattack ambiguity independently from the electric guitar chord recordings. No song.

| Model | Onset F1 | Offset F1 | short recovered /24 | exact onset /12 | playable /12 |
|---|---:|---:|---:|---:|---:|
| BP |.480|.180|12|0|12|
| SoundShed |.703|.351|14|2|12|
| H medium |.737|.684|16|3|12|
| JIT |.444|.296|6|0|12|
| Consensus |.629|.371|10|3|9|

**Negative transfer:** majority is not a universal replacement. It suppresses weak short notes and worsens TAB feasibility on this synthetic stress set; H medium is better here. Keep note candidates differentiated by attack/persistence and evaluate a newly frozen short test before another change. Do not tune on these 12 and call it validation. No global success claim. Reproduce input protocol with `bench/prepare_short_harmonic_transfer.py`, JIT events with `bench/bench_jit_continuous_inference.py`.
