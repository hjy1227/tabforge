// Read-only reference inspection, independent of screenshot recognition.
const fs = require('fs');
const at = require('@coderline/alphatab');
const input = process.argv[2];
if (!input) throw new Error('Usage: node scripts/inspect_reference.cjs reference.gp');
const score = at.importer.ScoreLoader.loadScoreFromBytes(
    new Uint8Array(fs.readFileSync(input)), new at.Settings());
const report = {
    file: input,
    title: score.title,
    bpm: score.tempo,
    measures: score.masterBars.length,
    tracks: score.tracks.map(track => ({
        name: track.name,
        staves: track.staves.map(staff => ({
            tuning: staff.stringTuning.tunings,
            measures: staff.bars.map((bar,index) => ({
                number: index + 1,
                meter: [score.masterBars[index].timeSignatureNumerator,
                    score.masterBars[index].timeSignatureDenominator],
                beats: bar.voices[0].beats.map(beat => ({
                    denominator: beat.duration,
                    dots: beat.dots,
                    rest: beat.isRest,
                    notes: beat.notes.map(note => ({string:note.string,fret:note.fret}))
                }))
            }))
        }))
    }))
};
console.log(JSON.stringify(report, null, 2));
