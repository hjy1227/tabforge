from pathlib import Path
import numpy as np
import cv2
from .model import Score
from .recognition import recognize_frame
from .cache import PageCache
from .structure import connect_system_ties
from .repeats import resolve_ending_passes


def page_scale(page):
    return min(2.5,2400/max(page.rect.width,page.rect.height))


def render_page(doc,index):
    import pymupdf
    page=doc[index]
    scale=page_scale(page)
    pix=page.get_pixmap(matrix=pymupdf.Matrix(scale,scale),colorspace=pymupdf.csRGB,alpha=False)
    return cv2.cvtColor(np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width,3),cv2.COLOR_RGB2BGR)


def score_rows(doc,index):
    """Render image-layout rows at source resolution, preserving page coordinates."""
    import pymupdf
    page=doc[index]
    rectangles=[]
    sources=[]
    for image in page.get_images():
        for rect in page.get_image_rects(image[0]):
            if rect.width>page.rect.width*.12 and rect.width>rect.height*1.5:
                rectangles.append(rect)
                sources.append((image[0],rect,image[2]/rect.width))
    if not rectangles:
        yield render_page(doc,index),1,0,0
        return
    full_scale=page_scale(page)
    for xref,placement,scale in sorted(sources,key=lambda item:((item[1].y0+item[1].y1)/2,item[1].x0)):
        pix=pymupdf.Pixmap(doc,xref)
        if pix.colorspace is None or pix.colorspace.n!=3:
            pix=pymupdf.Pixmap(pymupdf.csRGB,pix)
        if pix.alpha: pix=pymupdf.Pixmap(pix,0)
        image=cv2.cvtColor(np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width,3),cv2.COLOR_RGB2BGR)
        ratio=full_scale/scale
        yield image,ratio,placement.x0*full_scale,placement.y0*full_scale


def recognize_pdf_page(doc,index,path,crop,cancel,engine,strings):
    if crop:
        return recognize_frame(render_page(doc,index),path,crop,cancel,engine=engine,strings=strings)
    result=Score(source=str(Path(path).resolve()))
    for image,ratio,ox,oy in score_rows(doc,index):
        if cancel(): raise InterruptedError('已取消')
        try: row=recognize_frame(image,path,None,cancel,engine=engine,strings=strings)
        except ValueError as error:
            result.issues.append(dict(message=str(error),source=[ox+image.shape[1]*ratio/2,oy+image.shape[0]*ratio/2,image.shape[1]*ratio,image.shape[0]*ratio]))
            continue
        def mapped(box):
            if not box: return box
            x,y,w,h=box
            return [x*ratio+ox,y*ratio+oy,w*ratio,h*ratio]
        result.tuning=row.tuning
        for measure in row.measures:
            measure.source=mapped(measure.source)
            for evidence in measure.structure_evidence:
                if evidence.get('source'):evidence['source']=mapped(evidence['source'])
            for beat in measure.beats:
                beat.source=mapped(beat.source)
                for evidence in beat.rhythm_evidence:
                    if evidence.get('source'): evidence['source']=mapped(evidence['source'])
                    if evidence.get('target'): evidence['target']=mapped(evidence['target'])
                for note in beat.notes: note.source=mapped(note.source)
        result.measures.extend(row.measures)
        for issue in row.issues:
            if isinstance(issue,dict): issue=dict(issue,source=mapped(issue.get('source',[])))
            if issue not in result.issues: result.issues.append(issue)
    # Some PDF layouts contain fragmented systems; keep the full-page path
    # when it recovers more valid note candidates than isolated images.
    try:
        whole=recognize_frame(render_page(doc,index),path,None,cancel,engine=engine,strings=strings)
    except ValueError:
        whole=None
    def valid_notes(score):
        return sum(n.fret is not None for m in score.measures for b in m.beats for n in b.notes)
    if whole is not None and valid_notes(whole)>valid_notes(result):
        result=whole
    connect_system_ties(result.measures)
    resolve_ending_passes(result.measures)
    return result


def recognize_pdf(path,crop=None,cancel=lambda:False,progress=lambda n:None,strings=4):
    import pymupdf
    from rapidocr import RapidOCR
    engine=RapidOCR()
    cache=PageCache(path,crop,strings)
    score=Score(title=Path(path).stem,source=str(Path(path).resolve()),crop=crop or [])
    with pymupdf.open(path) as doc:
        if doc.needs_pass: raise ValueError('请先使用已获授权的未加密 PDF')
        for index in range(len(doc)):
            if cancel(): raise InterruptedError('已取消')
            try:
                page=cache.load(index)
                if page is None:
                    page=recognize_pdf_page(doc,index,path,crop,cancel,engine,strings)
                    cache.save(index,page)
            except ValueError as error: score.issues.append(dict(message=f'第 {index+1} 页：{error}',frame=index))
            else:
                score.tuning=page.tuning
                for m in page.measures: m.frame=index
                score.measures.extend(page.measures)
                for issue in page.issues:
                    if isinstance(issue,dict): score.issues.append(dict(issue,frame=index))
                    elif issue not in score.issues: score.issues.append(issue)
            progress(round(100*(index+1)/len(doc)))
    connect_system_ties(score.measures)
    resolve_ending_passes(score.measures)
    return score
