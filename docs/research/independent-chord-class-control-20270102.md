# Independent isolated basic chord control — 2027-01-02 (#160)

Source: [severyn-k/isolated-guitar-chords](https://huggingface.co/datasets/severyn-k/isolated-guitar-chords), CC BY 4.0 as declared in the dataset card. Pinned audio revision `ac30d5525823957548b5d677cf223174e9ff3b27`. Only twelve isolated basic chord recordings were downloaded (no songs, noise tracks, train samples, or protected compositions). The test is one acoustic performer, and overlap with model training is unverified. It is not an exact-note or duration ground-truth benchmark.

Before inference, selected test indices 1, 3, 4 for each of C, E, Am, Em. Frozen source URLs and WAV SHA-256 in aggregate JSON. No labels in inference filenames. Basic Pitch 0.4.0 TFLite `nmp.tflite` SHA256 `3db297d54af8e01c6e5618245c956b1d71b6a2b978cb2dedb527173186552676`, thresholds .5 onset/.3 frame, confidence >= .15 and duration >= 50ms. Inference offline, one CPU thread, no tuning. Whole-clip predicted MIDI pitch-class union versus expected chord label; octave, individual voicings, note counts and timing cannot be validated from chord names. Early onsets are descriptive, not an annotated error.

| Metric | Basic Pitch |
|---|---:|
| Clips exact class set | 11/12 |
| Expected class presences | 36/36 |
| Extra class presences | 1 |
| Coarse class F1 | 98.63% |

One E major clip (rapid up/down, index 3) had extra pitch class F#. No class omissions. One clip had an onset within the first 0.5s, unverified as error. This demonstrates the old engine already covers basic chord classes well in this narrow dataset; **it cannot show that overlapping independent pitches or short durations are resolved**. New-model comparison should use this *same* manifest. Tsumugi weights were unavailable in the current environment; no new Tsumugi result. Do not tune on this set.

Remaining #160 acceptance: independently annotated real polyphonic recordings across players/instruments including weak/short/muted upper notes and same-pitch restrikes, precise event times, and end-to-end TAB/readback/playback. No data files or media included in the repository.
