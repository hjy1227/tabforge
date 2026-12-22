/* Display-only alphaTab model. Never written back to recognition or export. */
function buildReviewScore(data,at){
 const M=at.model,source=data.score,score=new M.Score(),track=new M.Track(),staff=new M.Staff();
 score.title=source.title;score.tempo=source.bpm;score.addTrack(track);track.name='Bass';track.addStaff(staff);
 track.playbackInfo.program=33;track.defaultSystemsLayout=4;
 staff.stringTuning.tunings=[...source.tuning];staff.showStandardNotation=true;staff.showTablature=true;
 staff.displayTranspositionPitch=-12;
 const red=new M.Color(198,40,40);
 function paint(object,Style,Elements){object.style=new Style();for(const value of Object.values(Elements))if(typeof value==='number')object.style.colors.set(value,red);}
 source.measures.forEach((measure,mi)=>{
  const master=new M.MasterBar();master.timeSignatureNumerator=(measure.meter||[])[0]||source.numerator;
  master.timeSignatureDenominator=(measure.meter||[])[1]||source.denominator;master.isRepeatStart=measure.repeat_start;master.repeatCount=measure.repeat_end;master.alternateEndings=measure.alternate_ending;
  score.addMasterBar(master);const bar=new M.Bar();bar.clef=M.Clef.F4;staff.addBar(bar);const voice=new M.Voice();bar.addVoice(voice);
  const beats=measure.beats.length?measure.beats:[{notes:[],denominator:null,rest:true}];
  beats.forEach((original,bi)=>{
   const beat=new M.Beat();voice.addBeat(beat);beat.isEmpty=false;beat.duration=original.denominator||4;
   beat.dots=original.dotted?1:0;if(original.triplet){beat.tupletNumerator=3;beat.tupletDenominator=2;}
   const problems=data.problems.filter(p=>p.severity!=='info'&&((p.measure===mi&&p.beat===bi)||
    (p.source&&original.notes.some(n=>n.source?.length&&Math.abs(n.source[0]-p.source[0])<1&&Math.abs(n.source[1]-p.source[1])<1)&&(p.frame==null||p.frame===measure.frame))));
   const unknown=original.denominator==null||!measure.beats.length;
   if(unknown||problems.length)paint(beat,M.BeatStyle,M.BeatSubElement);
   if(bi===0&&data.problems.some(p=>p.severity!=='info'&&p.measure===mi&&p.beat==null)){
    beat.text='•';if(!beat.style)beat.style=new M.BeatStyle();beat.style.colors.set(M.BeatSubElement.Effects,red);
   }
   if(!original.rest)original.notes.forEach((n,ni)=>{
    const note=new M.Note();note.string=source.tuning.length-n.string+1;note.fret=n.fret??0;
    note.isDead=n.fret==null||n.effects.includes('闷音');note.isTieDestination=n.tie;
    note.isHammerPullOrigin=n.effects.includes('击勾弦');note.isGhost=n.effects.includes('幽灵音');note.isPalmMute=n.effects.includes('制音');note.isLetRing=n.effects.includes('延音保持');
    note.vibrato=n.effects.includes('揉弦')?M.VibratoType.Slight:M.VibratoType.None;
    note.accentuated=n.effects.includes('重音')?M.AccentuationType.Normal:M.AccentuationType.None;
    if(n.effects.includes('自然泛音')){note.harmonicType=M.HarmonicType.Natural;note.harmonicValue=n.fret??0;}
    if(n.effects.includes('拍弦'))beat.slap=true;
    if(n.effects.includes('勾拉弦'))beat.pop=true;
    if(n.effects.includes('点弦'))beat.tap=true;
    note.slideOutType=n.effects.includes('圆滑滑音')?M.SlideOutType.Legato:n.effects.includes('滑音')?M.SlideOutType.Shift:n.effects.includes('滑出上')?M.SlideOutType.OutUp:n.effects.includes('滑出下')?M.SlideOutType.OutDown:M.SlideOutType.None;
    note.slideInType=n.effects.includes('滑入上')?M.SlideInType.IntoFromBelow:n.effects.includes('滑入下')?M.SlideInType.IntoFromAbove:M.SlideInType.None;
    if(n.slur)beat.isLegatoOrigin=true;
    if(unknown||n.fret==null||problems.some(p=>p.note==null||p.note===ni))paint(note,M.NoteStyle,M.NoteSubElement);
    beat.addNote(note);
   });
  });
 });
 score.finish(new at.Settings());return score;
}
if(typeof module!=='undefined')module.exports={buildReviewScore};
