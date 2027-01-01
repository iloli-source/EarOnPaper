# Chunk-boundary audit and short-note PoC (2027-01-01)

Follow-up to #155. This is an exploratory **evaluation** change, not an assertion that the product uses a 40-second chunk size, and not a production inference change. No song excerpts or new audio downloads were used. Existing Guitar-TECHS basic chord exercise recordings and existing anonymous four-model predictions were reused.

## Fixed experiment

Re-infer the original recorded waveform from 34 to 42 seconds, preserving the normalization of the original first-40-second crop. Run the same Basic Pitch, SoundShed, Harmonica reproduction (medium) and JIT-MPE. Use the previous 3-of-4 vote and duration/pitch filter; replace only events whose estimated onset is in [39.5, 40.0). Score after inference. The last 2 seconds are genuine available audio, not synthesized padding. For evaluation of onset, include reference notes whose *original annotated duration* is at least 50 ms, rather than eliminating their right-censored segment. The scorer also retains previous clipped-reference counts for comparability. Match tolerance 100 ms, one-to-one. This is not an independent performer holdout: the same 12 recordings were previously studied.

| Split | Full-duration reference | Baseline onset TP / F1 | Context onset TP / F1 | Last 0.5 s TP before → after | Predicted TAB feasible before → after |
|---|---:|---:|---:|---:|---:|
| 8 development recordings | 343 | 320 / 95.24% | 328 / 96.05% | 4/17 → 12/17 | 8/8 → 8/8 |
| 4 previously evaluated transfer recordings | 154 | 140 / 94.28% | 143 / 95.02% | 1/4 → 4/4 | 4/4 → 3/4 |

Combined boundary recovery: **5/21 → 16/21**. Clipped-reference F1 on four transfer recordings actually declines from 95.24% to 93.96% because some legitimate notes beginning less than 50 ms before the boundary were excluded from the old reference and the early-onset estimates can cross the boundary. Full-duration onset F1 is the relevant complementary metric, not a replacement for transparent reporting of the original metric. Offset F1 with clipped refs declines in the 4-recording split from 90.48% to 89.26%; the full offset is not verified by this procedure. Physical feasibility also regresses in one clip. Do not adopt the splice as-is. A continuous global event stitcher should retain onset and offset jointly, avoid double-counted boundary events, and use a separate real-file-end policy.

The old short-note buckets contained 19 notes, 7 of which originally lasted at least 200 ms but were artificially truncated by this evaluation window. The remaining **12 genuinely short notes were all missed** by both baseline and context variants (0/7 development; 0/5 transfer). The 25 overlapping harmonic notes retained 24/25 in both. Hence there is a boundary artifact, but the short-note and harmonic-overlap problem is not solved.

## Rejected alternate method: tempo stretching

Exploratory fixed 0.5x tempo, pitch preserved with ffmpeg rubberband, on the first three development recordings; stopped early because of clear retrigger regression. Original four-model consensus: 118 correct onsets / 127 reference and 121 predictions, F1 95.16%. Time-stretched Harmonica: 111/127, 873 predictions, F1 22.20%; SoundShed: 114/127, 475 predictions, F1 37.87%. Constrained rescue required both transformed model detections within 50 ms, two original model votes within 100 ms and a short non-overlapping event; exactly the original result, with no new rescue. The stretch created many artificial repeats rather than useful new evidence, so do not adopt. Three development clips only, not a held-out result.

## Reproduction and next work

Use the existing fixture/model workspace (set EARONPAPER_BENCH_BASE to its root), the benchmark's existing environments, and the original verified audio/annotations. See `bench_chunk_context_infer.py` and `bench_chunk_context_score.py`; `bench_tempo_probe.py` and `bench_tempo_score.py` preserve the rejected diagnostic. No models, audio, or copyrighted works are committed. All scoring rules operate on reference data only after inference. Do not tune on transfer recordings or infer that these results generalize to full music.

Next: use boundary-safe continuous processing and a separately frozen genuinely short/weak-note dataset; compare a transient/high-resolution detector against four-model consensus and explicitly report false positives, offset error, and physical TAB feasibility.
