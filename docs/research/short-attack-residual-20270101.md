# Short-note attack/release residual PoC (2027-01-01)

Follow-up to #155 multi-model comparison. Objective: distinguish a quiet actual upper note from harmonics of an already ringing lower note, especially short reattacks, without requiring true pitch or MIDI at inference.

## Method and frozen test

Development: existing 12 FreePats CC0 diagnostic mixes, 36 labeled note events including 24 weak short upper-note attacks. Spectral novelty in logarithmic 20ms windows finds independent attacks; 40ms spectrogram positive residual after subtracting preceding spectrum scaled by measured lower fundamentals. Candidates from ≥2 of four models (BP/SoundShed/Harmonica/JIT) must be harmonic neighbors of a held lower pitch, with lower parent confirmed by two models. Rank residual energy across harmonics, require a separate release within 55–250ms; avoid lower-parent reattack detected by H/S. Only replace overlapping higher sustained prediction if at least two separated attack/release pairs were found. Fixed thresholds in `bench/bench_attack_residual_rescue.py` were chosen on development set; frozen before transfer inference/scoring. This is a deliberately narrow diagnostic heuristic, not an adopted detector. Removal can be ambiguous with simultaneously sustained upper note.

Transfer: different CC0 Meta Steel Guitar isolated sample bank (existing `real-note-audit/catalog.json` license CC0-1.0, Vel01); four new harmonic pairs F2/F4, B2/B3, D3/D4, G2/G3; predeclared 20 × 2s clips. Per pair: weak 65/145ms and 110/190ms attacks at different times/strengths, sustained parent-only, parent re-plucks, genuine simultaneous upper+lower sustained notes. 48 reference note events, 16 weak short notes. Labels only for scoring. Trim note sample silence and apply fixed 8ms fades; clipped artificial note release makes this easier than natural live durations. Not a known training-unseen claim; different bank and unscored test generation. Source isolated-note audio only; no song. Same scoring and strict physical TAB gate as previous experiment.

| Data / model | Onset F1 | Offset F1 | Short recall | Onset TP/FP/FN | Exact onset | TAB feasible |
|---|---:|---:|---:|---|---|---|
| Dev 12, H medium |.737|.684|16/24|28/12/8|3/12|12/12|
| Dev 12, consensus |.629|.371|10/24|22/12/14|3/12|9/12|
| Dev 12, residual rescue |.872|.872|22/24|34/8/2|9/12|10/12|
| **Transfer 20**, BP |.739|.631|9/16|41/22/7|6/20|20/20|
| Transfer 20, SoundShed |.771|.604|6/16|37/11/11|7/20|20/20|
| Transfer 20, H medium |.936|.894|14/16|44/2/4|14/20|20/20|
| Transfer 20, JIT |.795|.482|10/16|33/2/15|8/20|20/20|
| Transfer 20, consensus |.886|.727|8/16|39/1/9|11/20|17/20|
| Transfer 20, residual rescue |.923|.857|11/16|42/1/6|13/20|17/20|

The new method recovers three more true short notes relative to consensus on frozen transfer, with no additional onset FP or potential false retriggers. All 12 controls (parent-only, parent re-pluck, true simultaneous) have zero proposed repairs; existing baseline errors remain, including simultaneous case 41/65 extra and 43/55 missing. However, H alone is better than rescue for this sample bank, and physical feasibility does not improve. No oracle supplied; the correction is not proof that every note can be extracted or waveforms separated.

### Real guitar continuous regression, policy unchanged

- Previously evaluated 8 × 40s Guitar-TECHS development: consensus onset .958, offset .844, short 1/13, TAB 8/8. Rescue .957/.840, short 1/13, TAB 8/8. One additional FP and one fewer offset TP. No real short improvement.
- Newer 4 × 40s prior transfer: unchanged .952/.905, short 1/6, TAB 4/4. Zero rescues triggered.
- Therefore **do not merge or adopt**. The controlled-note benefit does not generalize to actual continuous short notes at this stage. Stop repeating synthetic threshold tuning. Next requirement is genuinely independent per-string reference from real players/instruments, ideally natural muted staccato and reattacks, strum timing and weak note amplitudes; compare a trained multi-pitch event/onset model or pitch-conditioned residual feature rather than squeezing more from current sample set. Any next PoC should use predeclared unseen recordings with pitch/timing/physical validation; measure separation independently if relevant.

Reproduction: `prepare_attack_residual_transfer.py --samples <CC0-steel-folder> --cache <cache>`; existing four inference methods produce JSON note events, then `bench_attack_residual_rescue.py <cache>`. Saved compact per-case prediction and label results, source hashes, no external source/model weights or audio included.
