"""Printed repeat dots and numbered volta brackets; never infer from a riff."""
import re
import cv2
import numpy as np
from .rests import staff_grid


def _ink(image):
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY) if image.ndim==3 else image
    return cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,8)


def repeat_barlines(ink,lines):
    """Require full-height double strokes and two detached, aligned dots."""
    gap=float(np.median(np.diff(lines)));top=max(0,round(lines[0]));bottom=min(ink.shape[0],round(lines[-1])+1)
    band=ink[top:bottom]
    if not band.size:return []
    vertical=cv2.morphologyEx(band,cv2.MORPH_OPEN,np.ones((max(3,round(bottom-top-2)),1),np.uint8))
    xs=np.flatnonzero((vertical>0).sum(axis=0)>band.shape[0]*.8)
    strokes=[]
    for x in xs:
        if not strokes or x-strokes[-1][-1]>1:strokes.append([])
        strokes[-1].append(int(x))
    dots=[];mid=(lines[0]+lines[-1])/2
    separation=gap*2 if len(lines)==4 else gap
    for x,y,w,h,area in cv2.connectedComponentsWithStats(band)[2][1:]:
        if not .15*gap<=w<=.7*gap or not .15*gap<=h<=.7*gap or area<w*h*.45:continue
        cy=top+y+h/2
        if min(abs(cy-(mid-separation/2)),abs(cy-(mid+separation/2)))>gap*.22:continue
        dots.append((x+w/2,cy,w,h))
    found=[]
    for a,b in zip(strokes,strokes[1:]):
        if not .2*gap<=b[0]-a[-1]<=gap:continue
        for side in (-1,1):
            edge=a[0] if side<0 else b[-1]
            near=[d for d in dots if .2*gap<side*(d[0]-edge)<gap*1.5]
            for u in near:
                v=next((d for d in near if abs(d[0]-u[0])<gap*.2 and abs(d[1]-u[1]-separation)<gap*.25),None)
                if v is None:continue
                left=min(u[0]-u[2]/2,a[0]);right=max(u[0]+u[2]/2,b[-1])
                item=dict(x=(a[0]+b[-1])/2,side=side,source=[(left+right)/2,(top+bottom)/2,right-left,bottom-top])
                if not any(f['side']==side and abs(f['x']-item['x'])<gap for f in found):found.append(item)
    return found


def ending_brackets(image,staff,engine,cancel=lambda:False):
    """Number + horizontal bracket + left downward hook are all mandatory."""
    gap=float(np.median(np.diff(staff)));ink=_ink(image)
    top=max(0,int(staff[0]-gap*5));bottom=max(0,int(staff[0]-gap*.5))
    strip=ink[top:bottom]
    if not strip.size:return []
    horizontal=cv2.morphologyEx(strip,cv2.MORPH_OPEN,np.ones((1,max(8,round(gap*3))),np.uint8))
    result=[]
    for x,y,w,h,_ in cv2.connectedComponentsWithStats(horizontal)[2][1:]:
        if h>gap*.3 or w<gap*3:continue
        yy=top+y
        hook=ink[yy: min(ink.shape[0],round(yy+gap*1.3)),max(0,x-1):x+3]
        if hook.shape[0]<gap*.6 or not np.any((hook>0).sum(axis=0)>=gap*.6):continue
        upper=yy+h;lower=min(ink.shape[0],round(yy+gap*1.9))
        patch=image[upper:lower,x+max(2,round(gap*.4)):min(x+w,round(x+gap*4.5))]
        if not patch.size:continue
        if cancel():raise InterruptedError('已取消')
        padded=cv2.copyMakeBorder(patch,8,8,8,8,cv2.BORDER_CONSTANT,value=(255,255,255))
        read=engine(cv2.resize(padded,None,fx=4,fy=4),use_det=False,use_cls=False,use_rec=True)
        text=read.txts[0].strip() if read.txts else ''
        if not read.txts or read.scores[0]<.85 or not re.fullmatch(r'[1-8](?:[.,，、]\s*[1-8])*[.]?',text):continue
        numbers=[int(n) for n in re.findall('[1-8]',text)];mask=sum(1<<(n-1) for n in set(numbers))
        result.append(dict(mask=mask,label=text,confidence=float(read.scores[0]),source=list(map(float,[x+w/2,yy+gap*.8,w,gap*1.6]))))
    return result


def recognize_repeats(image,lines,measures,engine,ox=0,oy=0,previous_bottom=0,cancel=lambda:False):
    if not measures:return
    gap=float(np.median(np.diff(lines)));top=max(previous_bottom,0,int(lines[0]-12*gap));bottom=int(lines[0]-gap)
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    grid=staff_grid(gray[top:bottom],gap) if bottom>top else None
    staff=grid[0]+top if grid is not None else None
    apply_printed_structure(image,staff,lines,measures,engine,ox,oy,cancel)


