"""Local curve evidence for ties and slurs between adjacent visible notes."""
import cv2
import numpy as np
from .rhythm import head_kind,single_slanted_beam,hollow_head,aligned_stems,filled_head_center
from .rhythm_extended import beam_count
from .model import Measure,Beat,Note
from fractions import Fraction
from copy import deepcopy
from .rests import staff_grid
from .techniques import curve_label,tab_pair_letter


def recognize_percussive_labels(image,lines,measures,engine,ox,oy,cancel,previous_bottom=0):
    """Read aligned S/P technique rows between standard staff and TAB.

    Require a repeated mixed S/P row. This deliberately excludes isolated P
    above an arc (pull-off), section headings and letters inside the TAB.
    """
    gap=float(np.median(np.diff(lines)))
    top=max(previous_bottom,0,int(lines[0]-12*gap)); bottom=int(lines[0]-gap)
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    grid=staff_grid(gray[top:bottom],gap) if bottom>top else None
    if grid is None: return
    lo=int(top+grid[0][-1]+gap*.5); hi=int(lines[0]-gap*.5)
    if hi<=lo: return
    strip=image[lo:hi]
    ink=cv2.threshold(gray[lo:hi],0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)[1]
    labels=[]
    for x,y,w,h,_ in cv2.connectedComponentsWithStats(ink)[2][1:]:
        if not gap*.4<=h<=gap or not gap*.2<=w<=gap*.8: continue
        if y<1 or y+h>=hi-lo: continue
        if cancel(): raise InterruptedError('已取消')
        patch=strip[max(0,y-2):y+h+2,max(0,x-2):x+w+2]
        patch=cv2.copyMakeBorder(patch,6,6,6,6,cv2.BORDER_CONSTANT,value=(255,255,255))
        found=engine(cv2.resize(patch,None,fx=3,fy=3),use_det=False,use_cls=False,use_rec=True)
        if found.txts and found.txts[0].strip().upper() in ('S','P') and found.scores[0]>=.75:
            labels.append((found.txts[0].strip().upper(),float(found.scores[0]),[x+w/2+ox,lo+y+h/2+oy,int(w),int(h)]))
    for label,confidence,box in labels:
        row=[item for item in labels if abs(item[2][1]-box[1])<gap*.2]
        if len(row)<3 or {item[0] for item in row}!={'S','P'}: continue
        aligned=[(b,n) for m in measures for b in m.beats for n in b.notes
                 if len(n.source)==4 and abs(n.source[0]-box[0])<gap*.4]
        if len(aligned)!=1: continue
        beat,note=aligned[0]
        if note.manual or set(note.effects)&{'拍弦','勾拉弦','点弦'}: continue
        note.effects.append('拍弦' if label=='S' else '勾拉弦')
        beat.rhythm_evidence.append(dict(kind='percussive_label',label=label,confidence=confidence,source=box))


def insert_rest_measures(score,index,count):
    if not 0<=index<=len(score.measures) or not 1<=count<=128:
        raise ValueError('休止插入范围无效')
    meter=score.measures[index].meter if index<len(score.measures) else []
    meter=meter or [score.numerator,score.denominator]
    remaining=Fraction(*meter); beats=[]
    for d in (1,2,4,8,16,32):
        while remaining>=Fraction(1,d):
            beats.append(Beat(denominator=d,rest=True,rhythm_origin='manual'))
            remaining-=Fraction(1,d)
    if remaining: raise ValueError('拍号无法拆分为支持的时值')
    score.measures[index:index]=[Measure(beats=deepcopy(beats),meter=list(meter)) for _ in range(count)]
    score.history.append(dict(action='insert_multirest',measure=index,count=count))


