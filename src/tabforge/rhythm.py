"""Candidates from a single beam joining aligned stems in the companion staff."""
import cv2
import numpy as np
from .rhythm_extended import beam_count,augmentation_dot
from .symbols import match_glyph,glyphs
from .model import Beat
from .rests import staff_grid


def filled_head_center(ink,stem,gap):
    """Require a thick, bounded head interior on the proper side of a stem."""
    sx,sy,sw,sh=map(int,stem); found=[]
    for up in (True,False):
        cy=sy+sh if up else sy
        left=max(0,int(sx-gap)); right=min(ink.shape[1],int(sx+gap))
        top=max(0,int(cy-gap*.5)); bottom=min(ink.shape[0],int(cy+gap*.5))
        local=ink[top:bottom,left:right].copy()
        if not local.size: continue
        local[:,max(0,sx-left):sx+sw-left]=0
        distance=cv2.distanceTransform(local,cv2.DIST_L2,5)
        _,radius,_,point=cv2.minMaxLoc(distance)
        hx,hy=left+point[0],top+point[1]
        if radius<gap*.24 or point[0]<=1 or point[0]>=local.shape[1]-2: continue
        if up and hx>=sx or not up and hx<=sx+sw: continue
        found.append((radius,hx,hy,up))
    return max(found) if len(found)==1 else None


def aligned_stems(stems,x,gap,staff=None,width=0,ink=None):
    """Resolve competing vertical strokes using the actual companion staff."""
    matches=[s for s in stems if abs(s[0]-x)<gap*.9]
    if len(matches)>1 and staff is not None:
        matches=[s for s in matches if s[1]<=staff[-1] and s[1]+s[3]>=staff[0]]
    if len(matches)>1 and ink is not None:
        heads=[s for s in matches if filled_head_center(ink,s,gap) is not None]
        if len(heads)==1: matches=heads
    if ink is not None and gap*1.5<width<gap*3.5:
        wide=[s for s in stems if abs(s[0]-x)<width/2+gap*.25 and s[3]<gap*2.7
              and (staff is None or s[1]<=staff[-1] and s[1]+s[3]>=staff[0])]
        heads=[s for s in wide if filled_head_center(ink,s,gap) is not None]
        if len(heads)==1: return heads
    return matches


def single_slanted_beam(ink, a, b, gap):
    """Require a thick uninterrupted stroke joining both stem endpoints."""
    left, right = int(a[0]+a[2]), int(b[0])
    if right-left < gap*.7:
        return False
    for bottom in (False, True):
        start = float(a[1]+a[3]-1 if bottom else a[1])
        end = float(b[1]+b[3]-1 if bottom else b[1])
        if abs(end-start) > (right-left)*.6:
            continue
        supported = 0
        samples = np.linspace(left+2, right-2, 13).astype(int)
        for x in samples:
            y = start+(end-start)*(x-left)/(right-left)
            lo = max(0, int(y-gap*.65))
            hi = min(ink.shape[0], int(y+gap*.65)+1)
            column = ink[lo:hi,x] > 0
            edges = np.flatnonzero(np.diff(np.r_[False,column,False]))
            runs = [(lo+s,lo+t) for s,t in zip(edges[::2],edges[1::2])
                    if .13*gap <= t-s <= .5*gap]
            # Another thick band suggests a second beam or a collision.
            if len(runs)==1 and runs[0][0]-2 <= y <= runs[0][1]+2:
                supported += 1
        if supported >= 12:
            return True
    return False


def apply_beam_rhythm(measures):
    """Apply image-derived values while preserving edits made by the user."""
    for measure in measures:
        for beat in measure.beats:
            if beat.denominator is None and beat.suggested_denominator == 8:
                beat.denominator = 8
                beat.rhythm_origin = 'auto_beam'


