"""Geometry first recognition. No reference score is used by this module."""
from pathlib import Path
import re
import cv2
import numpy as np
from .model import Score, Measure, Beat, Note
from .rhythm import suggest_eighths,head_kind,filled_head_center,hollow_head
from .structure import recognize_curves,recognize_hammer_labels,expand_visible_multirests,recognize_percussive_labels,connect_system_ties
from .rests import recognize_rectangular_rests
from .techniques import recognize_tab_crosses,recognize_harmonic_ranges,recognize_staff_crosses
from .repeats import recognize_repeats,resolve_ending_passes

def read_image(path):
    image = cv2.imdecode(np.fromfile(path,dtype=np.uint8),cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError('无法读取图片，请检查文件格式或损坏情况')
    return image

def systems(image,strings=4,line_length=None,contrast_threshold=1):
    if line_length is None:
        candidates=[systems(image,strings,length,threshold) for length,threshold in
                    ((max(30,image.shape[1]//8),1),(60,1),(30,1),(30,3),(60,10),(20,10))]
        def rank(result):
            groups,_=result
            gaps=[float(np.mean(np.diff(group))) for group in groups]
            return (len(groups),-float(np.std(gaps)) if gaps else 0)
        return max(candidates,key=rank)
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    binary=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,3)
    contrast=cv2.morphologyEx(gray,cv2.MORPH_BLACKHAT,np.ones((9,1),np.uint8))
    thin=cv2.threshold(contrast,contrast_threshold,255,cv2.THRESH_BINARY)[1]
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
                # Dense notes interrupt a fifth staff line into short pieces.
                # Its original local contrast still spans most columns, even
                # when the long horizontal opening has removed every piece.
                if a<b and np.max((contrast[a:b]>max(10,contrast_threshold)).sum(axis=1))>image.shape[1]*.55:
                    extra=True
            if extra:
                i+=1; continue
            groups.append(candidate); i+=strings
        else: i+=1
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


def tab_text_prefix(image,binary,lines,boundaries,engine):
    """Confirm the A/B of a stacked TAB header when T shares a string line."""
    if len(lines)!=4 or not boundaries:return 0
    gap=float(np.median(np.diff(lines)));bar=boundaries[0]
    left=max(0,round(bar+gap*.5));right=min(image.shape[1],round(bar+gap*2.1))
    if right<=left:return 0
    for upper,lower in zip(lines,lines[1:]):
        if cv2.countNonZero(binary[upper+2:lower-1,left:right])<gap*.8:return 0
    for upper,lower,letter in ((lines[1],lines[2],'A'),(lines[2],lines[3],'B')):
        matched=False
        # Some engravers place B across the bottom string, rather than wholly
        # between strings. Still require an independently read A and B.
        for end in ([lower+1,min(image.shape[0],round(lower+gap*.7))] if letter=='B' else [lower+1]):
            patch=image[upper:end,left:right].copy();patch[0]=255;patch[-1]=255
            patch=cv2.copyMakeBorder(patch,4,4,4,4,cv2.BORDER_CONSTANT,value=(255,255,255))
            result=engine(cv2.resize(patch,None,fx=4,fy=4),use_det=False,use_cls=False,use_rec=True)
            if result.txts and result.txts[0].strip()==letter and result.scores[0]>=.97:
                matched=True;break
        if not matched:return 0
    return right

def recognize(path,crop=None,cancel=lambda:False,progress=lambda x:None,strings=4):
    return recognize_frame(read_image(path), path, crop, cancel, progress,strings=strings)


def separate_slide(text,box,image,top,gap,small=False):
    prefix=re.fullmatch(r'(\d{1,2})([^\d]+)',text)
    if not prefix: return text,box
    x0=int(box[:,0].min()); y0=int(box[:,1].min()+top)
    x1=int(box[:,0].max()); y1=int(box[:,1].max()+top)
    digit_width=int(gap*.6*len(prefix.group(1)))
    start=x0+digit_width
    if start>=x1: return text,box
    patch=cv2.cvtColor(image[max(0,y0):y1,max(0,start):x1],cv2.COLOR_BGR2GRAY)
    if not patch.size: return text,box
    ink=cv2.adaptiveThreshold(patch,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,21,8)
    lines=cv2.HoughLinesP(ink,1,np.pi/180,max(2 if small else 3,int(gap*.3)),minLineLength=max(2 if small else 4,int(gap*.4 if small else gap*.5)),maxLineGap=1)
    if lines is None: return text,box
    slopes=[]
    for a,b,c,d in lines.reshape(-1,4):
        if c<a: a,c,b,d=c,a,d,b
        if c-a>gap*.35 and .4<abs(d-b)/max(1,c-a)<1.8: slopes.append(1 if d>b else -1)
    if not slopes or len(set(slopes))!=1: return text,box
    adjusted=box.copy(); adjusted[:,0]=np.minimum(adjusted[:,0],start)
    return prefix.group(1)+('\\' if slopes[0]>0 else '/'),adjusted

def split_connected_slide(text,box,strip,gap,engine):
    """Split an OCR digit/slash/digit group only after rereading both digits."""
    match=re.fullmatch(r'(\d{1,2})([/\\])(\d{1,2})',text.strip())
    if not match: return None
    first,last=int(match[1]),int(match[3])
    if not 0<=first<=36 or not 0<=last<=36 or first==last: return None
    if (last>first)!=(match[2]=='/'): return None
    x0=max(0,int(box[:,0].min())); x1=min(strip.shape[1],int(box[:,0].max())+1)
    y0=max(0,int(box[:,1].min())); y1=min(strip.shape[0],int(box[:,1].max())+1)
    patch=strip[y0:y1,x0:x1]
    if not patch.size: return None
    ink=cv2.adaptiveThreshold(cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY),255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,12)
    stats=cv2.connectedComponentsWithStats(ink)[2][1:]
    for sx,sy,sw,sh,area in stats:
        if not gap*.25<sw<gap or not gap*.4<sh<gap*1.1 or area/(sw*sh)>.5: continue
        segment=ink[sy:sy+sh,sx:sx+sw]
        strokes=cv2.HoughLinesP(segment,1,np.pi/180,max(3,int(gap*.18)),
            minLineLength=max(4,int(gap*.3)),maxLineGap=max(2,round(gap*.15)))
        if strokes is None: continue
        direction=-1 if match[2]=='/' else 1
        valid=False
        for ax,ay,bx,by in strokes.reshape(-1,4):
            if bx<ax: ax,bx,ay,by=bx,ax,by,ay
            if bx-ax>gap*.3 and .65<direction*(by-ay)/(bx-ax)<1.4: valid=True
        if not valid: continue
        parts=[]
        for before,wanted in ((True,match[1]),(False,match[3])):
            digits=[r for r in stats if gap*.45<r[3]<gap*1.2 and 1<r[2]<gap*1.4
                    and (r[0]+r[2]<=sx if before else r[0]>=sx+sw)]
            if not digits: break
            left=min(r[0] for r in digits); right=max(r[0]+r[2] for r in digits)
            upper=min(r[1] for r in digits); lower=max(r[1]+r[3] for r in digits)
            crop=patch[max(0,upper-2):lower+2,max(0,left-2):right+2]
            crop=cv2.copyMakeBorder(crop,6,6,6,6,cv2.BORDER_CONSTANT,value=(255,255,255))
            result=engine(cv2.resize(crop,None,fx=3,fy=3),use_det=False,use_cls=False,use_rec=True)
            if not result.txts or result.txts[0].strip()!=wanted or result.scores[0]<.9: break
            parts.append((int(wanted),[float(x0+(left+right)/2),float(y0+(upper+lower)/2),
                                       float(right-left),float(lower-upper)],float(result.scores[0])))
        if len(parts)==2:
            return parts,[float(x0+sx+sw/2),float(y0+sy+sh/2),float(sw),float(sh)]
    return None


def recover_stem_digits(image,lines,measures,engine,ox,oy,previous_bottom,cancel):
    """Reread missing TAB digits at independently visible filled heads.

    Every fret still comes from OCR on its own string, never from staff pitch
    or the previous note. Empty tied positions therefore remain empty.
    """
    gap=float(np.median(np.diff(lines)))
    top=max(0,previous_bottom,int(lines[0]-12*gap)); bottom=int(lines[0]-gap)
    if bottom-top<gap*3: return
    gray=cv2.cvtColor(image[top:bottom],cv2.COLOR_BGR2GRAY)
    if np.median(gray)>=245: return
    ink=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,8)
    strokes=cv2.connectedComponentsWithStats(cv2.morphologyEx(ink,cv2.MORPH_OPEN,
        np.ones((max(8,int(gap*1.35)),1),np.uint8)))[2][1:,:4]
    for stem in strokes:
        if stem[2]>=gap*.3: continue
        head=filled_head_center(ink,stem,gap)
        if head is None:
            hollow=[hollow_head(ink,float(stem[0])+side*gap*.28,gap,('half_head',)) for side in (-1,1)]
            hollow=[h for h in hollow if h and min(abs(h[3]-stem[1]),abs(h[3]-stem[1]-stem[3]))<gap*.4]
            if hollow:
                h=max(hollow);head=(h[0],h[2],h[3],True)
        if head is None: continue
        cx=float(head[1]); center=cx+ox
        measure=next((m for m in measures if m.source[0]-m.source[2]/2+gap*.8<center<m.source[0]+m.source[2]/2-gap*.8),None)
        if measure is None or any(abs(n.source[0]-center)<max(gap*.8,n.source[2]/2+gap*.3) for b in measure.beats for n in b.notes): continue
        for string,line in enumerate(lines,1):
            if cancel(): raise InterruptedError('已取消')
            left=max(0,round(cx-gap*.55)); right=min(image.shape[1],round(cx+gap*.55))
            upper=max(0,round(line-gap*.55)); lower=min(image.shape[0],round(line+gap*.55))
            patch=image[upper:lower,left:right]
            if not patch.size: continue
            g=cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY)
            vertical=cv2.morphologyEx(g,cv2.MORPH_BLACKHAT,np.ones((1,5),np.uint8))
            if np.count_nonzero(vertical>25)<gap*.5: continue
            padded=cv2.copyMakeBorder(patch,6,6,6,6,cv2.BORDER_CONSTANT,value=(255,255,255))
            result=engine(cv2.resize(padded,None,fx=4,fy=4),use_det=False,use_cls=False,use_rec=True)
            value=result.txts[0].strip() if result.txts else ''
            if not value.isdigit() or len(value)>2 or int(value)>36 or result.scores[0]<.98: continue
            note=Note(string,int(value),source=[center,float(line+oy),float(right-left),float(lower-upper)],
                      confidence={'fret':float(result.scores[0]),'string':1.,'duration':0},structure_origin='auto_stem_digit')
            beat=Beat([note],rhythm_evidence=[dict(kind='independent_digit_reread',source=note.source.copy())])
            measure.beats.append(beat)
        measure.beats.sort(key=lambda b:b.notes[0].source[0] if b.notes else b.source[0])


def recognize_frame(image,path,crop=None,cancel=lambda:False,progress=lambda x:None,engine=None,strings=4,_groups=None):
    ox=oy=0
    if crop:
        ox,oy,w,h=crop; image=image[oy:oy+h,ox:ox+w]
    if image.size==0: raise ValueError('框选区域超出页面边界')
    if _groups is None: groups,binary=systems(image,strings)
    else:
        groups=_groups
        binary=cv2.adaptiveThreshold(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,3)
    if not groups:
        raise ValueError('未检测到清晰的四弦 TAB。请框选四条弦线所在区域后重试。')
    if _groups is None and image.shape[1]<600 and np.median([np.median(np.diff(g)) for g in groups])<10:
        # Normalize compact screenshots while keeping independently detected
        # line geometry. Redetecting thick upscaled lines can lose the staff.
        scaled=cv2.resize(image,None,fx=3,fy=3,interpolation=cv2.INTER_CUBIC)
        from rapidocr import RapidOCR
        reader=engine or RapidOCR()
        score=recognize_frame(scaled,path,None,cancel,lambda value:progress(round(value*.8)),reader,strings,_groups=[[v*3 for v in g] for g in groups])
        restored=set()
        def restore(value):
            if not isinstance(value,(dict,list)) and not hasattr(value,'__dataclass_fields__'):return
            if id(value) in restored:return
            restored.add(id(value))
            values=vars(value) if hasattr(value,'__dataclass_fields__') else value if isinstance(value,dict) else None
            if values is not None:
                for key,item in values.items():
                    if key in ('source','target') and isinstance(item,list) and len(item)==4:
                        if id(item) not in restored:
                            restored.add(id(item));item[:]=[item[0]/3+ox,item[1]/3+oy,item[2]/3,item[3]/3]
                    elif key=='range' and isinstance(item,list) and len(item)==2:
                        if id(item) not in restored:
                            restored.add(id(item));item[:]=[v/3+ox for v in item]
                    else:restore(item)
            elif isinstance(value,list):
                for item in value:restore(item)
        restore(score);score.crop=crop or []
        gap=float(np.median([np.median(np.diff(g)) for g in groups]))
        for measure in score.measures:
            for beat in measure.beats:
                for note in beat.notes:
                    if cancel():raise InterruptedError('已取消')
                    if note.manual or note.confidence.get('fret',0)>=.95:continue
                    if '闷音' in note.effects:continue
                    x=int(note.source[0]-ox+.5)
                    y=min((line for g in groups for line in g),key=lambda line:abs(line-(note.source[1]-oy)))
                    for rx in (round(gap*.8),round(gap*1.15)):
                        ry=round(gap*.9)
                        patch=image[max(0,y-ry):min(image.shape[0],y+ry+1),max(0,x-rx):min(image.shape[1],x+rx+1)]
                        readings=[]
                        for padding in (2,6):
                            padded=cv2.copyMakeBorder(patch,padding,padding,padding,padding,cv2.BORDER_CONSTANT,value=(255,255,255))
                            result=reader(cv2.resize(padded,None,fx=6,fy=6),use_det=False,use_cls=False,use_rec=True)
                            value=result.txts[0].strip() if result.txts else ''
                            if value.isdigit() and len(value)<=2 and int(value)<=36 and result.scores[0]>=.93:
                                readings.append((int(value),float(result.scores[0])))
                        if len(readings)==2 and readings[0][0]==readings[1][0] and sum(r[1] for r in readings)/2>=.96:
                            note.fret=readings[0][0];note.confidence['fret']=min(r[1] for r in readings)
                            beat.rhythm_evidence.append(dict(kind='compact_digit_consensus',source=note.source.copy()));break
        for group in groups:
            row=[m for m in score.measures if abs(m.source[1]-oy-(group[0]+group[-1])/2)<gap]
            recognize_hammer_labels(image,group,row,reader,ox,oy,cancel)
        progress(100)
        return score
    from rapidocr import RapidOCR
    if engine is None: engine=RapidOCR()
    score=Score(title=Path(path).stem,source=str(Path(path).resolve()),crop=crop or [])
    score.tuning={4:[43,38,33,28],5:[43,38,33,28,23],6:[48,43,38,33,28,23]}[strings]
    score.issues=['按谱形填写时值和清晰附点、休止，请重点核对模糊符号、延音及连音组。未知时值保留空值。']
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
        staff_top=max(0,int(lines[0]-12*gap),groups[gi-1][-1]+int(gap) if gi else 0)
        staff_bottom=int(lines[0]-gap)
        staff_ink=None
        if gap<10 and staff_bottom-staff_top>=gap*3:
            staff=cv2.cvtColor(image[staff_top:staff_bottom],cv2.COLOR_BGR2GRAY)
            staff_ink=cv2.threshold(staff,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)[1]
        stems=[]
        boundaries=measure_boundaries(binary,lines,cv2.cvtColor(image,cv2.COLOR_BGR2GRAY))
        if staff_ink is not None:
            stems=[s[:4] for s in cv2.connectedComponentsWithStats(cv2.morphologyEx(staff_ink,cv2.MORPH_OPEN,
                    np.ones((max(8,int(gap*1.35)),1),np.uint8)))[2][1:]
                   if s[2]<gap*.3 and min(abs(s[0]-b) for b in boundaries)>gap*.6]
        # Segment each string before OCR so separated 3 3 cannot become fret 33.
        boxes=[]; texts=[]; scores=[]; split_groups=[]
        for line in lines:
            lo=max(0,int(line-top-gap*.44)); hi=min(strip.shape[0],int(line-top+gap*.44))
            band=strip[lo:hi]
            bw=cv2.adaptiveThreshold(cv2.cvtColor(band,cv2.COLOR_BGR2GRAY),255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,12)
            count,labels,stats,centroids=cv2.connectedComponentsWithStats(bw)
            rects=sorted([tuple(map(int,r[:4])) for r in stats[1:] if r[3]>gap*.35 and r[3]<gap*1.2 and r[2]<gap*(8 if gap<10 else 1.4) and r[2]>1],key=lambda r:r[0])
            merged=[]
            for x,y,w,h in rects:
                if merged and x-(merged[-1][0]+merged[-1][2])<gap*.4:
                    a,b,c,d=merged.pop(); right=max(a+c,x+w); lower=max(b+d,y+h); merged.append((a,min(b,y),right-a,lower-min(b,y)))
                else: merged.append((x,y,w,h))
            for x,y,w,h in merged:
                if cancel(): raise InterruptedError('已取消')
                # Curves can glue two frets into one component. Use independent
                # companion-staff stems to reread each digit, never its pitch.
                relevant=[s for s in stems if x-gap*.4<s[0]<x+w+gap*.5]
                parts=[]
                if gap<10 and gap*2.1<w<gap*8 and 2<=len(relevant)<=3:
                    for stem in sorted(relevant,key=lambda s:s[0]):
                        kind=head_kind(staff_ink,stem,gap)
                        if kind is None: break
                        cx=float(stem[0]+(-.28 if kind[1] else .28)*gap)
                        radius=max(3,round(gap*.55)); a=max(0,round(cx)-radius); b=min(image.shape[1],round(cx)+radius)
                        sy=max(0,top+lo+y-2); ey=min(image.shape[0],top+lo+y+h+2)
                        piece=image[sy:ey,a:b]
                        piece=cv2.copyMakeBorder(piece,6,6,6,6,cv2.BORDER_CONSTANT,value=(255,255,255))
                        read=engine(cv2.resize(piece,None,fx=4,fy=4),use_det=False,use_cls=False,use_rec=True)
                        value=read.txts[0].strip() if read.txts else ''
                        if not value.isdigit() or len(value)>2 or int(value)>36 or read.scores[0]<.95: break
                        parts.append((value,float(read.scores[0]),np.array([[a,lo+y],[b,lo+y],[b,lo+y+h],[a,lo+y+h]])*2))
                    if len(parts)==len(relevant):
                        for value,confidence,part_box in parts:
                            texts.append(value); scores.append(confidence); boxes.append(part_box)
                        split_groups.append(parts)
                        continue
                patch=band[max(0,y-2):min(band.shape[0],y+h+2),max(0,x-2):min(band.shape[1],x+w+2)]
                patch=cv2.copyMakeBorder(patch,6,6,6,6,cv2.BORDER_CONSTANT,value=(255,255,255))
                result=engine(cv2.resize(patch,None,fx=3,fy=3),use_det=False,use_cls=False,use_rec=True)
                if result.txts:
                    texts.append(result.txts[0]); scores.append(result.scores[0]); boxes.append(np.array([[x,lo+y],[x+w,lo+y],[x+w,lo+y+h],[x,lo+y+h]])*2)
        boundaries=measure_boundaries(binary,lines,cv2.cvtColor(image,cv2.COLOR_BGR2GRAY))
        prefix=max(header_end(boxes,texts,top,lines,gap),tab_label_end(binary,lines))
        if not prefix:prefix=tab_text_prefix(image,binary,lines,boundaries,engine)
        measures=[Measure(source=[(a+b)/2+ox,(lines[0]+lines[-1])/2+oy,b-a,lines[-1]-lines[0]+gap]) for a,b in zip(boundaries,boundaries[1:])]
        found=[]; connected_slides=[]
        if texts:
            for box,text,conf in zip(boxes,texts,scores):
                box=np.asarray(box)/2
                x=float(box[:,0].mean()); y=float(box[:,1].mean()+top)
                if x<prefix or not boundaries[0]<x<boundaries[-1]: continue
                text=text.strip().replace('（','(').replace('）',')')
                pair=split_connected_slide(text,box,strip,gap,engine)
                if pair:
                    parts,slash=pair
                    indices=[int(np.searchsorted(boundaries,p[1][0])-1) for p in parts]
                    if indices[0]==indices[1] and 0<=indices[0]<len(measures):
                        created=[]
                        for fret,source,confidence in parts:
                            source[0]+=ox; source[1]+=top+oy
                            string=int(np.argmin(np.abs(np.array(lines)-(source[1]-oy))))+1
                            distance=abs(lines[string-1]-(source[1]-oy))
                            created.append(Note(string,fret,source,{'fret':confidence,'string':max(0,1-distance/(gap*.55)),'duration':0}))
                        if created[0].string==created[1].string and all(n.confidence['string']>0 for n in created):
                            created[0].effects.append('滑音'); created[0].structure_origin='auto_tab_slide'
                            for n in created: found.append((indices[0],n.source[0]-ox,n))
                            slash[0]+=ox; slash[1]+=top+oy
                            connected_slides.append((created[0],dict(kind='connected_slide',source=slash,target=created[1].source.copy())))
                            continue
                before=text
                incoming=None
                leading=re.fullmatch(r'([/\\])(\d{1,2})',text)
                if leading:
                    mirrored=box.copy(); mirrored[:,0]=image.shape[1]-1-mirrored[:,0]
                    _,trimmed=separate_slide(leading[2]+'/',mirrored,cv2.flip(image,1),top,gap,small=True)
                    if not np.array_equal(trimmed,mirrored):
                        adjusted=trimmed.copy(); adjusted[:,0]=image.shape[1]-1-adjusted[:,0]
                        ax,bx=int(adjusted[:,0].min()),int(adjusted[:,0].max())
                        ay,by=int(adjusted[:,1].min()+top),int(adjusted[:,1].max()+top)
                        digit=image[max(0,ay-2):by+2,max(0,ax-2):bx+2]
                        digit=cv2.copyMakeBorder(digit,6,6,6,6,cv2.BORDER_CONSTANT,value=(255,255,255))
                        reread=engine(cv2.resize(digit,None,fx=3,fy=3),use_det=False,use_cls=False,use_rec=True)
                        if reread.txts and reread.txts[0].strip()==leading[2] and reread.scores[0]>.8:
                            text=leading[2]; box=adjusted; conf=float(reread.scores[0]); incoming='滑入上' if leading[1]=='/' else '滑入下'
                            before=text
                text,box=separate_slide(text,box,image,top,gap)
                if text!=before:
                    x0=int(box[:,0].min()); x1=int(box[:,0].max())
                    y0=int(box[:,1].min()+top); y1=int(box[:,1].max()+top)
                    digit=image[max(0,y0-2):y1+2,max(0,x0-2):x1+2]
                    digit=cv2.copyMakeBorder(digit,6,6,6,6,cv2.BORDER_CONSTANT,value=(255,255,255))
                    reread=engine(cv2.resize(digit,None,fx=3,fy=3),use_det=False,use_cls=False,use_rec=True)
                    if reread.txts and reread.txts[0].strip()==text[:-1]:
                        conf=float(reread.scores[0])
                x=float(box[:,0].mean()); y=float(box[:,1].mean()+top)
                if not text or (min(abs(x-boundary) for boundary in boundaries)<gap*.4 and
                                (np.ptp(box[:,0])<gap*.35 or conf<.85 and np.ptp(box[:,0])<gap*1.4)):
                    continue
                token=re.fullmatch(r'\(?(\d{1,2})\)?([/\\])?|([xX])',text)
                if token is None:
                    if text in ('-','_','|',',','.'): continue
                    issue=dict(message=f'谱行 {gi+1}：未采用 OCR 文本 {text!r}，需核对原图',source=[x+ox,y+oy,float(np.ptp(box[:,0])),float(np.ptp(box[:,1]))])
                    # Thick/erased bar intersections can OCR as a block or =.
                    # Only classify these as harmless at a detected boundary.
                    if (text in ('■','■I','=') and np.ptp(box[:,0])<gap*1.1
                            and min(abs(x-boundary) for boundary in boundaries)<gap*.6):
                        issue['severity']='info'
                    score.issues.append(issue)
                    continue
                string=int(np.argmin(np.abs(np.array(lines)-y)))+1
                distance=abs(lines[string-1]-y)
                if distance>gap*.55: continue
                muted=bool(token.group(3))
                fret=0 if muted else int(token.group(1))
                if fret>36: continue
                if (conf<.7 and np.ptp(box[:,0])<gap*.9
                        and min(abs(x-boundary) for boundary in boundaries)<gap*.35):
                    score.issues.append(dict(message='小节线附近的低置信窄笔画，请核对是否漏音；未计入音符',
                                             source=[x+ox,y+oy,float(np.ptp(box[:,0])),float(np.ptp(box[:,1]))]))
                    continue
                mi=min(len(measures)-1,max(0,int(np.searchsorted(boundaries,x)-1)))
                n=Note(string,fret if conf>=.7 else None,[x+ox,y+oy,float(np.ptp(box[:,0])),float(np.ptp(box[:,1]))],{'fret':float(conf),'string':max(0,1-distance/(gap*.55)),'duration':0})
                found.append((mi,x,n))
                if muted: n.effects.append('闷音')
                if incoming: n.effects.append(incoming); n.structure_origin='auto_slide_in'
                if token.group(2): n.effects.append('滑出上' if token.group(2)=='/' else '滑出下')
                if text.startswith('(') and text.endswith(')'):
                    score.issues.append(dict(message='括号音：请核对延音或幽灵音',source=n.source))
        for mi,x,n in sorted(found,key=lambda t:t[1]):
            beats=measures[mi].beats
            if beats and abs(beats[-1].notes[0].source[0]-n.source[0])<gap*.4 and all(p.string!=n.string for p in beats[-1].notes):
                beats[-1].notes.append(n)
            else: beats.append(Beat([n]))
        for origin,evidence in connected_slides:
            for m in measures:
                for beat in m.beats:
                    if any(n is origin for n in beat.notes): beat.rhythm_evidence.append(evidence)
        for parts in split_groups:
            first_box=np.asarray(parts[0][2])/2
            cx=float(first_box[:,0].mean()+ox); cy=float(first_box[:,1].mean()+top+oy)
            for _,_,note in found:
                if abs(note.source[0]-cx)<1 and abs(note.source[1]-cy)<1:
                    note.structure_origin='auto_staff_split'
                    score.issues.append(dict(message='连接笔画粘连的相邻品位已拆开：请核对 sl. 滑音或击勾弦',
                                             source=note.source.copy(),field='effects'))
        # Empty bounded measures are real positions and must not renumber later music.
        gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
        previous_bottom=groups[gi-1][-1]+int(gap) if gi else 0
        recover_stem_digits(image,lines,measures,engine,ox,oy,previous_bottom,cancel)
        suggest_eighths(gray,lines,previous_bottom,measures,ox,oy)
        event_count=sum(len(m.beats) for m in measures)
        recognize_tab_crosses(image,lines,measures,ox,oy)
        recognize_staff_crosses(image,lines,measures,ox,oy,previous_bottom)
        edge_context={}
        recognize_curves(image,lines,measures,ox,oy,engine=engine,edge_context=edge_context)
        if sum(len(m.beats) for m in measures)>event_count:
            # Inserted tie continuations change visual stem adjacency. Recheck
            # beams without duplicating rest/dot detection or overwriting values.
            suggest_eighths(gray,lines,previous_bottom,measures,ox,oy,detect_symbols=False)
        recognize_hammer_labels(image,lines,measures,engine,ox,oy,cancel)
        recognize_percussive_labels(image,lines,measures,engine,ox,oy,cancel,previous_bottom)
        recognize_harmonic_ranges(image,lines,measures,engine,ox,oy,previous_bottom,cancel)
        measures=expand_visible_multirests(image,lines,measures,engine,ox,oy,cancel)
        recognize_rectangular_rests(image,lines,measures,previous_bottom,ox,oy)
        recognize_repeats(image,lines,measures,engine,ox,oy,previous_bottom,cancel)
        if (len(measures)>1 and measures[1].repeat_start and prefix>boundaries[0]
                and boundaries[1]-boundaries[0]<gap*8 and measures[0].beats
                and all(b.rest and len(b.source)==4 and b.source[0]-ox<prefix for b in measures[0].beats)):
            # A confirmed TAB header before a repeat open is not a silent bar.
            # Keep any real rest lying beyond that header region.
            measures.pop(0)
        score.measures.extend(measures)
        progress(int((gi+1)*100/len(groups)))
    connect_system_ties(score.measures)
    resolve_ending_passes(score.measures)
    if not any(m.beats for m in score.measures): raise ValueError('检测到弦线，但没有可靠数字；请缩小框选区域或手动录入。')
    return score
