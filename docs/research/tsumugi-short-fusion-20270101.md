# Tsumugi + guitar-ml short-note rescue PoC (#157 / #158)

2027-01-01, after #156 merge. Research-only. The same 12 previously evaluated Guitar-TECHS basic chord exercises are used; these are not independent held-out performers. This test reads blind WAV predictions and audio, then reference annotations for scoring only. No third-party models, audio or protected music are committed. Do not adopt a new production default.

## Fixed candidate policies

- `tsumugi`: frozen guitar v1.5 events.
- `tsumugi_orphan_consensus`: add old four-model-consensus notes that are absent at the same pitch/onset ±100ms and do not overlap an active same-pitch note.
- `tsumugi_orphan_consensus_physical`: same, rejecting a candidate if strict TAB fails.
- `tsumugi_corroborated_consensus_physical`: require guitar-ml event2 agreement as well.
- `tsumugi_guitarml_short_review_physical`: guitar-ml event2 candidate 50–199ms, absent and non-overlapping in both Tsumugi and consensus, with strict physical veto. Although scored as an addition to understand the cost, intended as review only until corroborated.
- `tsumugi_both_physical`: combine the two conservative candidate groups.
- `tsumugi_acoustic_short_physical`: additional fixed harmonic-envelope check on the candidate's actual audio. 30ms Hann projections at the first five harmonics, 10ms sample centres, at least two bands must rise ≥3dB vs pre-onset and fall ≥3dB vs post-release; no candidate without pre/post context near the artificial 40s boundary. This is an exploratory signal check, not a unique-source proof. No threshold tuning.

## Results

| Method | Dev8 onset/offset F1 % | Transfer4 onset/offset F1 % | Correct short onset+offset /12 | FP dev/fresh | Overlap /25 | TAB /12 |
|---|---|---|---|---|---|---|
| Existing consensus | 95.81 / 84.43 | 95.24 / 90.48 | 0 | 9/3 | 24 | 12 |
| Tsumugi | 97.77 / 87.67 | 95.59 / 92.20 | 0 | 5/3 | 23 | 12 |
| + orphan consensus | 97.19 / 87.15 | 95.27 / 91.89 | 0 | 9/4 | 23 | 12 |
| + physical orphan consensus | 97.19 / 87.15 | 95.27 / 91.89 | 0 | 9/4 | 23 | 12 |
| + corroborated old consensus | 97.77 / 87.67 | 95.27 / 91.89 | 0 | 5/4 | 23 | 12 |
| + short review physical | 97.48 / 87.41 | 95.30 / 91.95 | **1** | 7/5 | 23 | 12 |
| + both physical | 97.48 / 87.41 | 94.98 / 91.64 | 1 | 7/6 | 23 | 12 |
| + acoustic check | 97.77 / 87.67 | 95.59 / 92.20 | 0 | 5/3 | 23 | 12 |

