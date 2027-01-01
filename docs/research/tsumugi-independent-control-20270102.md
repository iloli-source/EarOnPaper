# Tsumugi core restored candidate control — 2027-01-02 (#157/#158/#160)

Core source MIT, pinned Git commit f97690a37ee22d6bad0074bd0723cf6587758002.
Retrieved only 39 code/config files with Git blob SHA1 checks, no sample media
or optional stems/SheetSage. Official HF model card MIT and immutable revision
c6ee8a22626cd7185031ee71ce7cea27ec862781, 57,152,017 byte checkpoint
best_model_guitar_v1_5.pth verified SHA256
59c8335517d1faf7d735fef29e061181d87b96385f2e9a08332791e2b64affd4.
Weights-only load and local artifact gate passed. Actual runtime integration and
distribution provenance are separate. CPU torch2.11.0+cpu/torchaudio2.11.0+cpu,
other dependencies in JSON; upstream lock specifies torch2.13 CUDA so this is
a CPU-compatible evaluation, not exact environment reproduction.

## Frozen 12 isolated basic chord recordings

Same predeclared WAV hashes/labels as [old baseline](independent-chord-class-control-20270102.md),
no tuning; MIDI duration >=50ms (no comparable event-confidence field).

| Candidate | Exact chord class sets | TP | FP | FN | Coarse F1 |
|---|---:|---:|---:|---:|---:|
| Basic Pitch | 11/12 | 36 | 1 | 0 | 98.63% |
| Tsumugi core | 7/12 | 29 | 0 | 7 | 89.23% |

New candidate missed more expected classes in this narrow acoustic performer
control. Training overlap unknown; no exact event-time/voicing/octave truth.

## Full-track anonymous A

Same PD composition and CC0 recording from [previous full-track test](full-track-control-20270102.md),
182.316s, no new audio acquisition. 45 windows; 1037 decoded intervals,
boundary no-onset5/no-offset128, final MIDI911 notes, end182.316s.
Fixed >=50ms filter leaves907, 0 outside strict guitar pitch range, maximum
5 concurrent grid notes. With previous fixed diagnostic 120 BPM/31.25ms grid,
strict TAB still rejects at beat85.8125 (~42.91s), even beam1024. First
failed active set is only 2 unique pitches; snapshot itself infeasible
within current six-string/max-fret/fret-span constraints. Not proof of error
without aligned score, and do not alter notes to force TAB. No strict TAB
produced. Earlier SoundShed, Harmonica, BP, JIT and 3/4 consensus also reject.

Agreement with Harmonica medium: onset F1 .9770 / offset .7932; agreement
with SoundShed .7980 / .3146, with old consensus .9589 / .4086. These are
inter-model agreement values, **not** source-accuracy scores. The close
Harmonica/Tsumugi agreement is useful evidence to investigate, not proof
that either is correct. Continue aligned public-domain score/reference
annotation and real short/weak/restrike exercises; no model default adoption.
No raw MIDI, note sequences, weights or audio included in the repository.
