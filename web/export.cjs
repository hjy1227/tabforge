const fs = require('fs');
const at = require('@coderline/alphatab');
const [input, output] = process.argv.slice(2);
const settings = new at.Settings(); settings.importer.gp3To5encoding = 'utf-8';
const score = at.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(fs.readFileSync(input)), settings);
const bytes = new at.exporter.Gp7Exporter().export(score, new at.Settings());
fs.writeFileSync(output, bytes);
const reread = at.importer.ScoreLoader.loadScoreFromBytes(bytes, new at.Settings());
function signature(s) {
 return JSON.stringify({tempo:s.tempo, bars:s.masterBars.map(b=>[b.timeSignatureNumerator,b.timeSignatureDenominator]), tracks:s.tracks.map(t=>t.staves.map(st=>({tuning:st.stringTuning.tunings,bars:st.bars.map(b=>b.voices.map(v=>v.beats.map(bt=>[bt.duration,bt.dots,bt.tupletNumerator,bt.tupletDenominator,bt.notes.map(n=>[n.string,n.fret,n.isDead,n.isGhost,n.isPalmMute,n.isHammerPullOrigin,n.slideOutType,n.vibrato])])))})))});
}
if(signature(score)!==signature(reread)) throw Error('GP round-trip mismatch');
console.log('GP round-trip verified');
