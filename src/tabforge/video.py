"""Local, fixed-page video sampling. Frame indices always refer to the source."""
from contextlib import contextmanager
from pathlib import Path
import cv2
import numpy as np
from .model import Score
from .recognition import recognize_frame
from .overlap import page_ink, vertical_shift, shared_measures
from .cursor import highlight_x,crossings
from .cache import PageCache


def is_video(path):
    return Path(path).suffix.lower() in {'.mp4','.mov','.mkv','.avi','.webm'}


@contextmanager
def open_video(path):
    capture=cv2.VideoCapture(str(path))
    try:
        fps=capture.get(cv2.CAP_PROP_FPS)
        count=int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if not capture.isOpened() or fps<=0 or count<1:
            raise ValueError('视频无法解码或缺少时间信息')
        yield capture,fps,count
    finally:
        capture.release()


def frame_at(capture,index):
    capture.set(cv2.CAP_PROP_POS_FRAMES,index)
    ok,frame=capture.read()
    if not ok: raise ValueError(f'无法读取视频第 {index+1} 帧')
    return frame


def region(frame,crop):
    if not crop: return frame
    x,y,w,h=crop
    return frame[y:y+h,x:x+w]


def fingerprint(frame):
    gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
    ink=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,21,12)
    return cv2.resize(ink,(320,120),interpolation=cv2.INTER_AREA).astype(np.float32)


def stable_pages(path,crop,cancel,progress):
    with open_video(path) as (cap,fps,count):
        previous=None
        best=None
        samples=0
        strength=0
        for index in range(0,count,max(1,round(fps/2))):
            if cancel(): raise InterruptedError('已取消')
            frame=frame_at(cap,index)
            roi=region(frame,crop)
            current=fingerprint(roi)
            change=previous is None or np.abs(previous-current).sum()/max(1,(previous+current).sum())>.22
            if change:
                if samples>=2: yield best
                previous=current
                samples=0
                strength=-1
            sharpness=cv2.Laplacian(current,cv2.CV_32F).var()
            if sharpness>strength:
                best=index,frame
                strength=sharpness
            samples+=1
            progress(int(100*(index+1)/count))
        if samples>=2 or count<=fps/2: yield best


def recognize_video(path,crop=None,cancel=lambda:False,progress=lambda value:None,strings=4,track_cursor=False):
    from rapidocr import RapidOCR
    engine=RapidOCR()
    score=Score(title=Path(path).stem,source=str(Path(path).resolve()),crop=crop or [])
    last_ink=None
    last_positions=[]
    last_measures=[]
    cache=PageCache(path,crop,strings)
    for index,frame in stable_pages(path,crop,cancel,lambda n:progress(round(n*.75)) if track_cursor else progress(n)):
        score.pages.append(index)
        try:
            page=cache.load(index)
            if page is None:
                page=recognize_frame(frame,path,crop,cancel,engine=engine,strings=strings)
                cache.save(index,page)
        except ValueError as error:
            last_ink=None
            score.issues.append(dict(message=f'第 {index+1} 帧：{error}',frame=index))
            continue
        score.tuning=page.tuning
        for measure in page.measures: measure.frame=index
        ink=page_ink(region(frame,crop))
        shift=vertical_shift(last_ink,ink) if last_ink is not None else None
        matches={} if shift is None else shared_measures(last_measures,page.measures,shift)
        # Only join a continuous suffix to a continuous prefix. Missing
        # measures in either OCR result make the reading order ambiguous.
        length=len(matches)
        if any(matches.get(i)!=len(last_measures)-length+i for i in range(length)):
            matches={}
        if shift is not None and not matches:
            score.issues.append(dict(message='相邻谱页有重叠，小节边界未完整对齐，请核对换页处',frame=index))
        positions=[]
        for i,measure in enumerate(page.measures):
            if i in matches:
                pos=last_positions[matches[i]]
                if not score.measures[pos].beats and measure.beats:
                    score.measures[pos]=measure
            else:
                pos=len(score.measures)
                score.measures.append(measure)
            positions.append(pos)
        last_ink,last_positions,last_measures=ink,positions,page.measures
        for issue in page.issues:
            if isinstance(issue,dict): score.issues.append(dict(issue,frame=index))
            elif issue not in score.issues: score.issues.append(issue)
    if not score.pages: raise ValueError('没有检测到稳定谱页，请框选固定谱面区域后重试。')
    if not score.measures:
        score.issues.append('未识别出四弦音符。可导出原始视频谱页 PDF，或调整框选后重试。')
    if track_cursor and score.measures:
        annotate_cursor(path,score,cancel,progress)
    progress(100)
    return score


def annotate_cursor(path,score,cancel,progress):
    with open_video(path) as (cap,fps,count):
        for pi,index in enumerate(score.pages):
            rows={}
            for measure in score.measures:
                if measure.frame==index:
                    _,y,_,h=measure.source
                    rows.setdefault((y,h),[]).extend(b for b in measure.beats if b.notes)
            if not rows: continue
            signature=fingerprint(region(frame_at(cap,index),score.crop))
            start=(score.pages[pi-1]+index)//2 if pi else 0
            end=(score.pages[pi+1]+index)//2 if pi+1<len(score.pages) else count
            tracks={row:[] for row in rows}
            for f in range(start,end,max(1,round(fps/4))):
                if cancel(): raise InterruptedError('已取消')
                frame=frame_at(cap,f)
                ink=fingerprint(region(frame,score.crop))
                if np.abs(signature-ink).sum()/max(1,(signature+ink).sum())>.22: continue
                for row in rows:
                    x=highlight_x(frame,*row)
                    if x is not None: tracks[row].append((f,x))
            for row,beats in rows.items():
                notes=[(i,b.notes[0].source[0]) for i,b in enumerate(beats)]
                for i,f in crossings(tracks[row],notes,fps).items(): beats[i].onset_frame=f
            progress(75+round(25*(pi+1)/len(score.pages)))


def export_source_pages(score,path):
    from io import BytesIO
    from reportlab.lib.pagesizes import A4,landscape
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas
    if not score.pages: raise ValueError('请先识别视频以提取稳定谱页')
    pdf=Canvas(str(path))
    with open_video(score.source) as (cap,fps,_):
        for index in score.pages:
            roi=region(frame_at(cap,index),score.crop)
            h,w=roi.shape[:2]
            pw,ph=landscape(A4) if w>h else A4
            pdf.setPageSize((pw,ph))
            scale=min((pw-40)/w,(ph-60)/h)
            png=cv2.imencode('.png',roi)[1]
            pdf.drawImage(ImageReader(BytesIO(png.tobytes())),(pw-w*scale)/2,(ph-h*scale)/2,w*scale,h*scale)
            pdf.drawString(20,14,f'{index/fps:.2f} s')
            pdf.showPage()
    pdf.save()