**Decision:** simple combination is not a breakthrough. The short review heuristic recovers the previously missed 62.5ms event within scoring tolerances (estimated 80ms) but adds four false events (2 dev/2 transfer) and reduces onset/offset F1. The acoustic gate rejected all five proposed additions, including the one true short note. No threshold fitting or auto-acceptance. Harmonic energy shared by other strings can mask weak independent attacks, so the next work should obtain independent actual weak/short/repeated-note data (#160), with separate reference per string and evaluate stricter evidence against frozen baselines. Base Tsumugi currently outperforms the prior default consensus on aggregate, but misses two overlap notes versus one in the baseline and has 0/12 correctly timed genuine shorts; no automatic promotion.

## Dettato fixed follow-up (separate model, not combined)

Pinned v2.0.0 Apache-2.0 transcriber and evidence repair weights, 40s×2 diagnostic clips, 85 true notes, no score input. One clip has four genuine short notes and ten overlapping harmonic notes. Raw 81TP/17FP/4FN, onset .8852 / onset+offset .7760, short onset1/4, TAB1/2; repaired 80TP/24FP/5FN, .8466/.7619, short onset0/4, TAB0/2. Existing consensus on *same* clips 79TP/2FP/6FN, .9518/.8554, short onset0/4, TAB2/2. All three detect 10/10 overlapping harmonic notes. Processing 406s and 335s CPU1 (contended) for each 40s clip. Short-onset detection is not proof of correct duration. Remaining ten files not completed; the model-specific repair is not automatically adoptable, and actual inference is expensive. [Model code](https://github.com/kobimusic/dettato).

## Reproduce

`bench/bench_tsumugi_guitarml_fusion.py` takes established benchmark fixture root, Tsumugi output MIDI directory and guitar-ml event2 JSON (inference supplies pitch/onset/offset, optional string/fret); all are local authorized diagnostics. Existing benchmark scorer and strict TAB solver reused. Run using the same environment:

```sh
PYTHONPATH=. python bench/bench_tsumugi_guitarml_fusion.py --base "$BENCH_FIXTURES" --tsumugi-dir "$TSUMUGI_OUTPUT" --guitarml-events "$GUITARML_EVENTS" --output result.json
```

Ruff passed; six diagnostic assertions passed (synthetic isolated transient/constant signal, missing boundary context, conflict/add test). Aggregate results in `tsumugi-short-fusion-results-20270101.json`. Independent data/transfer still required; no product changes.

## Fixed output failure-category audit (#157)

Retrospective scoring of the same outputs using full-duration reference (excluding right-censored long notes), fixed 100ms onset and existing offset tolerance. One-to-one event matching over the entire clip; no per-note multiple credit. This classifies **emitted events**, not unobserved neural onset activations, and never uses truth for inference.

| Category | Dev 8 recordings (7 short) | Transfer 4 recordings (5 short) | Total |
|---|---:|---:|---:|
| Tsumugi onset+offset correct | 0 | 0 | 0 |
| Tsumugi onset correct, offset wrong | 0 | 1 | 1 |
| Short guitar-ml candidate blocked by overlap/near onset | 0 | 0 | 0 |
| Short guitar-ml candidate available | 0 | 1 | 1 |
| Other emitted onset candidate (other model or non-short guitar-ml) | 2 | 0 | 2 |
| No emitted onset in any compared output | 5 | 3 | 8 |

Of 12 genuine short notes, eight have no matched emitted onset in Tsumugi or the five other tested event outputs. Two have a candidate from another model or a non-short guitar-ml event, one is the previously identified short rescue, and one has a correct onset but wrong offset. A purely duration-correction strategy cannot recover the missing onsets. The current overlap veto did not block a matched short guitar-ml candidate among these 12, so relaxing it alone is not evidence of improvement; independently recorded same-pitch restrikes, different strings and negative controls still needed. To locate whether the eight missing attacks were lost before or during decoding, capture raw frame/onset posterior logs and align after inference, without providing ground truth to the model.

`docs/research/short-failure-categories-20270101.json` contains only the aggregate. Reproduce with `bench/bench_short_failure_categories.py` using the same arguments as the fusion bench. No product change or new inference.

## guitar-ml raw logits / decoder audit (#157)

Saved v9 logits, no new inference, no threshold tuning. Recreated the exact existing 2- and 6-frame event outputs. Among 12 genuine short references: 3 emitted matching onsets (1 with correct offset), 2 raw-frame-only, 7 neither raw beam pitch nor joint existing onset ≥0.35 / fret softmax ≥0.52 in the ±100ms window. The raw-frame-only misses comprise a weak fret choice removed during stabilization and a continued previous note with no detected reattack. Of the eight missing candidate outputs in the preceding audit, seven also fail raw beam/joint gate, one is the sustained-note case.

Raw/1/2-frame matching short onsets 3/12, 6-frame 2/12; relaxing the beam stabilization increases full-reference FPs from 43 to 66 (development), 55 to 65 (transfer). Blind per-string local onset peak and top-fret gate creates 474 candidates; of these 436 match long references, 2 short, 36 unmatched (22 no nearby same-pitch annotation). This is not adequate for auto-add, nor evidence that a decoder-only change solves the misses. Raw-stage summary in `guitarml-raw-short-audit-20270101.json`; all metrics use existing score tolerance and no reference is fed into the inference. Retain raw activation diagnostics for subsequent independent short/weak/reattack recording (Issue #160), distinguish audio/model evidence from final event boundaries.