def expand_visible_multirests(image,lines,measures,engine,ox,oy,cancel):
    """Expand only a capped H-bar with a clearly recognized integer count."""
    gap=float(np.median(np.diff(lines)))
    bottom=int(lines[0]-gap); top=max(0,int(lines[0]-12*gap))
    if bottom-top<gap*3: return measures
    strip=image[top:bottom]
    gray=cv2.cvtColor(strip,cv2.COLOR_BGR2GRAY)
    ink=cv2.threshold(gray,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)[1]
    bars=cv2.connectedComponentsWithStats(cv2.morphologyEx(ink,cv2.MORPH_OPEN,
        np.ones((max(3,round(gap*.22)),max(12,round(gap*2))),np.uint8)))[2][1:]
    result=[]
    for measure in measures:
        count=None
        if not measure.beats:
            mx,_,mw,_=measure.source
            for x,y,w,h,_ in bars:
                if not mx-mw/2<x+w/2+ox<mx+mw/2 or not gap*.18<=h<=gap*.7: continue
                if w>mw*.75: continue
                cap_height=max(2,round(gap*.3))
                def cap(cx):
                    roi=ink[max(0,y-cap_height):min(ink.shape[0],y+h+cap_height),
                            max(0,cx-3):min(ink.shape[1],cx+4)]
                    return roi.size and np.max((roi>0).sum(axis=0))>=h+cap_height
                if not cap(int(x)) or not cap(int(x+w-1)): continue
                if cancel(): raise InterruptedError('已取消')
                patch=strip[max(0,int(y-gap*3.5)):max(0,int(y-gap*.6)),
                            max(0,int(x-gap*.3)):min(strip.shape[1],int(x+w+gap*.3))]
                if not patch.size: continue
                found=engine(patch,use_det=False,use_cls=False,use_rec=True)
                text=found.txts[0].strip() if found.txts else ''
                if text.isdigit() and 2<=int(text)<=64 and found.scores[0]>.9:
                    count=int(text); break
        if count is None: result.append(measure)
        else:
            for _ in range(count):
                expanded=deepcopy(measure)
                expanded.beats=[Beat(denominator=1,rest=True,rhythm_origin='auto_multirest',
                    source=measure.source.copy(),rhythm_evidence=[dict(kind='H_bar_count',count=count)])]
                result.append(expanded)
    return result


def arc_between(ink,a,b,gap,direction_hint=None,max_span=9,max_depth=1):
    left=int(a[0]+gap*.25); right=int(b[0]-gap*.25)
    if right-left<gap or right-left>gap*max_span: return None
    for direction in (-1,1):
        if direction_hint is not None and direction!=direction_hint: continue
        for lift in (0,.15,.3):
            for depth in np.arange(.25,max_depth+.01,.05):
                hits=0; straight_hits=0
                traced=[]
                for t in np.linspace(.2,.8,13):
                    x=round(left+t*(right-left))
                    base=a[1]+t*(b[1]-a[1])+direction*gap*lift
                    y=round(base+direction*gap*depth*4*t*(1-t))
                    tolerance=max(1,round(gap*.07))
                    if tolerance<=y<ink.shape[0]-tolerance:
                        positions=np.flatnonzero(ink[y-tolerance:y+tolerance+1,x]>0)
                        if len(positions):
                            hits+=1
                            traced.append((t,float(y-tolerance+positions[np.argmin(abs(positions-tolerance))])))
                    straight=round(base)
                    if 1<=straight<ink.shape[0]-1 and np.any(ink[straight-1:straight+2,x]): straight_hits+=1
                if len(traced)>=12:
                    tt=np.array([t for t,_ in traced])
                    yy=np.array([y for _,y in traced])
                    fit=np.polyfit(tt,yy,2)
                    curvature=fit[0]
                    residual=float(np.mean((np.polyval(fit,tt)-yy)**2))
                else: curvature=0; residual=100
                # A nearly straight remnant can fit the shallow middle of a
                # parabola. Require measurable curvature, not just sampled ink.
                if hits>=12 and straight_hits<=6 and direction*curvature<-gap*1.5 and residual<.4:
                    return [left,float(min(a[1],b[1])-gap),right-left,float(abs(a[1]-b[1])+gap*2)]
    return None