def head_kind(ink, stem, gap):
    """Match filled or hollow tilted heads at the two stem endpoints."""
    x,y,w,h=map(int,stem)
    candidates=[]
    for upwards in (True,False):
        cx=x-.28*gap if upwards else x+.28*gap
        cy=y+h-.12*gap if upwards else y+.12*gap
        radius=max(6,round(gap*.65))
        left=max(0,round(cx)-radius); top=max(0,round(cy)-radius)
        patch=ink[top:min(ink.shape[0],round(cy)+radius+1),left:min(ink.shape[1],round(cx)+radius+1)]
        for hollow in (False,True):
            size=max(9,round(gap*.8))|1
            template=np.zeros((size,size),np.uint8)
            axes=(max(3,round(gap*.35)),max(2,round(gap*.21)))
            center=(size//2,size//2)
            cv2.ellipse(template,center,axes,-25,0,360,255,-1)
            if hollow:
                cv2.ellipse(template,center,(max(1,axes[0]-2),max(1,axes[1]-2)),-25,0,360,0,-1)
            if min(patch.shape)<size: continue
            scores=cv2.matchTemplate(patch,template,cv2.TM_CCOEFF_NORMED)
            _,quality,_,pos=cv2.minMaxLoc(scores)
            if quality>.60:
                candidates.append((quality,2 if hollow else 4,upwards))
    candidates.sort(reverse=True)
    if not candidates or (len(candidates)>1 and candidates[0][1]!=candidates[1][1] and candidates[0][0]-candidates[1][0]<.08):
        return None
    return candidates[0][1:]


def hollow_head(ink,x,gap,names=('whole','half_head'),counter_ink=None):
    """Locate an enclosed hollow head, independently of its attached stem.

    TAB spacing differs from staff spacing; search integer pixel sizes rather
    than assuming one fixed ratio. A closed white counter is required as well
    as the glyph match, so filled heads and curves cannot supply durations.
    """
    left=max(0,int(x-gap)); right=min(ink.shape[1],int(x+gap+1))
    patch=ink[:,left:right]; candidates=[]
    for name in names:
        template=glyphs()[name]
        for height in range(max(5,round(gap*.4)),max(6,round(gap*.95))+1):
            width=round(height*template.shape[1]/template.shape[0])
            if width>=patch.shape[1] or height>=patch.shape[0]: continue
            rendered=cv2.resize(template,(width,height),interpolation=cv2.INTER_AREA)
            _,quality,_,pos=cv2.minMaxLoc(cv2.matchTemplate(patch,rendered,cv2.TM_CCOEFF_NORMED))
            cx=left+pos[0]+width/2; cy=pos[1]+height/2
            if quality<(.77 if name=='whole' else .70) or abs(cx-x)>gap*.45: continue
            counter=counter_ink if counter_ink is not None else ink
            part=counter[max(0,pos[1]-1):pos[1]+height+1,max(0,left+pos[0]-1):left+pos[0]+width+1]
            contours,hierarchy=cv2.findContours(part,cv2.RETR_TREE,cv2.CHAIN_APPROX_SIMPLE)
            if hierarchy is None or not any(hierarchy[0][i][3]>=0 and cv2.contourArea(c)>=2 for i,c in enumerate(contours)): continue
            candidates.append((quality,1 if name=='whole' else 2,cx,cy))
    return max(candidates) if candidates else None


def recognize_bare_stems(ink,stems,measures,gap,offset_x,staff=None,allow_filled=False):
    horizontal=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((1,max(40,ink.shape[1]//8)),np.uint8))
    clean=ink.copy()
    rows=np.flatnonzero((horizontal>0).sum(axis=1)>ink.shape[1]*.15)
    groups=[]
    for row in rows:
        if not groups or row-groups[-1][-1]>1: groups.append([])
        groups[-1].append(row)
    for group in groups:
        if len(group)<=max(2,int(gap*.12)): clean[group,:]=0
    for measure in measures:
        for beat in measure.beats:
            if beat.denominator is not None or len(beat.notes)!=1: continue
            x=beat.notes[0].source[0]-offset_x
            matches=aligned_stems(stems,x,gap,staff,beat.notes[0].source[2],ink)
            if len(matches)!=1: continue
            stem=matches[0]
            kind=head_kind(ink,stem,gap)
            if kind is None and allow_filled:
                filled=filled_head_center(ink,stem,gap)
                if filled: kind=(4,filled[3])
            if kind is None: continue
            denominator,upwards=kind
            sx,sy,sw,sh=map(int,stem)
            tip=sy if upwards else sy+sh-1
            # A bare stem has no flag/beam near its free end on either side.
            lo=max(0,int(tip-gap*.35)); hi=min(ink.shape[0],int(tip+gap*1.8)) if upwards else min(ink.shape[0],int(tip+gap*.35))
            if not upwards: lo=max(0,int(tip-gap*1.8))
            extra=0
            for start,stop in ((int(sx-gap*.65),sx-2),(sx+sw+2,int(sx+gap*.65))):
                area=clean[lo:hi,max(0,start):min(ink.shape[1],stop)]
                if area.size:
                    stats=cv2.connectedComponentsWithStats(area)[2][1:]
                    extra+=sum(r[4] for r in stats if r[3]>=3)
            if extra>gap*.4:
                if denominator==4 and single_flag(clean,stem,gap,upwards,extended=allow_filled):
                    beat.denominator=8
                    beat.rhythm_origin='auto_flag'
                continue
            beat.denominator=denominator
            beat.rhythm_origin='auto_head_stem'


def single_flag(ink,stem,gap,upwards,extended=False):
    sx,sy,sw,sh=map(int,stem)
    tip=sy if upwards else sy+sh-1
    extent=1.9 if extended else 1.6
    top=max(0,int(tip-gap*.2 if upwards else tip-gap*extent))
    bottom=min(ink.shape[0],int(tip+gap*extent if upwards else tip+gap*.2))
    left=sx+sw
    right=min(ink.shape[1],int(sx+gap*1.25))
    if bottom<=top or right<=left: return False
    patch=ink[top:bottom,left:right].copy()
    if extended:
        lines=cv2.morphologyEx(patch,cv2.MORPH_OPEN,np.ones((1,max(7,round(gap*.55))),np.uint8))
        patch[lines>0]=0
    patch=cv2.morphologyEx(patch,cv2.MORPH_CLOSE,np.ones((3,1),np.uint8))
    components=cv2.connectedComponentsWithStats(patch)[2][1:]
    parts=[r for r in components if r[4]>gap*.2 and r[3]>=3]
    if len(parts)!=1: return False
    x,y,w,h,area=map(int,parts[0])
    reaches_tip=abs((y if upwards else y+h)+top-tip)<gap*.3
    return (reaches_tip and x<gap*.18 and gap*.3<=w<=gap*.95
            and gap*.75<=h<=gap*(1.9 if extended else 1.65) and area>gap*1.2)


def suggest_eighths(gray, lines, previous_bottom, measures, offset_x,offset_y=0,detect_symbols=True,adaptive=False):
    gap = float(np.median(np.diff(lines)))
    top = max(previous_bottom, int(lines[0] - 12 * gap), 0)
    bottom = int(lines[0] - gap)
    if bottom - top < 3 * gap:
        return
    strip = gray[top:bottom]
    grid=staff_grid(strip,gap)
    staff=grid[0] if grid is not None else None
    _, ink=cv2.threshold(strip,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    counter_ink=cv2.adaptiveThreshold(strip,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,8)
    if adaptive: ink=counter_ink
    def strokes(height, width):
        source=cv2.morphologyEx(ink,cv2.MORPH_CLOSE,np.ones((3,1),np.uint8)) if width==1 else ink
        opened = cv2.morphologyEx(source, cv2.MORPH_OPEN, np.ones((height, width), np.uint8))
        return cv2.connectedComponentsWithStats(opened)[2][1:, :4]
    stems = [s for s in strokes(max(8, int(1.35 * gap)), 1) if s[2] < .3 * gap]
    beams = strokes(max(3, round(.17 * gap)), max(8, round(.85 * gap)))
    for measure in measures:
        for first, second in zip(measure.beats, measure.beats[1:]):
            if first.rest or second.rest or not first.notes or not second.notes: continue
            centers = [b.notes[0].source[0] - offset_x for b in (first, second)]
            matches = [aligned_stems(stems,x,gap,staff,beat.notes[0].source[2],counter_ink) for x,beat in zip(centers,(first,second))]
            if any(len(group) != 1 for group in matches):
                continue
            a, b = (group[0] for group in matches)
            if b[0] - a[0] < gap:
                continue
            count=beam_count(ink,a,b,gap)
            if count is not None:
                for beat in (first,second):
                    if beat.denominator is None:
                        beat.denominator=2**(count+2)
                        beat.rhythm_origin='auto_beams'
                        beat.rhythm_evidence.append(dict(kind='parallel_beams',count=count,
                            source=[float((a[0]+b[0])/2+offset_x),float((a[1]+b[1])/2+top+offset_y),float(b[0]-a[0]),float(gap*2)]))
                continue
            bands = [r for r in beams if r[0] <= a[0]+3 and r[0]+r[2] >= b[0]-2
                     and max(a[1], b[1])-3 <= r[1] <= min(a[1]+a[3], b[1]+b[3])+2]
            flat=False
            if len(bands)==1:
                _,y,_,h=bands[0]
                flat=.14*gap<=h<=.48*gap and (
                    all(abs(y-s[1])<=.25*gap for s in (a,b)) or
                    all(abs(y+h-s[1]-s[3])<=.25*gap for s in (a,b)))
            # Sloped beams have a tall bounding box even when there is only
            # one component; they still require the same sampled stroke test.
            if flat or single_slanted_beam(ink,a,b,gap):
                first.suggested_denominator = second.suggested_denominator = 8
    apply_beam_rhythm(measures)
    if adaptive:
        recognize_bare_stems(ink,stems,measures,gap,offset_x,staff,allow_filled=True)
    if detect_symbols:
        recognize_bare_stems(ink,stems,measures,gap,offset_x,staff)
        counter_ink=cv2.adaptiveThreshold(strip,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,8)
        recognize_extra_symbols(ink,stems,measures,gap,offset_x,top+offset_y,counter_ink,staff)
        if np.median(strip)<245:
            suggest_eighths(gray,lines,previous_bottom,measures,offset_x,offset_y,detect_symbols=False,adaptive=True)


def recognize_extra_symbols(ink,stems,measures,gap,offset_x,offset_y,counter_ink=None,staff=None):
    horizontal=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((1,max(40,ink.shape[1]//8)),np.uint8))
    clean=ink.copy(); clean[horizontal>0]=0
    components=cv2.connectedComponentsWithStats(clean)[2][1:]
    for measure in measures:
        for beat in measure.beats:
            if not beat.notes: continue
            x=beat.notes[0].source[0]-offset_x
            matches=aligned_stems(stems,x,gap,staff)
            if len(matches)==1:
                stem=matches[0]; kind=head_kind(ink,stem,gap)
                hollow=hollow_head(ink,x,gap,('half_head',),counter_ink) if beat.denominator is None else None
                if hollow:
                    _,_,hx,hy=hollow
                    if min(abs(hy-stem[1]),abs(hy-stem[1]-stem[3]))<gap*.4:
                        kind=(2,abs(hy-stem[1]-stem[3])<abs(hy-stem[1]))
                        beat.denominator=2; beat.rhythm_origin='auto_head_stem'
                        beat.rhythm_evidence.append(dict(kind='hollow_head',similarity=hollow[0],source=[hx+offset_x,hy+offset_y,gap,gap]))
                if kind is None: continue
                _,upwards=kind
                if beat.denominator is None:
                    sx,sy,sw,sh=map(int,stem)
                    tip=sy if upwards else sy+sh
                    lo=max(0,int(tip-gap*.2 if upwards else tip-gap*2.5))
                    hi=min(ink.shape[0],int(tip+gap*2.5 if upwards else tip+gap*.2))
                    patch=clean[lo:hi,sx:sx+int(gap*1.5)]
                    found=match_glyph(patch,['flag16up','flag32up'] if upwards else ['flag16down','flag32down'])
                    if found:
                        beat.denominator=16 if '16' in found[0] else 32
                        beat.rhythm_origin='auto_multiflag'
                        beat.rhythm_evidence.append(dict(kind=found[0],similarity=found[1]))
                if beat.denominator is not None and beat.rhythm_origin.startswith('auto_'):
                    dot=augmentation_dot(clean,stem,gap,upwards)
                    if dot:
                        beat.dotted=True
                        dot[0]+=offset_x; dot[1]+=offset_y
                        beat.rhythm_evidence.append(dict(kind='augmentation_dot',source=dot))
            elif not matches and beat.denominator is None:
                hollow=hollow_head(ink,x,gap,('whole',),counter_ink)
                if hollow:
                    beat.denominator=1; beat.rhythm_origin='auto_whole'
                    beat.rhythm_evidence.append(dict(kind='whole_head',similarity=hollow[0]))
    for x,y,w,h,_ in components:
        if not gap*.65<h<gap*3 or w>gap*1.5: continue
        if any(abs(x+w/2-s[0])<gap*.8 for s in stems): continue
        found=match_glyph(clean[y:y+h,x:x+w],['rest4','rest8','rest16','rest32'])
        if not found: continue
        center=x+w/2+offset_x
        for measure in measures:
            mx,_,mw,_=measure.source
            if not mx-mw/2<center<mx+mw/2: continue
            if any(b.notes and abs(b.notes[0].source[0]-center)<gap for b in measure.beats): continue
            beat=Beat(denominator=int(found[0][4:]),rest=True,rhythm_origin='auto_rest',
                      source=[center,y+h/2+offset_y,int(w),int(h)],
                      rhythm_evidence=[dict(kind=found[0],similarity=found[1])])
            measure.beats.append(beat)
            measure.beats.sort(key=lambda b:b.notes[0].source[0] if b.notes else b.source[0])
            break
