"""Local recovery and explicit, path-free annotation export."""
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from datetime import datetime
import json

from .model import validate
from .video import is_video,open_video


def autosave_path(directory,project):
    if project:return Path(str(project)+'.autosave.json')
    return directory/(datetime.now().strftime('%Y%m%d-%H%M%S-')+uuid4().hex[:8]+'.autosave.json')


def check_source(score,path):
    def kind(p):
        return 'video' if is_video(p) else 'pdf' if Path(p).suffix.lower()=='.pdf' else 'image'
    if kind(path)!=kind(score.source):raise ValueError('请选择同类型的原始素材')
    if is_video(path):
        with open_video(path) as (cap,_,count):
            size=int(cap.get(3)),int(cap.get(4))
    elif kind(path)=='pdf':
        import pymupdf
        from .pdf_input import render_page
        with pymupdf.open(path) as doc:
            count=len(doc)
            if doc.needs_pass:raise ValueError('PDF 需要密码')
            sizes={i:render_page(doc,i).shape[:2][::-1] for i in {m.frame or 0 for m in score.measures} if 0<=i<count}
            size=render_page(doc,0).shape[:2][::-1]
    else:
        from PySide6.QtGui import QImageReader
        reader=QImageReader(str(path))
        if not reader.canRead():raise ValueError('图片无法读取')
        size=reader.size().toTuple()
        count=1
    indices=score.pages+[m.frame for m in score.measures if m.frame is not None]
    indices.extend(b.onset_frame for m in score.measures for b in m.beats if b.onset_frame is not None)
    if any(not 0<=i<count for i in indices):raise ValueError('素材帧数或页数不足，无法恢复定位')
    for m in score.measures:
        w,h=sizes[m.frame or 0] if kind(path)=='pdf' else size
        if any(box and not (0<=box[0]<=w and 0<=box[1]<=h)
               for box in [m.source]+[n.source for b in m.beats for n in b.notes]):
            raise ValueError('原谱坐标超出新素材范围')
    if score.crop:
        x,y,w,h=score.crop
        if x+w>size[0] or y+h>size[1]:raise ValueError('框选区域超出新素材范围')


def annotations(score):
    errors=validate(score,export=True)
    if errors:raise ValueError('请先修正乐谱：'+str(errors[0]))
    bars=[]
    for m in score.measures:
        beats=[]
        for b in m.beats:
            notes=[{k:getattr(n,k) for k in ('source','string','fret','effects','manual','tie','slur')}
                   for n in b.notes if not b.rest]
            beats.append(dict(box=b.source,notes=notes,rest=b.rest,duration=b.denominator,
                              dotted=b.dotted,triplet=b.triplet,manual=b.rhythm_origin=='manual'))
        bars.append(dict(frame=m.frame,box=m.source,meter=m.meter or [score.numerator,score.denominator],beats=beats))
    edits=[{k:v for k,v in edit.items() if k in ('action','measure','beat','note','string','operation','fret')
            and isinstance(v,(int,str))} for edit in score.history]
    return dict(format='tabforge-labels-1',tuning=score.tuning,measures=bars,edits=edits)


def publish(path,write,cancel=lambda:False):
    path=Path(path)
    with TemporaryDirectory(dir=path.parent) as tmp:
        staged=Path(tmp)/path.name
        if cancel():return
        write(staged)
        if not cancel():staged.replace(path)


def save_annotations(score,path):
    payload=json.dumps(annotations(score),ensure_ascii=False,indent=2)
    publish(path,lambda target:target.write_text(payload,encoding='utf8'))