def recognize_hammer_labels(image,lines,measures,engine,ox,oy,cancel):
    """Require a TAB arc, explicit H/P label and compatible same-string notes."""
    gap=float(np.median(np.diff(lines)))
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    ink=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,8)
    beats=[b for m in measures for b in m.beats]
    for first,second in zip(beats,beats[1:]):
        if cancel(): raise InterruptedError('已取消')
        if first.rest or second.rest or len(first.notes)!=1 or len(second.notes)!=1: continue
        a,b=first.notes[0],second.notes[0]
        if a.manual or a.effects or a.slur or b.tie: continue
        if a.fret is None or b.fret is None or a.fret==b.fret or a.string!=b.string: continue
        if len(a.source)!=4 or len(b.source)!=4: continue
        ax,ay=a.source[0]-ox,a.source[1]-oy
        bx,by=b.source[0]-ox,b.source[1]-oy
        if not gap*1.2<bx-ax<gap*5 or abs(ay-by)>gap*.25: continue
        arc=arc_between(ink,(ax,ay-gap*.35),(bx,by-gap*.35),gap,-1)
        if arc is None: continue
        left=max(0,int(ax)); right=min(image.shape[1],int(bx))
        top=max(0,int(min(ay,by)-gap*3)); bottom=min(image.shape[0],int(min(ay,by)-gap*.7))
        patch=image[top:bottom,left:right]
        if not patch.size: continue
        components=cv2.connectedComponentsWithStats(ink[top:bottom,left:right])[2][1:]
        candidates=[]
        for x,y,w,h,_ in components:
            if not gap*.35<h<gap*1.1 or not gap*.2<w<gap*1.2: continue
            if abs(left+x+w/2-(ax+bx)/2)>gap*.6: continue
            candidates.append((x,y,w,h))
        if len(candidates)!=1: continue
        x,y,w,h=map(int,candidates[0])
        label=patch[max(0,y-2):y+h+2,max(0,x-2):x+w+2]
        label=cv2.copyMakeBorder(label,6,6,6,6,cv2.BORDER_CONSTANT,value=(255,255,255))
        found=engine(cv2.resize(label,None,fx=3,fy=3),use_det=False,use_cls=False,use_rec=True)
        expected='H' if b.fret>a.fret else 'P'
        if not found.txts or found.txts[0].strip()!=expected or found.scores[0]<.95: continue
        a.effects.append('击勾弦'); a.structure_origin='auto_tab_hammer'
        first.rhythm_evidence.append(dict(kind='hammer_pull',label=expected,
            source=[left+x+w/2+ox,top+y+h/2+oy,w,h],
            target=b.source.copy(),confidence=float(found.scores[0])))
    # A single shared arc can span H then P across three notes. Each adjacent
    # pair still needs its own explicit letter; a pitch change is insufficient.
    for group in zip(beats,beats[1:],beats[2:]):
        if any(b.rest or len(b.notes)!=1 for b in group):continue
        a,b,c=(beat.notes[0] for beat in group)
        if any(n.manual or n.fret is None or len(n.source)!=4 for n in (a,b,c)):continue
        if len({n.string for n in (a,b,c)})!=1 or max(n.source[1] for n in (a,b,c))-min(n.source[1] for n in (a,b,c))>gap*.25:continue
        if not gap*2<c.source[0]-a.source[0]<gap*7:continue
        arc=arc_between(ink,(a.source[0]-ox,a.source[1]-oy-gap*.35),(c.source[0]-ox,c.source[1]-oy-gap*.35),gap,-1)
        if arc is None:continue
        labels=[tab_pair_letter(image,ink,u,v,gap,ox,oy,engine) for u,v in ((a,b),(b,c))]
        expected=['H' if v.fret>u.fret else 'P' if v.fret<u.fret else '' for u,v in ((a,b),(b,c))]
        if any(label is None or label[0]!=want for label,want in zip(labels,expected)):continue
        for beat,note,target,label in zip(group,(a,b),(b,c),labels):
            if '击勾弦' not in note.effects:note.effects.append('击勾弦')
            note.structure_origin='auto_group_hammer';note.slur=False
            beat.rhythm_evidence.append(dict(kind='hammer_pull',label=label[0],confidence=label[1],source=label[2],target=target.source.copy()))


