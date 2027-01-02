# Independent recorded-guitar diagnostic protocol

Refs #157, #160. Research-only. Previous independent search did not find an accessible, genuinely independent, licensed *real simultaneous* basic-exercise recording with exact string/fret, timing and muted-short-note labels. Do not retry previously exposed synthetic tests. Guitar-TECHS player overlap, monophonic data, unknown licenses, score-conditioned inputs and controlled mixes are not a substitute.

## Minimal ~25-second original exercise

Standard guitar tuning, clean sound (no backing, no reverb; optionally another take with amp). Phone video of hands is sufficient for a first feasibility check, without face or unrelated conversation. If possible record 60 fps or higher, show both hands, and save a WAV or extract the original audio from the video. A hexaphonic pickup with synchronized isolated tracks is better if already available; no purchase required.

Leave a short silence between each case. Times are a rough recording guide, not enforced reference labels. Each pluck is an isolated elementary exercise; not a song.

1. 0–4s: first string open alone, stop. Second string fret 5 alone (same E pitch), stop.
2. 4–8s: both above strings together; after a moment stop just one, let the other ring.
3. 8–13s: sixth string open alone, then sixth + first string open together. Stop.
4. 13–18s: sustain sixth open; twice gently pluck second string fret 1, mute the second string promptly (aim 80–150 ms, natural human timing).
5. 18–22s: repeatedly pluck the same fretted note with and without a gap. Stop.
6. 22–26s: a simple C major chord, one gentle strum, release. This is an isolated chord rather than a performance of a song.

Optional duplicate with a second performer/instrument to estimate transfer. Keep paired takes/DI+amp out of opposite splits. No recording with protected music. Record only with permission; no upload or distribution of the file outside the authorized workspace.

## Gate / evaluation

- Freeze model versions, thresholds and input manifest before inference, never give correct notes/strings/frets to model. Independent reviewer annotates actual pluck and release times from video/audio or per-string tracks *before* seeing model output.
- When an onset or offset is not identifiable, annotate a time interval/unknown rather than claiming exact timing. Video alone is an approximate physical reference; true acoustic offsets require per-string measurement or uncertainty intervals. No exact score-based offset claim from a rough instruction.
- One-to-one onset/pitch matching at 50/100 ms, offsets at max(50 ms, 20% duration), explicit duplicate-pitch counts, false extra notes, missed weak notes, genuine short notes, string/fret and sustained-note retrigger errors. Both one-string and two-string controls need correct multiplicity. Record strict physical TAB feasibility separately.
- Compare Basic Pitch, Tsumugi and relevant frozen alternatives, not just a post-hoc selected best model. No adoption when performance drops or the evidence is ambiguous. This minimal test is a diagnostic, not a generalization/production acceptance certification or proof of waveform separation.

## Search status (2027-01-02)

[Guitar-TECHS](https://zenodo.org/records/14963133), [IDMT-SMT Guitar](https://www.idmt.fraunhofer.de/en/publications/datasets/guitar.html), [GuitarSet](https://zenodo.org/records/3371780), AG-PT and isolated recorded-note datasets reviewed. Existing basic-note/chord diagnostics and direct string-aware checkpoint completed; see [string-aware-unison-poc-20270102.md](string-aware-unison-poc-20270102.md). A 2026 [unison note evaluation study](https://www.audiolabs-erlangen.de/content/05_fau/professor/00_mueller/03_publications/2026_BerendesAMM_UnisonNotes_DAGA_ePrint.pdf) discusses ambiguity when contributions of equal pitch fuse; this is relevant to measurement, not proof every such note is impossible to identify. No new suitable test dataset located; keep #160 open.
