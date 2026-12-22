from dataclasses import dataclass, field, asdict
from fractions import Fraction
import json
from pathlib import Path

SUPPORTED_EFFECTS={'闷音','幽灵音','揉弦','制音','重音','击勾弦','滑音','圆滑滑音','滑出上','滑出下','滑入上','滑入下','自然泛音','拍弦','勾拉弦','点弦','延音保持'}

@dataclass
class Note:
    string: int
    fret: int | None
    source: list[float] = field(default_factory=list)
    confidence: dict = field(default_factory=dict)
    manual: bool = False
    effects: list[str] = field(default_factory=list)
    tie: bool = False
    slur: bool = False
    structure_origin: str = ''

@dataclass
class Beat:
    notes: list[Note] = field(default_factory=list)
    denominator: int | None = None
    rhythm_origin: str = "unknown"
    rest: bool = False
    suggested_denominator: int | None = None
    dotted: bool = False
    triplet: bool = False
    onset_frame: int | None = None
    source: list[float] = field(default_factory=list)
    rhythm_evidence: list[dict] = field(default_factory=list)

@dataclass
class Measure:
    beats: list[Beat] = field(default_factory=list)
    source: list[float] = field(default_factory=list)
    frame: int | None = None
    partial: bool = False
    meter: list[int] = field(default_factory=list)
    tempo: int | None = None
    repeat_start: bool = False
    repeat_end: int = 0
    alternate_ending: int = 0
    structure_evidence: list[dict] = field(default_factory=list)

@dataclass
class Score:
    title: str = "未命名"
    bpm: int = 120
    numerator: int = 4
    denominator: int = 4
    tuning: list[int] = field(default_factory=lambda: [43, 38, 33, 28])
    measures: list[Measure] = field(default_factory=list)
    source: str = ""
    crop: list[int] = field(default_factory=list)
    issues: list[str | dict] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)
    schema_version: int = 1
    pages: list[int] = field(default_factory=list)
    author: str = ''

    def save(self, path):
        path = Path(path)
        temp = path.with_suffix(path.suffix + '.tmp')
        temp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(path)

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        if data.get('schema_version') != 1:
            raise ValueError('不支持的项目版本')
        data['measures'] = [Measure(beats=[Beat(notes=[Note(**n) for n in b.pop('notes')], **b) for b in m.pop('beats')], **m) for m in data['measures']]
        return cls(**data)

def validate(s, export=False, detailed=False):
    issues = []
    def add(message, measure=None, beat=None, note=None,field=None):
        issues.append(dict(message=message, measure=measure, beat=beat, note=note,field=field,severity='error'))
    if not 20 <= s.bpm <= 400 or len(s.tuning) not in (4,5,6) or any(not 0 <= x <= 127 for x in s.tuning):
        add('BPM 或调弦无效')
    if s.numerator < 1 or s.denominator not in (1,2,4,8,16):
        add('拍号无效')
    if not s.measures:
        add('没有可导出的音符')
    for i,m in enumerate(s.measures):
        if not 0<=m.alternate_ending<=255 or m.repeat_end not in (0,*range(2,33)):
            add(f'小节 {i+1}：反复或房号无效',i)
        meter=m.meter or [s.numerator,s.denominator]
        if len(meter)!=2 or meter[0]<1 or meter[1] not in (1,2,4,8,16):
            add(f'小节 {i+1}：拍号无效',i); continue
        if m.tempo is not None and not 20<=m.tempo<=400: add(f'小节 {i+1}：速度无效',i)
        total = Fraction(0)
        duration_known=True
        for bi,b in enumerate(m.beats):
            if b.denominator not in (1,2,4,8,16,32):
                duration_known=False
                add(f'小节 {i+1} / 事件 {bi+1}：时值待确认', i, bi,field='duration')
            else:
                total += Fraction(1,b.denominator)*(Fraction(3,2) if b.dotted else 1)*(Fraction(2,3) if b.triplet else 1)
            strings = [n.string for n in b.notes]
            if len(strings) != len(set(strings)):
                add(f'小节 {i+1}：同弦同时出现多个音符', i, bi,field='string')
            for ni,n in enumerate([] if b.rest else b.notes):
                if set(n.effects)-SUPPORTED_EFFECTS:
                    add(f'小节 {i+1}：含未支持的技巧',i,bi,ni,field='effects')
                if not 1 <= n.string <= len(s.tuning) or n.fret is None or not 0 <= n.fret <= 36:
                    add(f'小节 {i+1}：弦位或品位待确认', i, bi, ni,field='string' if not 1<=n.string<=len(s.tuning) else 'fret')
            articulations={effect for n in b.notes for effect in n.effects if effect in {'拍弦','勾拉弦','点弦'}}
            if len(articulations)>1: add(f'小节 {i+1}：同时事件包含冲突的拍弦技巧',i,bi,field='effects')
        capacity=Fraction(*meter)
        if (duration_known or total>capacity) and total!=capacity and not (m.partial and 0<total<capacity):
            add(f'小节 {i+1}：总时值 {total} 与拍号不同（可能是弱起或漏识别）', i)
    events=[(mi,bi,b) for mi,m in enumerate(s.measures) for bi,b in enumerate(m.beats)]
    repeat_stack=[]
    for mi,measure in enumerate(s.measures):
        if measure.repeat_start: repeat_stack.append(mi)
        if measure.repeat_end and repeat_stack: repeat_stack.pop()
    for mi in repeat_stack: add(f'小节 {mi+1}：反复开始没有结束标记',mi)
    previous={}
    for position,(mi,bi,beat) in enumerate(events):
        for ni,note in enumerate(beat.notes if not beat.rest else []):
            if note.tie:
                before=previous.get(note.string)
                if before is None or before.fret!=note.fret or '闷音' in note.effects:
                    add(f'小节 {mi+1}：延音缺少相邻同弦同品位前音',mi,bi,ni,field='tie')
            if note.slur or set(note.effects)&{'击勾弦','滑音','圆滑滑音'}:
                next_beat=events[position+1][2] if position+1<len(events) else None
                if next_beat is None or next_beat.rest or not next_beat.notes:
                    add(f'小节 {mi+1}：连奏技巧缺少后续音符',mi,bi,ni,field='slur' if note.slur else 'effects')
                elif not note.slur and not any(n.string==note.string for n in next_beat.notes):
                    add(f'小节 {mi+1}：击勾弦或滑音缺少同弦后音',mi,bi,ni,field='effects')
        previous={n.string:n for n in beat.notes} if not beat.rest else {}
    return issues if detailed else [x['message'] for x in issues]
