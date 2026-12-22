from pathlib import Path
import subprocess
import os
import guitarpro as gp
from .model import validate

ROOT = Path(__file__).resolve().parents[2]

def song(s):
    errors = validate(s)
    if errors:
        raise ValueError('\n'.join(errors))
    result = gp.models.Song()
    result.title = s.title
    result.artist=s.author
    result.tempo = s.bpm
    track = result.tracks[0]
    track.name = 'Bass'
    track.channel.instrument = 33
    track.strings = [gp.models.GuitarString(i+1,t) for i,t in enumerate(s.tuning)]
    track.measures.clear()
    result.measureHeaders.clear()
    for i,m in enumerate(s.measures):
        header = gp.models.MeasureHeader(number=i+1)
        header.timeSignature.numerator,header.timeSignature.denominator.value=m.meter or [s.numerator,s.denominator]
        header.isRepeatOpen=m.repeat_start
        header.repeatClose=m.repeat_end-1 if m.repeat_end else -1
        header.repeatAlternative=m.alternate_ending
        result.measureHeaders.append(header)
        measure = gp.models.Measure(track,header)
        track.measures.append(measure)
        voice = measure.voices[0]
        for b in m.beats:
            beat = gp.models.Beat(voice)
            beat.status = gp.models.BeatStatus.rest if b.rest else gp.models.BeatStatus.normal
            beat.duration.value = b.denominator
            beat.duration.isDotted=b.dotted
            if b.triplet: beat.duration.tuplet=gp.models.Tuplet(3,2)
            voice.beats.append(beat)
            if len(voice.beats)==1 and m.tempo is not None:
                beat.effect.mixTableChange=gp.models.MixTableChange(tempo=gp.models.MixTableItem(value=m.tempo))
            for n in ([] if b.rest else sorted(b.notes,key=lambda note:note.string)):
                note=gp.models.Note(beat,value=n.fret,string=n.string,type=gp.models.NoteType.dead if '闷音' in n.effects else gp.models.NoteType.normal)
                if n.tie: note.type=gp.models.NoteType.tie
                for label,attr in [('幽灵音','ghostNote'),('揉弦','vibrato'),('制音','palmMute'),('重音','accentuatedNote'),('击勾弦','hammer')]:
                    setattr(note.effect,attr,label in n.effects)
                for label,style in [('滑音',gp.models.SlideType.shiftSlideTo),('圆滑滑音',gp.models.SlideType.legatoSlideTo),('滑出上',gp.models.SlideType.outUpwards),('滑出下',gp.models.SlideType.outDownwards),('滑入上',gp.models.SlideType.intoFromBelow),('滑入下',gp.models.SlideType.intoFromAbove)]:
                    if label in n.effects: note.effect.slides.append(style)
                if '自然泛音' in n.effects: note.effect.harmonic=gp.models.NaturalHarmonic()
                note.effect.letRing='延音保持' in n.effects
                for label,style in [('拍弦',gp.models.SlapEffect.slapping),('勾拉弦',gp.models.SlapEffect.popping),('点弦',gp.models.SlapEffect.tapping)]:
                    if label in n.effects: beat.effect.slapEffect=style
                beat.notes.append(note)
    return result

def signature(s):
    def event(beat):
        tempo=beat.effect.mixTableChange
        return (beat.duration.value,beat.duration.isDotted,beat.duration.tuplet.enters,
                beat.duration.tuplet.times,beat.status.name,beat.effect.slapEffect,
                tempo.tempo.value if tempo and tempo.tempo else None,
                [(n.string,n.value,n.type,n.effect.ghostNote,n.effect.vibrato,
                  n.effect.palmMute,n.effect.accentuatedNote,n.effect.hammer,n.effect.slides,n.effect.harmonic,n.effect.letRing) for n in beat.notes])
    return (s.tempo,s.title,s.artist,
            [(h.timeSignature.numerator,h.timeSignature.denominator.value,h.isRepeatOpen,h.repeatClose,h.repeatAlternative) for h in s.measureHeaders],
            [([(x.number,x.value) for x in t.strings],[[[event(b) for b in v.beats] for v in m.voices] for m in t.measures]) for t in s.tracks])

def export_gp5(s,path,allow_partial=False):
    if not allow_partial and any(m.partial for m in s.measures):
        raise ValueError('GP5 当前不能明确保存弱起标记，请使用 GP 导出')
    if any(n.slur for m in s.measures for b in m.beats for n in b.notes):
        raise ValueError('GP5 当前不能保留独立圆滑线，请使用 GP 导出或手动明确对应演奏技巧')
    data = song(s)
    gp.write(data,str(path),version=(5,1,0),encoding='utf-8')
    if signature(data) != signature(gp.parse(str(path),encoding='utf-8')):
        raise ValueError('GP5 重新解析结果不一致')