def recognize_curves(image,lines,measures,ox,oy,engine=None,edge_context=None):
    gap=float(np.median(np.diff(lines)))
    top=max(0,int(lines[0]-12*gap)); bottom=int(lines[0]-gap)
    if bottom-top<gap*3: return
    gray=cv2.cvtColor(image[top:bottom],cv2.COLOR_BGR2GRAY)
    ink=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,8)
    raw=ink.copy()
    head_ink=cv2.threshold(gray,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)[1]
    grid=staff_grid(gray,gap)
    staff=grid[0] if grid is not None else None
    horizontal=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((1,max(40,image.shape[1]//8)),np.uint8))
    ink[horizontal>0]=0
    stems=cv2.connectedComponentsWithStats(cv2.morphologyEx(raw,cv2.MORPH_OPEN,np.ones((max(8,int(gap*1.35)),1),np.uint8)))[2][1:,:4]
    stems=[s for s in stems if s[2]<gap*.3]
    blobs=cv2.connectedComponentsWithStats(cv2.morphologyEx(raw,cv2.MORPH_OPEN,
        np.ones((max(2,round(gap*.12)),max(3,round(gap*.25))),np.uint8)))[2][1:]
    def head(note):
        x=note.source[0]-ox
        hollow=hollow_head(raw,x,gap) or hollow_head(head_ink,x,gap,counter_ink=raw)
        if hollow: return hollow[2:]
        candidates=aligned_stems(stems,x,gap,staff,note.source[2],raw)
        if len(candidates)!=1: return None
        stem=candidates[0]
        if abs(stem[0]-x)>=gap*.9: x=float(stem[0])
        contours,hierarchy=cv2.findContours(raw,cv2.RETR_TREE,cv2.CHAIN_APPROX_SIMPLE)
        holes=[]
        if hierarchy is not None:
            for i,contour in enumerate(contours):
                hx,hy,hw,hh=cv2.boundingRect(contour)
                if hierarchy[0][i][3]<0 or not gap*.25<hw<gap*.9 or not gap*.15<hh<gap*.6: continue
                if abs(hx+hw/2-x)>gap*.6: continue
                if min(abs(hy+hh/2-stem[1]),abs(hy+hh/2-stem[1]-stem[3]))>gap*.4: continue
                holes.append((hx,hy,hw,hh))
        for i,a in enumerate(holes):
            for b in holes[i+1:]:
                left=min(a[0],b[0]);upper=min(a[1],b[1]);w=max(a[0]+a[2],b[0]+b[2])-left;h=max(a[1]+a[3],b[1]+b[3])-upper
                if gap*.5<w<gap and gap*.3<h<gap*.8:
                    return left+w/2,upper+h/2
        heads=[]
        for bx,by,bw,bh,_ in blobs:
            cx,cy=bx+bw/2,by+bh/2
            if not gap*.35<=bw<=gap*1.2 or not gap*.18<=bh<=gap*.8: continue
            if abs(cx-x)>gap*.8: continue
            if min(abs(cy-stem[1]),abs(cy-stem[1]-stem[3]))>gap*.35: continue
            heads.append((abs(cx-x),cx,cy))
        if heads:
            _,cx,cy=min(heads)
            return cx,cy
        # A filled head on a staff line can belong to a page-wide component.
        # Its thick interior survives both the thin line and a gray background.
        for upward in ((True,False) if np.median(gray)<245 else ()):
            sx,sy,sw,sh=map(int,stem)
            cy=sy+sh if upward else sy
            left=max(0,int(sx-gap)); right=min(raw.shape[1],int(sx+gap))
            upper=max(0,int(cy-gap*.5)); lower=min(raw.shape[0],int(cy+gap*.5))
            local=raw[upper:lower,left:right].copy()
            local[:,max(0,sx-left):sx+sw-left]=0
            distance=cv2.distanceTransform(local,cv2.DIST_L2,5)
            _,radius,_,point=cv2.minMaxLoc(distance)
            hx,hy=left+point[0],upper+point[1]
            if radius<gap*.24 or point[0]<=1 or point[0]>=local.shape[1]-2: continue
            if abs(hx-x)>gap*.5 or (upward and hx>=sx) or (not upward and hx<=sx+sw): continue
            return hx,hy
        kind=head_kind(raw,stem,gap)
        if kind is None: return None
        up=kind[1]
        return (stem[0]+(-.28 if up else .28)*gap,
                stem[1]+(stem[3]-.12*gap if up else .12*gap))
    def direction_for(point):
        candidates=aligned_stems(stems,point[0],gap,staff)
        if len(candidates)!=1: return None
        s=candidates[0]
        return 1 if abs(point[1]-(s[1]+s[3]))<abs(point[1]-s[1]) else -1
    # Some TAB renderers omit the fret on a tied continuation. A visible
    # head and a curved connection are required before creating that event.
    for stem in sorted(stems,key=lambda s:s[0]):
        sx=float(stem[0])
        existing=[b for m in measures for b in m.beats if b.notes]
        if any(abs(b.notes[0].source[0]-ox-sx)<gap*.8 for b in existing): continue
        before=[b for b in existing if b.notes[0].source[0]-ox<sx]
        if not before: continue
        first=max(before,key=lambda b:b.notes[0].source[0])
        if len(first.notes)!=1: continue
        origin=first.notes[0]
        if origin.fret is None: continue
        stub=Note(origin.string,origin.fret,source=[sx-gap*.28+ox,0,0,0])
        ah,bh=head(origin),head(stub)
        if ah is None or bh is None or abs(ah[1]-bh[1])>gap*.3: continue
        arc=arc_between(ink,ah,bh,gap,direction_for(ah))
        if arc is None: continue
        target_x=float(bh[0]+ox)
        for measure in measures:
            mx,_,mw,_=measure.source
            if not mx-mw/2<target_x<mx+mw/2: continue
            note=Note(origin.string,origin.fret,
                source=[target_x,origin.source[1],float(gap*.7),float(gap*.7)],
                tie=True,structure_origin='auto_omitted_tie')
            beat=Beat([note])
            following=[s for s in stems if s[0]>stem[0]+gap]
            if following:
                next_stem=min(following,key=lambda s:s[0])
                count=beam_count(raw,stem,next_stem,gap)
                if count or single_slanted_beam(raw,stem,next_stem,gap):
                    beat.denominator=2**((count or 1)+2); beat.rhythm_origin='auto_beam'
            arc[0]+=ox; arc[1]+=top+oy
            beat.rhythm_evidence.append(dict(kind='omitted_fret_tie',source=arc))
            measure.beats.append(beat)
            measure.beats.sort(key=lambda b:b.notes[0].source[0] if b.notes else b.source[0])
            break
    beats=[beat for measure in measures for beat in measure.beats]
    if edge_context is not None and beats:
        # Keep the image evidence for both halves of a system break. A TAB
        # parenthesis alone is ambiguous (ghost note / tied continuation).
        for name,beat,side in (('incoming',beats[0],-1),('outgoing',beats[-1],1)):
            if beat.rest or len(beat.notes)!=1: continue
            note=beat.notes[0]
            if note.manual or note.fret is None or len(note.source)!=4: continue
            point=head(note)
            if point is None: continue
            boundary=measures[0].source[0]-measures[0].source[2]/2-ox if side<0 else measures[-1].source[0]+measures[-1].source[2]/2-ox
            if side>0 and boundary-point[0]>gap*5: continue
            for distance in np.arange(1.6,4.1,.2):
                x=point[0]+side*gap*distance
                if not 0<x<ink.shape[1] or side*(boundary-x)<0: continue
                arc=arc_between(ink,(x,point[1]) if side<0 else point,
                                point if side<0 else (x,point[1]),gap,direction_for(point))
                if arc is not None:
                    arc[0]+=ox+arc[2]/2;arc[1]+=top+oy+arc[3]/2
                    edge_context[name]=(beat,note,arc)
                    marker=dict(kind='system_'+name,source=arc.copy())
                    if marker not in beat.rhythm_evidence:beat.rhythm_evidence.append(marker)
                    break
    for first,second in zip(beats,beats[1:]):
        if first.rest or second.rest or len(first.notes)!=1 or len(second.notes)!=1: continue
        a,b=first.notes[0],second.notes[0]
        if a.fret is None or b.fret is None: continue
        ah,bh=head(a),head(b)
        if ah is None or bh is None: continue
        label=curve_label(image[top:bottom],raw,ah,bh,gap,engine,ox,top+oy) if engine is not None and a.string==b.string and a.fret!=b.fret else None
        long_hollow=(first.denominator in (1,2) and second.denominator in (1,2)
                     and hollow_head(raw,a.source[0]-ox,gap) and hollow_head(raw,b.source[0]-ox,gap))
        arc=arc_between(ink,ah,bh,gap,direction_for(ah),max_span=32 if long_hollow else 9,max_depth=1.8 if label else 1)
        # Engravers may keep a tie below a barline while the two stems
        # change direction. In that case the first stem alone cannot choose
        # the arc side; both endpoints still require actual curved ink.
        if arc is None and direction_for(ah)!=direction_for(bh):
            arc=arc_between(ink,ah,bh,gap,direction_for(bh))
        if arc is None: continue
        same=a.string==b.string and a.fret==b.fret
        if not same and a.string==b.string and not a.manual and engine is not None:
            if label and label[0]=='sl.':
                a.effects=[e for e in a.effects if e not in ('滑音','滑出上','滑出下')]
                a.effects.append('圆滑滑音');a.slur=False;a.structure_origin='auto_staff_slide'
                first.rhythm_evidence.append(dict(kind='legato_slide',label='sl.',confidence=label[1],source=label[2],target=b.source.copy()))
                continue
            if label and label[0]==('H' if b.fret>a.fret else 'P'):
                if '击勾弦' not in a.effects: a.effects.append('击勾弦')
                a.slur=False;a.structure_origin='auto_staff_hammer'
                first.rhythm_evidence.append(dict(kind='hammer_pull',label=label[0],confidence=label[1],source=label[2],target=b.source.copy()))
                continue
        # Short arcs at screen resolution can be confused with staff remnants.
        # Keep the candidate visible for review rather than changing playback.
        if bh[0]-ah[0]<gap*4:
            continue
        if same: b.tie=True; b.structure_origin='auto_curve'
        elif not set(a.effects)&{'滑音','圆滑滑音','击勾弦'}:
            a.slur=True; a.structure_origin='auto_curve'
        arc[0]+=ox; arc[1]+=top+oy
        kind='tie' if same else 'technique_curve' if set(a.effects)&{'滑音','圆滑滑音','击勾弦'} else 'slur'
        second.rhythm_evidence.append(dict(kind=kind,source=arc))
    tab_gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    tab_ink=cv2.adaptiveThreshold(tab_gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,8)
    for beat in beats:
        for note in beat.notes:
            if len(note.source)!=4 or set(note.effects)&{'滑音','圆滑滑音','滑出上','滑出下'}: continue
            nx,ny,_,_=note.source; nx-=ox; ny-=oy
            left=max(0,int(nx+gap*.25)); right=min(image.shape[1],int(nx+gap*1.5))
            upper=max(0,int(ny-gap*.7)); lower=min(image.shape[0],int(ny+gap*.7))
            patch=tab_ink[upper:lower,left:right]
            if not patch.size: continue
            segments=cv2.HoughLinesP(patch,1,np.pi/180,threshold=max(3,int(gap*.3)),
                minLineLength=max(4,int(gap*.5)),maxLineGap=1)
            if segments is None: continue
            candidates=[]
            for x1,y1,x2,y2 in segments.reshape(-1,4):
                if x2<x1: x1,x2,y1,y2=x2,x1,y2,y1
                if x2-x1<gap*.35 or not .4<=abs(y2-y1)/max(1,x2-x1)<=1.8: continue
                candidates.append((x1,y1,x2,y2))
            directions={1 if line[3]>line[1] else -1 for line in candidates}
            if len(directions)!=1: continue
            note.effects.append('滑出下' if 1 in directions else '滑出上')


def connect_system_ties(measures):
    """Connect adjacent systems only when both printed curve halves exist."""
    for previous,current in zip(measures,measures[1:]):
        if not previous.beats or not current.beats:continue
        before=previous.beats[-1];beat=current.beats[0]
        if before.rest or beat.rest or len(before.notes)!=1 or len(beat.notes)!=1:continue
        tail=next((e['source'] for e in before.rhythm_evidence if e['kind']=='system_outgoing'),None)
        head=next((e['source'] for e in beat.rhythm_evidence if e['kind']=='system_incoming'),None)
        if tail is None or head is None:continue
        origin=before.notes[0];target=beat.notes[0]
        if previous.frame==current.frame and (len(previous.source)!=4 or len(current.source)!=4 or abs(previous.source[1]-current.source[1])<max(previous.source[3],current.source[3])):continue
        if target.manual or origin.manual or origin.fret!=target.fret or origin.string!=target.string: continue
        if set(origin.effects+target.effects)&{'闷音','幽灵音','滑出上','滑出下'}: continue
        target.tie=True;target.structure_origin='auto_system_tie'
        evidence=dict(kind='system_tie',source=head.copy(),target=tail.copy(),target_frame=previous.frame)
        beat.rhythm_evidence[:]=[e for e in beat.rhythm_evidence if e['kind']!='system_tie']
        beat.rhythm_evidence.append(evidence)
