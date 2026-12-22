"""Local, fixed-page video sampling. Frame indices always refer to the source."""
from contextlib import contextmanager
from pathlib import Path
import cv2
import numpy as np
from .model import Score,Measure
from .rests import recognize_rectangular_rests
from .recognition import recognize_frame,systems
from .overlap import page_ink, vertical_shift, shared_measures,horizontal_shift,shared_horizontal_measures
from .cursor import highlight_x,crossings
from .cache import PageCache
from .structure import connect_system_ties,expand_visible_multirests
from .overlap import row_overlap
from .repeats import resolve_ending_passes


def printed_bars(measures):
    """An expanded multi-rest still occupies just one printed rectangle."""
    groups=[]
    for m in measures:
        if (groups and m.source and groups[-1][0].source==m.source and m.beats
                and m.beats[0].rhythm_origin=='auto_multirest'):
            groups[-1].append(m)
        else:groups.append([m])
    return groups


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


class PreviewReader:
    """Reuse one local decoder and decode short forward seeks sequentially."""
    def __init__(self):
        self.path=None
        self.stream=None

    def close(self):
        if self.stream is not None:
            self.stream.__exit__(None,None,None)
            self.stream=None
            self.path=None

    def read(self,path,index):
        if self.path!=path:
            self.close()
            stream=open_video(path)
            self.cap,self.fps,self.count=stream.__enter__()
            self.path=path
            self.stream=stream
        current=round(self.cap.get(cv2.CAP_PROP_POS_FRAMES))
        if 0<=index-current<=12:
            for _ in range(index-current):
                if not self.cap.grab():break
            else:
                ok,frame=self.cap.read()
                if ok:return frame
        return frame_at(self.cap,index)


def region(frame,crop):
    if not crop: return frame
    x,y,w,h=crop
    return frame[y:y+h,x:x+w]


def fingerprint(frame):
    gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
    ink=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,21,12)
    return cv2.resize(ink,(320,120),interpolation=cv2.INTER_AREA).astype(np.float32)


def score_sharpness(frame):
    """Measure original score strokes, before fingerprint downsampling.

    Page comparison is intentionally coarse; tiny flags, hollow counters and
    technique letters need the original pixels for representative selection.
    """
    gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray,cv2.CV_32F).var())


def score_crop(frame):
    """Exclude changing movie backgrounds using actual TAB line geometry."""
    groups,_=systems(frame)
    if not groups: return None
    if len(groups)>=2: return [0,0,frame.shape[1],frame.shape[0]]
    gap=float(np.median([np.median(np.diff(g)) for g in groups]))
    top=max(0,round(groups[0][0]-12*gap)); bottom=min(frame.shape[0],round(groups[-1][-1]+gap))
    return [0,top,frame.shape[1],bottom-top]


def initial_score_crop(cap,fps,count):
    candidates=[score_crop(frame_at(cap,min(count-1,round(fps*t)))) for t in (0,1,2)]
    candidates=[c for c in candidates if c]
    if not candidates: return None
    top=min(c[1] for c in candidates); bottom=max(c[1]+c[3] for c in candidates)
    return [0,top,candidates[0][2],bottom-top]


def stable_pages(path,crop,cancel,progress):
    with open_video(path) as (cap,fps,count):
        crop=crop or initial_score_crop(cap,fps,count)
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
            sharpness=score_sharpness(roi)
            if sharpness>strength:
                best=index,frame
                strength=sharpness
            samples+=1
            progress(int(100*(index+1)/count))
        if samples>=2 or count<=fps/2: yield best


def retry_whole_rests(image,rows,measures,ox,oy):
    """Recheck small hanging rectangles lost to pixel rounding on video."""
    previous=0
    for row in rows:
        center=(row[0]+row[-1])/2+oy
        empty=[m for m in measures if not m.beats and m.source and abs(m.source[1]-center)<3]
        if empty and np.median(np.diff(row))<=13:
            scaled=[Measure(source=[2*v for v in m.source]) for m in empty]
            large=cv2.resize(image[:row[-1]+1],None,fx=2,fy=2)
            recognize_rectangular_rests(large,[2*v for v in row],scaled,2*previous,2*ox,2*oy)
            for m,candidate in zip(empty,scaled):
                if len(candidate.beats)!=1:continue
                beat=candidate.beats[0]
                if beat.denominator!=1 or not beat.rest:continue
                beat.source=[v/2 for v in beat.source]
                if abs(beat.source[0]-m.source[0])>m.source[2]*.25:continue
                beat.rhythm_evidence[0].update(source=beat.source.copy(),scale=2)
                m.beats.append(beat)
        previous=row[-1]


