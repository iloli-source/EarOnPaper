// Optional audit dependency only. Install @coderline/alphatab@1.10.0 in a
// disposable directory and point ALPHATAB_MODULE at its dist/alphaTab.mjs.
// Usage: node bench_independent_playback.mjs XML_DIR GP5_DIR OUT_DIR
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const modulePath = process.env.ALPHATAB_MODULE;
const a = await import(modulePath ? pathToFileURL(modulePath).href : '@coderline/alphatab');
const [xmlDir, gpDir, outDir] = process.argv.slice(2);
if (!xmlDir || !gpDir || !outDir) throw new Error('XML_DIR GP5_DIR OUT_DIR required');
fs.mkdirSync(outDir, {recursive:true});
const font = new Uint8Array(fs.readFileSync(process.env.ALPHATAB_SF2));
const keys = fs.readdirSync(xmlDir).filter(x=>x.endsWith('-consensus.musicxml')).map(x=>x.slice(0,3));
const rows=[];
for (const key of keys) {
  for (const [mode,file] of [['tabxml', path.join(xmlDir,key+'-consensus.musicxml')],['gp5strict',path.join(gpDir,key+'-strict.gp5')]]) {
    const score = a.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(fs.readFileSync(file)),new a.Settings());
    const mf = new a.midi.MidiFile();
    const gen = new a.midi.MidiFileGenerator(score,new a.Settings(),new a.midi.AlphaSynthMidiFileHandler(mf));
    gen.generate();
    const events = mf.events.filter(e=>e instanceof a.midi.NoteOnEvent || e instanceof a.midi.NoteOffEvent).map(e=>[e instanceof a.midi.NoteOnEvent?'on':'off',e.tick,e.noteKey,e.channel]);
    const row={key,mode,tempo:score.tempo,division:mf.division,events};
    if (mode==='tabxml') {
      const ex = new a.synth.AlphaSynthAudioExporter({sampleRate:16000,useSyncPoints:false,masterVolume:1,metronomeVolume:0,trackVolume:new Map(),trackProgram:new Map([[0,24],[1,24]]),trackBalance:new Map(),trackTranspositionPitches:new Map()});
      ex.loadSoundFont(font); ex.loadMidiFile(mf); ex.applyTranspositionPitches(gen.transpositionPitches); ex.setup();
      let total=0,power=0,peak=0,nonfinite=0,done=false;
      for(let i=0;i<120;i++){
        const chunk=ex.render(1000);
        if(!chunk){done=true;break;}
        for(const x of chunk.samples){total++;if(!Number.isFinite(x)){nonfinite++;continue;} power+=x*x;peak=Math.max(peak,Math.abs(x));}
      }
      if(!done) throw new Error('audio audit did not finish within 120s');
      row.audio={seconds:total/32000,rms:Math.sqrt(power/total),peak,nonfinite};
    }
    rows.push(row);
  }
}
fs.writeFileSync(path.join(outDir,'events.json'),JSON.stringify(rows,null,2));
