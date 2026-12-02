"""Recognize a left-moving, manually selected TAB strip in bounded windows."""
from pathlib import Path
import cv2
import numpy as np
from .model import Score
from .overlap import page_ink
from .recognition import recognize_frame
from .video import open_video,frame_at,region


def displacement(a,b):
    # Verify correlation against actual overlapping ink; reject aliasing in
    # periodic staves using independent horizontal windows.
    h,w=a.shape
    if w<100 or h<12: return None
    votes=[]
    for fraction in (.04,.22,.40):
        x=int(w*fraction)
        patch=b[:,x:x+w//5]
        if np.std(patch)<12: continue
        values=cv2.matchTemplate(a,patch,cv2.TM_CCOEFF_NORMED).ravel()
        peak=int(values.argmax()); best=values[peak]
        values[max(0,peak-3):peak+4]=-1
        if best>.72 and best-values.max()>.05: votes.append(peak-x)
    if len(votes)<2 or max(votes)-min(votes)>2: return None
    dx=int(round(float(np.median(votes))))
    return dx if -1<=dx<=w*.44 else None


def recognize_scroll(path,crop=None,cancel=lambda:False,progress=lambda n:None,strings=4):
    from rapidocr import RapidOCR
    if not crop: raise ValueError('请先拖框选中一行横向滚动的 TAB，包含上下留白。')
    engine=RapidOCR()
    score=Score(title=Path(path).stem,source=str(Path(path).resolve()),crop=crop)
    x,y,width,height=crop
    with open_video(path) as (cap,fps,count):
        previous=None; offset=0; accepted_right=None; last_scan=None
        for index in sorted(set(range(0,count,max(1,round(fps/4))))|{count-1}):
            if cancel(): raise InterruptedError('已取消')
            frame=frame_at(cap,index)
            ink=page_ink(region(frame,crop))
            dx=0 if previous is None else displacement(previous,ink)
            previous=ink
            if dx is None:
                if last_scan is not None:
                    score.issues.append(dict(message='滚动对齐中断，请核对前后小节',frame=index))
                accepted_right=last_scan=None; offset=0
            else: offset+=max(0,dx)
            progress(int(100*(index+1)/count))
            if last_scan is not None and offset-last_scan<width*.28 and index<count-1: continue
            first=last_scan is None
            last_scan=offset
            try: page=recognize_frame(frame,path,crop,cancel,engine=engine,strings=strings)
            except ValueError as error:
                score.issues.append(dict(message=str(error),frame=index)); continue
            score.tuning=page.tuning
            for measure in page.measures:
                cx,_,mw,_=measure.source
                left=cx-mw/2-x; right=cx+mw/2-x
                if right>=width-3 and index<count-1: continue
                if left<=2 and not first: continue
                if accepted_right is not None and offset+left<accepted_right-5: continue
                measure.frame=index
                score.measures.append(measure)
                accepted_right=offset+right
                if not score.pages or score.pages[-1]!=index: score.pages.append(index)
            for issue in page.issues:
                if isinstance(issue,dict): score.issues.append(dict(issue,frame=index))
    if not score.measures: raise ValueError('未识别到可对齐的滚动小节，请检查框选区域')
    return score