def page_systems(image,strings):
    groups,_=systems(image,strings)
    if len(groups)<2:return None
    height=np.median([g[-1]-g[0] for g in groups])
    for row in systems(image[:,:image.shape[1]//3],strings)[0]:
        if all(abs(g[0]-row[0])>height for g in groups):groups.append(row)
    return sorted((g for g in groups if abs(g[-1]-g[0]-height)<height*.2),key=lambda g:g[0])


def recognize_video(path,crop=None,cancel=lambda:False,progress=lambda value:None,strings=4,track_cursor=False):
    from rapidocr import RapidOCR
    engine=RapidOCR()
    if not crop:
        with open_video(path) as (cap,fps,count): crop=initial_score_crop(cap,fps,count)
    score=Score(title=Path(path).stem,source=str(Path(path).resolve()),crop=crop or [])
    last_ink=None
    last_positions=[]
    last_measures=[]
    opening=None
    with open_video(path) as (_,fps,count): tail=count-fps
    output=[]
    cache=PageCache(path,crop,strings)
    for index,frame in stable_pages(path,crop,cancel,lambda n:progress(round(n*.75)) if track_cursor else progress(n)):
        score.pages.append(index)
        try:
            page=cache.load(index)
            if page is None:
                page=recognize_frame(frame,path,crop,cancel,engine=engine,strings=strings,
                                     _groups=page_systems(region(frame,crop),strings))
                cache.save(index,page)
        except ValueError as error:
            last_ink=None
            score.issues.append(dict(message=f'第 {index+1} 帧：{error}',frame=index))
            continue
        # A jittered TAB line can bias the median spacing. Retry empty bars
        # with the outer lines, still requiring caps and high-confidence OCR.
        if any(not m.beats for m in page.measures):
            image=region(frame,crop)
            rows=systems(image,strings)[0]
            x,y=(crop or [0,0])[:2]
            if len(rows)==1:
                row=rows[0]
                lines=np.linspace(row[0],row[-1],strings)
                page.measures=expand_visible_multirests(image,lines,page.measures,engine,x,y,cancel)
            retry_whole_rests(image,rows,page.measures,x,y)
        score.tuning=page.tuning
        for measure in page.measures: measure.frame=index
        groups=printed_bars(page.measures)
        visible=[g[0] for g in groups]
        ink=page_ink(region(frame,crop))
        top=crop[1] if crop else 0
        if opening is None and len({m.source[1] for m in visible if m.source})>=3:
            opening=ink,visible
        elif opening and index>=tail and len(score.pages)>3 and len(output)>2*len(opening[1]):
            if len(row_overlap(opening[0],ink,opening[1],visible,top))==len(opening[1]):
                score.pages.pop()
                continue
        shift=vertical_shift(last_ink,ink) if last_ink is not None else None
        matches={} if shift is None else shared_measures(last_measures,visible,shift)
        if last_ink is not None:
            matches=row_overlap(last_ink,ink,last_measures,visible,top) or matches
        horizontal=horizontal_shift(last_ink,ink) if last_ink is not None and shift is None and not matches else None
        if horizontal is not None:
            left=crop[0] if crop else 0
            matches=shared_horizontal_measures(last_measures,visible,horizontal,left,left+ink.shape[1])
        # Only join a continuous suffix to a continuous prefix. Missing
        # measures in either OCR result make the reading order ambiguous.
        length=len(matches)
        if any(matches.get(i)!=len(last_measures)-length+i for i in range(length)):
            matches={}
        if (shift is not None or horizontal is not None) and not matches:
            score.issues.append(dict(message='相邻谱页有重叠，小节边界未完整对齐，请核对换页处',frame=index))
        positions=[]
        stationary=horizontal==0 and len(matches)==len(visible)
        for i,measure in enumerate(visible):
            if i in matches:
                pos=last_positions[matches[i]]
                old=output[pos][0]
                if len(groups[i])>len(output[pos]) or (len(groups[i])==len(output[pos]) and measure.beats and
                        (not old.beats or horizontal is not None and measure.source[2]>old.source[2]+8)):
                    output[pos]=groups[i]
            else:
                pos=len(output)
                output.append(groups[i])
            positions.append(pos)
        last_ink,last_positions,last_measures=ink,positions,visible
        if stationary and all(output[pos][0].frame!=index for pos in positions): score.pages.pop()
        for issue in page.issues:
            if isinstance(issue,dict): score.issues.append(dict(issue,frame=index))
            elif issue not in score.issues: score.issues.append(issue)
    score.measures=[m for group in output for m in group]
    connect_system_ties(score.measures)
    resolve_ending_passes(score.measures)
    # Discard review boxes from clipped copies that were superseded.
    def retained(issue):
        if not isinstance(issue,dict) or not issue.get('source'):return True
        x,y=issue['source'][:2]
        return any(m.frame==issue.get('frame') and abs(x-m.source[0])<=m.source[2]/2+2
                   and abs(y-m.source[1])<=m.source[3]*3 for m in score.measures if m.source)
    score.issues=[p for p in score.issues if retained(p)]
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
