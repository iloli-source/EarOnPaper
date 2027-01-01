# Independent TAB playback audit (2027-01-01)

User clarified GP5/Guitar Pro is **not a requirement**. Do not make the
commercial Guitar Pro app or GP5 format a prerequisite for transcription,
TAB, or playback. EarOnPaper's own validated event representation and
standard TAB MusicXML are the primary path. GP5 is optional compatibility
output only.

Guitar Pro 8 officially supports Windows/macOS, not Linux
(https://www.guitar-pro.com/docs/gp8/basics/installation/requirements).
The user's Mac was offline; no installation, license or native GP8
test performed. Instead, independently tested an external open source
renderer and synthesizer, alphaTab 1.10.0, in a disposable local audit,
not added to production dependencies. Reference:
https://alphatab.net/docs/features/import-load/ .

For each of 12 previously evaluated 40-second basic chord exercises,
load the generated TAB MusicXML from bytes using alphaTab ScoreLoader,
generate MIDI via MidiFileGenerator + AlphaSynthMidiFileHandler, and compare
all NoteOn and NoteOff pitch/ticks to the independently read-back
quantized source events. Verify tempo and pairing:
- TAB MusicXML, 12/12 complete matches, 472/472 notes, zero unmatched note
  events (143/143 fresh, 329/329 development).
- Optional strict GP5, separately 12/12 complete matches, 472/472.
- From the TAB MusicXML path only, AlphaSynthAudioExporter with bundled
  Sonivox SF2, 16 kHz stereo, program 24, metronome off, renders a non-silent,
  finite, unclipped **40-second WAV for every clip** (12/12). No new audio
  source or song fetched. Raw scores recorded in companion JSON; the
  temporary waveforms are not bundled.

This validates independent playback of the predicted musical events, not
identical sound to the original recording, professional engraving quality,
new performer generalization, or improved WAV inference. The earlier model
short-note and harmonic diagnosis remains the priority. No need to add
alphaTab to the product without explicit evaluation of alternatives.

Reproduction helpers: `bench/bench_independent_playback.mjs` and
`bench/score_independent_playback.py`. Set `ALPHATAB_MODULE` to the pinned
disposable package's `dist/alphaTab.mjs` and `ALPHATAB_SF2` to
`dist/soundfont/sonivox.sf2`; pass strict TAB XML and GP5 audit directories
and output directory. Run the Python scorer with the XML directory and
resulting `events.json`. Fresh four clips rerun through these two scripts:
8/8 mode comparisons exact, 4/4 40-second audio render checks passed.