def export_gp(s,path):
    import tempfile
    import json
    from copy import deepcopy
    errors=validate(s)
    if errors: raise ValueError('\n'.join(errors))
    if any(m.partial for m in s.measures[1:]):
        raise ValueError('GP 当前仅支持首小节弱起，曲中不完整小节需人工确认')
    with tempfile.TemporaryDirectory() as d:
        intermediate = Path(d)/'score.gp5'
        working=deepcopy(s)
        for measure in working.measures:
            for beat in measure.beats:beat.notes.sort(key=lambda note:note.string)
        events=[(mi,bi,b) for mi,m in enumerate(working.measures) for bi,b in enumerate(m.beats)]
        slurs=[]
        for index,(mi,bi,beat) in enumerate(events):
            for ni,n in enumerate(beat.notes):
                if n.slur:
                    if index+1>=len(events) or len(events[index+1][2].notes)!=1:
                        raise ValueError('圆滑线需要明确的下一个单音事件')
                    tm,tb,_=events[index+1]
                    slurs.append([mi,bi,ni,tm,tb,0])
                    n.slur=False
        export_gp5(working,intermediate,allow_partial=True)
        metadata=Path(d)/'structure.json'
        metadata.write_text(json.dumps(dict(slurs=slurs,anacrusis=bool(s.measures and s.measures[0].partial))),encoding='utf8')
        subprocess.run(['node',str(ROOT/'web/export.cjs'),str(intermediate),str(Path(path).resolve()),str(metadata)],check=True,capture_output=True,text=True,timeout=60,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)

def export_pdf(s,path,wide=False):
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    if validate(s):
        raise ValueError('\n'.join(validate(s)))
    pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
    size=A4[::-1] if wide else A4
    c = canvas.Canvas(str(path),pagesize=size)
    w,h=size
    def header():
        c.setFont('STSong-Light',18); c.drawString(40,h-42,s.title)
        c.setFont('STSong-Light',10); c.drawString(40,h-63,f'{s.author}   Bass TAB  |  BPM {s.bpm}  |  {s.numerator}/{s.denominator}  |  MIDI tuning {s.tuning}')
    header(); y=h-110
    for i,m in enumerate(s.measures):
        if y<100:
            c.showPage(); header(); y=h-110
        markers=[str(i+1)]
        if m.tempo: markers.append(f'BPM {m.tempo}')
        if m.meter: markers.append('/'.join(map(str,m.meter)))
        if m.repeat_start: markers.append('|:')
        if m.repeat_end: markers.append(f':| x{m.repeat_end}')
        if m.alternate_ending: markers.append('ending '+','.join(str(j+1) for j in range(8) if m.alternate_ending&(1<<j)))
        c.setFont('Helvetica',10); c.drawString(40,y+15,'   '.join(markers))
        depth=(len(s.tuning)-1)*14
        for line in range(len(s.tuning)):
            c.line(40,y-line*14,w-40,y-line*14)
        c.line(40,y,40,y-depth); c.line(w-40,y,w-40,y-depth)
        for j,b in enumerate(m.beats):
            x=65+j*(w-125)/max(1,len(m.beats))
            for n in ([] if b.rest else b.notes):
                yy=y-(n.string-1)*14
                text='X' if '闷音' in n.effects else str(n.fret); width=c.stringWidth(text,'Helvetica',11)
                if n.tie: text='~'+text
                c.setFillColorRGB(1,1,1); c.rect(x-width/2-2,yy-6,width+4,12,fill=1,stroke=0)
                c.setFillColorRGB(0,0,0); c.setFont('Helvetica',11); c.drawCentredString(x,yy-4,text)
                if n.effects:
                    c.setFont('STSong-Light',7); c.drawCentredString(x,yy+5,'/'.join(n.effects))
                if n.slur:
                    c.setFont('STSong-Light',7); c.drawCentredString(x,yy-13,'圆滑线起')
                    if j+1<len(m.beats) and m.beats[j+1].notes:
                        target=m.beats[j+1].notes[0]
                        nx=65+(j+1)*(w-125)/max(1,len(m.beats))
                        ny=y-(target.string-1)*14
                        c.bezier(x+6,yy-6,x+(nx-x)*.3,yy-18,x+(nx-x)*.7,ny-18,nx-6,ny-6)
            c.setFont('Helvetica',8); c.drawCentredString(x,y-depth-18,('rest ' if b.rest else '')+f'1/{b.denominator}'+('.' if b.dotted else '')+(' (3:2)' if b.triplet else ''))
        y-=depth+68
    c.save()
