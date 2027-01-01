# TAB export / read-back audit (2027-01-01)

The previous PoC measured event recognition and physical feasibility, not a complete
independent score read-back and playback. Reuse the existing cached blind four-model
inferences on the 12 Guitar-TECHS 40-second **basic chord exercises**; no new model
inference or new recordings, no songs. The four fresh clips are new to the earlier
PoC but their performer was in SoundShed training. No audio or model weights are
committed. See `bench/bench_tab_roundtrip.py`.

* Use both independently annotated reference events (diagnostic oracle) and the
  frozen 3-of-4 consensus. Fixed 120 BPM, 31.25 ms quantization, same prior >=50 ms
  note filter; this is not tempo extraction. The reference is never supplied to
  the inference.
* Export strict standard-guitar TAB MusicXML, read back with music21, compare exact
  pitch/start/duration and tempo, then render both input events and read-back with
  the same deterministic diagnostic sine renderer. Compare to the independently
  annotated original pitch/time grid (10 ms). Unlike the usual 100 ms onset
  tolerance, report 50 ms. The sine render checks event preservation, not acoustic
  waveform identity with a real guitar or quality of guitar tone.
* Before the fix, all four consensus exports were written but **0/4** survived
  independent read-back exactly; 143 predicted notes became 550 due to unjoined ties
  and shortened measure offsets. Three oracle exports written, **0/3** exact.
  Explicit invisible rests maintain measure lengths; persistent string voices and
  voice-local tie joining correct the independent music21 importer. Strict physical
  validation and internal string/fret/duration checks remain enabled.

| Set | Strict TAB exported | exact independent read-back | same-render sample equality | 50 ms raw-to-TAB onset F1 | pitch-time IoU |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh consensus 4 × 40s, before | 4/4 | 0/4 | 0/4 | 0.071 after export | 0.592 |
| Fresh consensus 4 × 40s, after | 4/4 | 4/4 | 4/4 | 0.878 | 0.923 |
| Development consensus 8 × 40s, after | 8/8 | 8/8 | 8/8 | 0.751 | 0.925 |
| Reference, after | 11/12 | 11/11 | 11/11 | 1.000 over exported inputs | 0.995 |

The before/after fresh consensus has exactly the same input (143 predicted, 151
reference events, 129 onset matches at 50 ms). The improvement is entirely
interchange, **not** a transcription accuracy improvement. All 12 predicted
outputs now keep the notes assigned by the existing consensus (472 notes);
short-note detection is still 2/19 (1/6 fresh, 1/13 development) at 50 ms.
One actual annotated recording is rejected at beat 56.125 even with correct notes:
the standard tuning/four-finger/four-fret/sustained-note constraints or quantization
may be stricter than this performance. Do not silently remove notes; investigate
separately. No claim of exact full-song transcription, independent performer
generalization, or exact reconstruction of real guitar waveforms.

Tests: 36 targeted unit tests passed (TAB MusicXML including XSD/Verovio and
multi-measure regression, TAB playability, GP5); Ruff passed modified files.
Raw per-record scores: `tab-roundtrip-results-20270101.json`. Not merged.
