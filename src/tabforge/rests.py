"""Staff-position evidence for rectangular whole/half rests, including dots."""
import cv2
import numpy as np
from .model import Beat
from .symbols import match_glyph


def staff_grid(gray,gap):
    horizontal=cv2.morphologyEx(np.uint8(gray<254)*255,cv2.MORPH_OPEN,
                                np.ones((1,max(35,gray.shape[1]//8)),np.uint8))
    rows=np.flatnonzero((horizontal>0).sum(axis=1)>gray.shape[1]*.3)
    groups=[]
    for y in rows:
        if not groups or y-groups[-1][-1]>1: groups.append([])
        groups[-1].append(y)
    positions=np.array([np.mean(group) for group in groups])
    best=None
    for start in positions:
        for end in positions:
            spacing=(end-start)/4
            if not gap*.4<=spacing<=gap*1.1: continue
            grid=start+np.arange(5)*spacing
            hits=sum(np.min(abs(positions-y))<=max(1,spacing*.18) for y in grid)
            rank=(hits,end)
            if hits>=4 and (best is None or rank>best[0]): best=(rank,grid,spacing)
    if best is None:
        # Gray/translucent video scores have no white background. Detect their
        # local line contrast rather than thresholding the entire tinted area.
        contrast=cv2.morphologyEx(gray,cv2.MORPH_BLACKHAT,np.ones((9,1),np.uint8))
        ink=np.uint8(contrast>10)*255
        horizontal=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((1,20),np.uint8))
        rows=np.flatnonzero((horizontal>0).sum(axis=1)>gray.shape[1]*.25)
        groups=[]
        for y in rows:
            if not groups or y-groups[-1][-1]>1: groups.append([])
            groups[-1].append(y)
        positions=np.array([np.mean(group) for group in groups if len(group)<=3])
        for start in positions:
            for end in positions:
                spacing=(end-start)/4
                if not gap*.4<=spacing<=gap*1.1: continue
                grid=start+np.arange(5)*spacing
                hits=sum(np.min(abs(positions-y))<=max(1,spacing*.18) for y in grid)
                if hits==5 and (best is None or end>best[0][1]): best=((hits,end),grid,spacing)
    return None if best is None else best[1:]


def recognize_rectangular_rests(image,lines,measures,previous_bottom,ox,oy):
    gap=float(np.median(np.diff(lines)))
    top=max(0,previous_bottom,int(lines[0]-gap*12)); bottom=int(lines[0]-gap)
    if bottom-top<gap*3: return
    gray=cv2.cvtColor(image[top:bottom],cv2.COLOR_BGR2GRAY)
    grid=staff_grid(gray,gap)
    if grid is None: return
    staff,spacing=grid
    ink=cv2.threshold(gray,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)[1]
    tinted=np.median(gray)<245
    if tinted:
        ink=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,8)
    horizontal=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((1,max(35,image.shape[1]//8)),np.uint8))
    clean=ink.copy(); clean[horizontal>0]=0
    components=cv2.connectedComponentsWithStats(clean)[2][1:]
    halves=[]
    for x,y,w,h,area in components:
        if not spacing*.65<=w<=spacing*1.65 or not 1<=h<=max(2,spacing*.65): continue
        if area/(w*h)<.7 or w/h<1.3: continue
        center=x+w/2+ox
        target=next((m for m in measures if m.source[0]-m.source[2]/2<center<m.source[0]+m.source[2]/2),None)
        if target is None: continue
        note_positions=[n.source[0] for b in target.beats for n in b.notes if n.source]
        if tinted and note_positions and center>=min(note_positions)-gap: continue
        # Hanging below staff line 2 = whole; sitting above line 3 = half.
        whole=abs(y-staff[1])<=max(1,spacing*.25) and y+h/2>staff[1]
        half=abs(y+h-staff[2])<=max(1,spacing*.25) and y+h/2<staff[2]
        if whole==half: continue
        if whole and target.beats: continue
        if any(abs((b.notes[0].source if b.notes else b.source)[0]-center)<gap*.9 for b in target.beats if b.notes or b.source): continue
        dots=[r for r in components if x+w<r[0]<x+w+spacing*1.5
              and abs(r[1]+r[3]/2-(y+h/2))<spacing*(.5 if tinted else .65)
              and (not tinted or r[3]>=2 and .5<=r[2]/r[3]<=2)
              and 1<=r[2]<=max(2,spacing*.4) and 1<=r[3]<=max(2,spacing*.4)]
        dotted=bool(half and len(dots)==1)
        box=[center,top+y+h/2+oy,float(w),float(h)]
        target.beats.append(Beat(denominator=1 if whole else 2,rest=True,dotted=dotted,
            rhythm_origin='auto_rest',source=box,
            rhythm_evidence=[dict(kind='whole_rest' if whole else 'half_rest',source=box.copy(),dotted=dotted)]))
        target.beats.sort(key=lambda b:b.notes[0].source[0] if b.notes else b.source[0])
        if half: halves.append(target)
    # Clear full-size glyphs can supply a duration; tiny raster candidates
    # retain only a suggestion, with the actual duration unknown.
    symbol_ink=clean.copy()
    if tinted:
        # Removing staff lines splits a rest crossing a line. Remove the thin
        # horizontal remnants before reconnecting its adjacent vertical pieces.
        for x,y,w,h,_ in components:
            if h<=2 and w>spacing*.5: symbol_ink[y:y+h,x:x+w]=0
        symbol_ink=cv2.morphologyEx(symbol_ink,cv2.MORPH_CLOSE,np.ones((3,1),np.uint8))
    symbols=cv2.connectedComponentsWithStats(symbol_ink)[2][1:]
    for x,y,w,h,_ in symbols:
        if not spacing<h<=spacing*3 or w>spacing*1.5: continue
        if not staff[0]<y+h/2<staff[-1]: continue
        center=x+w/2+ox
        target=next((m for m in measures if m.source[0]-m.source[2]/2<center<m.source[0]+m.source[2]/2),None)
        if target is None: continue
        if h<=10 and not any(m is target for m in halves): continue
        if any(abs((b.notes[0].source if b.notes else b.source)[0]-center)<gap*.7 for b in target.beats if b.notes or b.source): continue
        found=match_glyph(symbol_ink[y:y+h,x:x+w],['rest4','rest8','rest16','rest32'],minimum=.60 if h<=10 else .72)
        if not found or found[0]!='rest8': continue
        box=[center,top+y+h/2+oy,float(w),float(h)]
        certain=h>10 and found[1]>=.75
        target.beats.append(Beat(rest=True,denominator=8 if certain else None,suggested_denominator=8,rhythm_origin='auto_rest' if certain else 'rest_candidate',source=box,
            rhythm_evidence=[dict(kind='rest8' if certain else 'rest8_candidate',similarity=found[1],source=box.copy())]))
        target.beats.sort(key=lambda b:b.notes[0].source[0] if b.notes else b.source[0])
