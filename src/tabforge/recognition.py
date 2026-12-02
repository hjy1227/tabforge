"""Geometry first recognition. No reference score is used by this module."""
from pathlib import Path
import re
import cv2
import numpy as np
from .model import Score, Measure, Beat, Note
from .rhythm import suggest_eighths

def read_image(path):
    image = cv2.imdecode(np.fromfile(path,dtype=np.uint8),cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError('无法读取图片，请检查文件格式或损坏情况')
    return image

def systems(image,strings=4,line_length=None):
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    binary=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,3)
    contrast=cv2.morphologyEx(gray,cv2.MORPH_BLACKHAT,np.ones((9,1),np.uint8))
    thin=cv2.threshold(contrast,1,255,cv2.THRESH_BINARY)[1]
    length=line_length or max(30,image.shape[1]//8)
    horizontal=cv2.morphologyEx(thin,cv2.MORPH_OPEN,np.ones((1,length),np.uint8))
    rows=np.flatnonzero((horizontal>0).sum(axis=1)>image.shape[1]*.2)
    clusters=[]
    for row in rows:
        if not clusters or row-clusters[-1][-1]>2: clusters.append([])
        clusters[-1].append(int(row))
    ys=[int(np.mean(c)) for c in clusters if len(c)<=4]
    groups=[]; i=0
    while i<=len(ys)-strings:
        candidate=ys[i:i+strings]; gaps=np.diff(candidate)
        # Reject five-line staves instead of taking four out of five.
        if min(gaps)>5 and max(gaps)/min(gaps)<1.25:
            step=float(np.mean(gaps))
            # A faint fifth line may not pass the main coverage threshold.
            # Check the expected continuation on both sides before calling this TAB.
            extra=False
            for expected in (candidate[0]-step,candidate[-1]+step):
                if expected<step*.3 or expected>image.shape[0]-step*.3: continue
                a=max(0,int(expected-2)); b=min(image.shape[0],int(expected+3))
                if a<b and np.max((horizontal[a:b]>0).sum(axis=1))>image.shape[1]*.08:
                    extra=True
            if extra:
                i+=1; continue
            groups.append(candidate); i+=strings
        else: i+=1
    if not groups and line_length is None and length>60:
        return systems(image,strings,line_length=60)
    return groups,binary

def measure_boundaries(binary, lines, gray=None):
    """Only strokes crossing all strings are barlines; collapse double end bars."""
    gap=float(np.median(np.diff(lines)))
    band=binary[lines[0]:lines[-1]+1]
    vertical=cv2.morphologyEx(band,cv2.MORPH_OPEN,np.ones((max(3,int(gap*2.7)),1),np.uint8))
    xs=np.flatnonzero((vertical>0).sum(axis=0)>=band.shape[0]*.88)
    clusters=[]
    for x in xs:
        if not clusters or x-clusters[-1][-1]>gap*.45: clusters.append([])
        clusters[-1].append(int(x))
    bars=[int(np.mean(c)) for c in clusters]
    if gray is not None and len(bars)>=2:
        # A translucent cursor continues through the blank space above TAB.
        margin=max(3,int(gap*.35))
        def contrast(x, start, stop):
            region=gray[start:stop,max(0,x-margin):min(gray.shape[1],x+margin+1)]
            if not region.size: return 0
            return float(np.median(np.median(region,axis=1)-region.min(axis=1)))
        strength=[contrast(x,lines[0],lines[-1]) for x in bars]
        typical=np.median(strength)
        bars=[x for x,s in zip(bars,strength) if not (
            lines[0]>2*gap and s<typical*.5 and
            contrast(x,int(lines[0]-2*gap),int(lines[0]-.4*gap))>max(8,s*.65))]
    # Infer image edges only when the first/last real bar is not close to them.
    width=binary.shape[1]
    left=bars[0] if bars and bars[0]<gap*2 else 0
    right=bars[-1] if bars and width-bars[-1]<gap*2 else width-1
    if gray is not None and bars:
        # Measure the ink on the strings beyond the outer bars. Page margins
        # have no string lines, while cropped partial measures still have them.
        ink=cv2.morphologyEx(gray,cv2.MORPH_BLACKHAT,np.ones((7,1),np.uint8))
        def has_strings(start, stop):
            if stop<=start: return False
            return sum(np.mean(ink[y-1:y+2,start:stop].max(axis=0)>2)>.5 for y in lines)>=3
        if not has_strings(0,bars[0]-2): left=bars[0]
        if not has_strings(bars[-1]+3,width): right=bars[-1]
    return [left]+[b for b in bars if left<b<right]+[right]

def header_end(boxes, texts, top, lines, gap):
    """Detect a vertically stacked TAB label at the left of a system.

    Require letters on three strings, so a real opening chord stays intact.
    Other ambiguous symbols remain issues rather than being guessed as notes.
    """
    candidates=[]
    for box,text in zip(boxes,texts):
        box=np.asarray(box)/2; x=float(box[:,0].mean()); y=float(box[:,1].mean()+top)
        if x>gap*8 or not re.fullmatch('[TABtabI|]+',text.strip()): continue
        string=int(np.argmin(np.abs(np.array(lines)-y)))
        candidates.append((x,string,float(box[:,0].max())))
    for x,_,_ in candidates:
        aligned=[c for c in candidates if abs(c[0]-x)<gap*.6]
        if len({c[1] for c in aligned})>=3:
            return max(c[2] for c in aligned)+gap*.3
    return 0


def tab_label_end(binary,lines):
    """Find three stacked glyphs between strings, independently of OCR text."""
    gap=float(np.median(np.diff(lines)))
    vertical=cv2.morphologyEx(binary[lines[0]:lines[-1]+1],cv2.MORPH_OPEN,
                              np.ones((max(3,int(gap*2.5)),1),np.uint8))
    bars=np.flatnonzero((vertical>0).sum(axis=0)>gap*2.4)
    if not len(bars): return 0
    start=int(bars[0])
    stop=min(binary.shape[1],int(start+gap*4))
    cells=[]
    for upper,lower in zip(lines,lines[1:]):
        band=binary[upper+1:lower,start:stop]
        if not band.size: return 0
        stats=cv2.connectedComponentsWithStats(band)[2][1:]
        cells.append([(start+x,y,w,h) for x,y,w,h,area in stats
                      if gap*.3<=w<=gap*1.15 and h>=gap*.55 and area>=gap*.6])
    for i in range(len(cells)-2):
        for a in cells[i]:
            aligned=[b for b in cells[i+1] if abs(b[0]+b[2]/2-a[0]-a[2]/2)<gap*.3]
            aligned2=[b for b in cells[i+2] if abs(b[0]+b[2]/2-a[0]-a[2]/2)<gap*.3]
            if aligned and aligned2:
                return max(r[0]+r[2] for r in [a,aligned[0],aligned2[0]])+gap*.15
    return 0

def recognize(path,crop=None,cancel=lambda:False,progress=lambda x:None,strings=4):
    return recognize_frame(read_image(path), path, crop, cancel, progress,strings=strings)

def recognize_frame(image,path,crop=None,cancel=lambda:False,progress=lambda x:None,engine=None,strings=4):
    ox=oy=0
    if crop:
        ox,oy,w,h=crop; image=image[oy:oy+h,ox:ox+w]
    if image.size==0: raise ValueError('框选区域超出页面边界')
    groups,binary=systems(image,strings)
    if not groups:
        raise ValueError('未检测到清晰的四弦 TAB。请框选四条弦线所在区域后重试。')
    from rapidocr import RapidOCR
    if engine is None: engine=RapidOCR()
    score=Score(title=Path(path).stem,source=str(Path(path).resolve()),crop=crop or [])
    score.tuning={4:[43,38,33,28],5:[43,38,33,28,23],6:[48,43,38,33,28,23]}[strings]
    score.issues=['清晰单连梁及裸符干音符按形状填写时值，请重点核对附点、延音及连音组。其余未知时值留空，特殊技巧与休止仍需检查。']
    for gi,lines in enumerate(groups):
        if cancel(): raise InterruptedError('已取消')
        gap=float(np.median(np.diff(lines)))
        top=max(0,int(lines[0]-gap*.65)); bottom=min(image.shape[0],int(lines[-1]+gap*.7))
        strip=image[top:bottom].copy()
        # Remove only very long lines. Keep original image for source inspection.
        mask=cv2.morphologyEx(binary[top:bottom],cv2.MORPH_OPEN,np.ones((1,max(35,image.shape[1]//6)),np.uint8))
        strip[mask>0]=255
        bar_mask=cv2.morphologyEx(binary[top:bottom],cv2.MORPH_OPEN,np.ones((max(10,int(gap*2.6)),1),np.uint8))
        strip[cv2.dilate(bar_mask,np.ones((1,3),np.uint8))>0]=255
        # Segment each string before OCR so separated 3 3 cannot become fret 33.
        boxes=[]; texts=[]; scores=[]
        for line in lines:
            lo=max(0,int(line-top-gap*.44)); hi=min(strip.shape[0],int(line-top+gap*.44))
            band=strip[lo:hi]
            bw=cv2.adaptiveThreshold(cv2.cvtColor(band,cv2.COLOR_BGR2GRAY),255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,12)
            count,labels,stats,centroids=cv2.connectedComponentsWithStats(bw)
            rects=sorted([tuple(map(int,r[:4])) for r in stats[1:] if r[3]>gap*.35 and r[3]<gap*1.2 and r[2]<gap*1.4 and r[2]>1],key=lambda r:r[0])
            merged=[]
            for x,y,w,h in rects:
                if merged and x-(merged[-1][0]+merged[-1][2])<gap*.4:
                    a,b,c,d=merged.pop(); right=max(a+c,x+w); lower=max(b+d,y+h); merged.append((a,min(b,y),right-a,lower-min(b,y)))
                else: merged.append((x,y,w,h))
            for x,y,w,h in merged:
                if cancel(): raise InterruptedError('已取消')
                patch=band[max(0,y-2):min(band.shape[0],y+h+2),max(0,x-2):min(band.shape[1],x+w+2)]
                patch=cv2.copyMakeBorder(patch,6,6,6,6,cv2.BORDER_CONSTANT,value=(255,255,255))
                result=engine(cv2.resize(patch,None,fx=3,fy=3),use_det=False,use_cls=False,use_rec=True)
                if result.txts:
                    texts.append(result.txts[0]); scores.append(result.scores[0]); boxes.append(np.array([[x,lo+y],[x+w,lo+y],[x+w,lo+y+h],[x,lo+y+h]])*2)
        boundaries=measure_boundaries(binary,lines,cv2.cvtColor(image,cv2.COLOR_BGR2GRAY))
        prefix=max(header_end(boxes,texts,top,lines,gap),tab_label_end(binary,lines))
        measures=[Measure(source=[(a+b)/2+ox,(lines[0]+lines[-1])/2+oy,b-a,lines[-1]-lines[0]+gap]) for a,b in zip(boundaries,boundaries[1:])]
        found=[]
        if texts:
            for box,text,conf in zip(boxes,texts,scores):
                box=np.asarray(box)/2
                x=float(box[:,0].mean()); y=float(box[:,1].mean()+top)
                if x<prefix or not boundaries[0]<x<boundaries[-1]: continue
                text=text.strip().replace('（','(').replace('）',')')
                if not re.fullmatch(r'\(?\d{1,2}\)?|[xX]',text):
                    score.issues.append(dict(message=f'谱行 {gi+1}：未采用 OCR 文本 {text!r}，需核对原图',source=[x+ox,y+oy,float(np.ptp(box[:,0])),float(np.ptp(box[:,1]))]))
                    continue
                string=int(np.argmin(np.abs(np.array(lines)-y)))+1
                distance=abs(lines[string-1]-y)
                if distance>gap*.55: continue
                muted=text.lower()=='x'
                fret=0 if muted else int(text.strip('()'))
                if fret>36: continue
                if (conf<.7 and np.ptp(box[:,0])<gap*.25
                        and min(abs(x-boundary) for boundary in boundaries)<gap*.35):
                    score.issues.append(dict(message='小节线附近的低置信窄笔画，请核对是否漏音；未计入音符',
                                             source=[x+ox,y+oy,float(np.ptp(box[:,0])),float(np.ptp(box[:,1]))]))
                    continue
                mi=min(len(measures)-1,max(0,int(np.searchsorted(boundaries,x)-1)))
                n=Note(string,fret if conf>=.7 else None,[x+ox,y+oy,float(np.ptp(box[:,0])),float(np.ptp(box[:,1]))],{'fret':float(conf),'string':max(0,1-distance/(gap*.55)),'duration':0})
                found.append((mi,x,n))
                if muted: n.effects.append('闷音')
                if text.startswith('(') and text.endswith(')'):
                    score.issues.append(dict(message='括号音：请核对延音或幽灵音',source=n.source))
        for mi,x,n in sorted(found,key=lambda t:t[1]):
            beats=measures[mi].beats
            if beats and abs(beats[-1].notes[0].source[0]-n.source[0])<gap*.4 and all(p.string!=n.string for p in beats[-1].notes):
                beats[-1].notes.append(n)
            else: beats.append(Beat([n]))
        # Empty bounded measures are real positions and must not renumber later music.
        suggest_eighths(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),lines,
                        groups[gi-1][-1]+int(gap) if gi else 0,measures,ox)
        score.measures.extend(measures)
        progress(int((gi+1)*100/len(groups)))
    if not any(m.beats for m in score.measures): raise ValueError('检测到弦线，但没有可靠数字；请缩小框选区域或手动录入。')
    return score
