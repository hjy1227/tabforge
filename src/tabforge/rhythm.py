"""Candidates from a single beam joining aligned stems in the companion staff."""
import cv2
import numpy as np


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


def recognize_bare_stems(ink,stems,measures,gap,offset_x):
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
            matches=[s for s in stems if abs(s[0]-x)<gap*.9]
            if len(matches)!=1: continue
            stem=matches[0]
            kind=head_kind(ink,stem,gap)
            if kind is None: continue
            denominator,upwards=kind
            sx,sy,sw,sh=map(int,stem)
            tip=sy if upwards else sy+sh-1
            # A bare stem has no flag/beam near its free end on either side.
            lo=max(0,int(tip-gap*.35)); hi=min(ink.shape[0],int(tip+gap*1.15)) if upwards else min(ink.shape[0],int(tip+gap*.35))
            if not upwards: lo=max(0,int(tip-gap*1.15))
            extra=0
            for start,stop in ((int(sx-gap*.65),sx-2),(sx+sw+2,int(sx+gap*.65))):
                area=clean[lo:hi,max(0,start):min(ink.shape[1],stop)]
                if area.size:
                    stats=cv2.connectedComponentsWithStats(area)[2][1:]
                    extra+=sum(r[4] for r in stats if r[3]>=3)
            if extra>gap*.4:
                if denominator==4 and single_flag(clean,stem,gap,upwards):
                    beat.denominator=8
                    beat.rhythm_origin='auto_flag'
                continue
            beat.denominator=denominator
            beat.rhythm_origin='auto_head_stem'


def single_flag(ink,stem,gap,upwards):
    sx,sy,sw,sh=map(int,stem)
    tip=sy if upwards else sy+sh-1
    top=max(0,int(tip-gap*.2 if upwards else tip-gap*1.6))
    bottom=min(ink.shape[0],int(tip+gap*1.6 if upwards else tip+gap*.2))
    left=sx+sw
    right=min(ink.shape[1],int(sx+gap*1.25))
    if bottom<=top or right<=left: return False
    patch=cv2.morphologyEx(ink[top:bottom,left:right],cv2.MORPH_CLOSE,np.ones((3,1),np.uint8))
    components=cv2.connectedComponentsWithStats(patch)[2][1:]
    parts=[r for r in components if r[4]>gap*.2 and r[3]>=3]
    if len(parts)!=1: return False
    x,y,w,h,area=map(int,parts[0])
    reaches_tip=abs((y if upwards else y+h)+top-tip)<gap*.3
    return (reaches_tip and x<gap*.18 and gap*.3<=w<=gap*.95
            and gap*.75<=h<=gap*1.65 and area>gap*1.2)


def suggest_eighths(gray, lines, previous_bottom, measures, offset_x):
    gap = float(np.median(np.diff(lines)))
    top = max(previous_bottom, int(lines[0] - 12 * gap), 0)
    bottom = int(lines[0] - gap)
    if bottom - top < 3 * gap:
        return
    strip = gray[top:bottom]
    _, ink = cv2.threshold(strip, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    def strokes(height, width):
        opened = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((height, width), np.uint8))
        return cv2.connectedComponentsWithStats(opened)[2][1:, :4]
    stems = [s for s in strokes(max(8, int(1.35 * gap)), 1) if s[2] < .3 * gap]
    beams = strokes(max(3, round(.17 * gap)), max(8, round(.85 * gap)))
    for measure in measures:
        for first, second in zip(measure.beats, measure.beats[1:]):
            centers = [b.notes[0].source[0] - offset_x for b in (first, second)]
            matches = [[s for s in stems if abs(s[0]-x) < .52 * gap] for x in centers]
            if any(len(group) != 1 for group in matches):
                continue
            a, b = (group[0] for group in matches)
            if b[0] - a[0] < gap:
                continue
            bands = [r for r in beams if r[0] <= a[0]+3 and r[0]+r[2] >= b[0]-2
                     and max(a[1], b[1])-3 <= r[1] <= min(a[1]+a[3], b[1]+b[3])+2]
            if len(bands) != 1:
                if single_slanted_beam(ink,a,b,gap):
                    first.suggested_denominator = second.suggested_denominator = 8
                continue
            _, y, _, h = bands[0]
            if not .14*gap <= h <= .48*gap:
                continue
            if all(abs(y-s[1]) <= .25*gap for s in (a,b)) or all(
                abs(y+h-s[1]-s[3]) <= .25*gap for s in (a,b)
            ):
                first.suggested_denominator = second.suggested_denominator = 8
    apply_beam_rhythm(measures)
    recognize_bare_stems(ink,stems,measures,gap,offset_x)
