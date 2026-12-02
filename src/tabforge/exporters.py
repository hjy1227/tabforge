from pathlib import Path
import subprocess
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
            for n in ([] if b.rest else b.notes):
                note=gp.models.Note(beat,value=n.fret,string=n.string,type=gp.models.NoteType.dead if '闷音' in n.effects else gp.models.NoteType.normal)
                for label,attr in [('幽灵音','ghostNote'),('揉弦','vibrato'),('制音','palmMute'),('重音','accentuatedNote'),('击勾弦','hammer')]:
                    setattr(note.effect,attr,label in n.effects)
                if '滑音' in n.effects: note.effect.slides=[gp.models.SlideType.shiftSlideTo]
                beat.notes.append(note)
    return result

def signature(s):
    def event(beat):
        tempo=beat.effect.mixTableChange
        return (beat.duration.value,beat.duration.isDotted,beat.duration.tuplet.enters,
                beat.duration.tuplet.times,beat.status.name,
                tempo.tempo.value if tempo and tempo.tempo else None,
                [(n.string,n.value,n.type,n.effect.ghostNote,n.effect.vibrato,
                  n.effect.palmMute,n.effect.accentuatedNote,n.effect.hammer,n.effect.slides) for n in beat.notes])
    return (s.tempo,s.title,s.artist,
            [(h.timeSignature.numerator,h.timeSignature.denominator.value,h.isRepeatOpen,h.repeatClose) for h in s.measureHeaders],
            [([(x.number,x.value) for x in t.strings],[[[event(b) for b in v.beats] for v in m.voices] for m in t.measures]) for t in s.tracks])

def export_gp5(s,path):
    data = song(s)
    gp.write(data,str(path),version=(5,1,0),encoding='utf-8')
    if signature(data) != signature(gp.parse(str(path),encoding='utf-8')):
        raise ValueError('GP5 重新解析结果不一致')

def export_gp(s,path):
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        intermediate = Path(d)/'score.gp5'
        export_gp5(s,intermediate)
        subprocess.run(['node',str(ROOT/'web/export.cjs'),str(intermediate),str(Path(path).resolve())],check=True,capture_output=True,text=True,timeout=60)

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
                c.setFillColorRGB(1,1,1); c.rect(x-width/2-2,yy-6,width+4,12,fill=1,stroke=0)
                c.setFillColorRGB(0,0,0); c.setFont('Helvetica',11); c.drawCentredString(x,yy-4,text)
                if n.effects:
                    c.setFont('STSong-Light',7); c.drawCentredString(x,yy+5,'/'.join(n.effects))
            c.setFont('Helvetica',8); c.drawCentredString(x,y-depth-18,('rest ' if b.rest else '')+f'1/{b.denominator}'+('.' if b.dotted else '')+(' (3:2)' if b.triplet else ''))
        y-=depth+68
    c.save()