def read_repeat_count(image,staff,x,engine,cancel):
    gap=float(np.median(np.diff(staff)))
    left=max(0,round(x-gap*2));right=min(image.shape[1],round(x+gap*3))
    top=max(0,round(staff[0]-gap*5));bottom=max(0,round(staff[0]-gap*1.3))
    patch=image[top:bottom,left:right]
    if not patch.size:return None
    ys,xs=np.nonzero(_ink(patch))
    if len(xs)<gap:return None
    # Recognition confidence depends strongly on surrounding white space.
    # Crop the actual label ink rather than lowering the acceptance threshold.
    x0,x1=int(xs.min()),int(xs.max()+1);y0,y1=int(ys.min()),int(ys.max()+1)
    patch=patch[y0:y1,x0:x1]
    left+=x0;right=left+x1-x0;top+=y0;bottom=top+y1-y0
    if cancel():raise InterruptedError('已取消')
    padded=cv2.copyMakeBorder(patch,6,6,6,6,cv2.BORDER_CONSTANT,value=(255,255,255))
    read=engine(cv2.resize(padded,None,fx=3,fy=3),use_det=False,use_cls=False,use_rec=True)
    text=read.txts[0].strip().lower().replace('×','x').replace(' ','') if read.txts else ''
    match=re.fullmatch(r'(?:repeat)?(\d{1,2})x',text)
    if match is None or read.scores[0]<.95 or not 2<=int(match[1])<=32:return None
    return dict(count=int(match[1]),confidence=float(read.scores[0]),source=[(left+right)/2,(top+bottom)/2,right-left,bottom-top])


def apply_printed_structure(image,staff,tab_lines,measures,engine,ox=0,oy=0,cancel=lambda:False):
    """Associate independently detected printed signs with known measure boxes."""
    if not measures:return
    gap=float(np.median(np.diff(tab_lines if tab_lines is not None else staff)))
    ink=_ink(image);markers=[]
    if tab_lines is not None:markers+=repeat_barlines(ink,tab_lines)
    if staff is not None:markers+=repeat_barlines(ink,staff)
    bounds=[m.source[0]-m.source[2]/2-ox for m in measures]+[measures[-1].source[0]+measures[-1].source[2]/2-ox]
    for marker in markers:
        x=marker['x'];index=min(range(len(bounds)),key=lambda i:abs(bounds[i]-x))
        # A repeat open after clef/key/time signature still belongs to bar 1.
        first_x=min((n.source[0]-ox for b in measures[0].beats for n in b.notes),default=bounds[1])
        if marker['side']>0 and bounds[0]<=x<first_x:index=0
        elif abs(bounds[index]-x)>gap*1.5:continue
        mi=index if marker['side']>0 else index-1
        if not 0<=mi<len(measures):continue
        measure=measures[mi]
        if marker['side']>0:measure.repeat_start=True
        elif not measure.repeat_end:measure.repeat_end=2
        if marker['side']<0 and staff is not None:
            count=read_repeat_count(image,staff,x,engine,cancel)
            if count is not None:
                # Only this new OCR result is being built here; project edits
                # never re-enter the image recognition path.
                measure.repeat_end=count['count'];box=count['source'];box[0]+=ox;box[1]+=oy
                if not any(e['kind']=='repeat_count' for e in measure.structure_evidence):
                    measure.structure_evidence.append(dict(kind='repeat_count',**count))
        source=marker['source'].copy();source[0]+=ox;source[1]+=oy
        evidence=dict(kind='repeat_open' if marker['side']>0 else 'repeat_close',source=source)
        if evidence not in measure.structure_evidence:measure.structure_evidence.append(evidence)
    if staff is None:return
    for bracket in ending_brackets(image,staff,engine,cancel):
        cx,cy,w,h=bracket['source'];left=cx-w/2;right=cx+w/2
        if min(abs(b-left) for b in bounds)>gap*2:continue
        for i,m in enumerate(measures):
            overlap=max(0,min(bounds[i+1],right)-max(bounds[i],left))
            if overlap<(bounds[i+1]-bounds[i])*.5:continue
            if m.alternate_ending and m.alternate_ending!=bracket['mask']:continue
            m.alternate_ending=bracket['mask']
            box=[cx+ox,cy+oy,w,h]
            m.structure_evidence.append(dict(kind='alternate_ending',source=box,label=bracket['label'],confidence=bracket['confidence']))


def resolve_ending_passes(measures):
    """Explicit ending numbers define passes when no printed Nx overrides them."""
    for i,m in enumerate(measures):
        if not m.repeat_end or not m.alternate_ending:continue
        if not any(e['kind']=='repeat_close' for e in m.structure_evidence):continue
        if any(e['kind']=='repeat_count' for e in m.structure_evidence):continue
        mask=m.alternate_ending
        for following in measures[i+1:]:
            if following.repeat_start or not following.alternate_ending:break
            mask|=following.alternate_ending
        m.repeat_end=max(m.repeat_end,mask.bit_length())
