"""Image evidence for technique labels and TAB cross symbols."""
import cv2
import numpy as np
import re
from .rests import staff_grid


def curve_label(image,ink,a,b,gap,engine,ox,oy):
    """Read a centered label above a proven staff curve, outside the heads."""
    left=max(0,int(a[0]));right=min(image.shape[1],int(b[0]))
    top=max(0,int(min(a[1],b[1])-gap*4));bottom=max(0,int(min(a[1],b[1])-gap*.8))
    if right<=left or bottom<=top: return None
    candidates=[]
    for x,y,w,h,_ in cv2.connectedComponentsWithStats(ink[top:bottom,left:right])[2][1:]:
        if not gap*.35<=h<=gap or not gap*.2<=w<=gap: continue
        if abs(left+x+w/2-(a[0]+b[0])/2)>gap*.7: continue
        patch=image[top+y:top+y+h,left+x:left+x+w]
        patch=cv2.copyMakeBorder(patch,6,6,6,6,cv2.BORDER_CONSTANT,value=(255,255,255))
        result=engine(cv2.resize(patch,None,fx=4,fy=4),use_det=False,use_cls=False,use_rec=True)
        value=result.txts[0].strip() if result.txts else ''
        if value in ('H','P') and result.scores[0]>=.95:
            candidates.append((value,float(result.scores[0]),[left+x+w/2+ox,top+y+h/2+oy,int(w),int(h)]))
        elif value.lower().rstrip('.')=='sl' and result.scores[0]>=.85:
            candidates.append(('sl.',float(result.scores[0]),[left+x+w/2+ox,top+y+h/2+oy,int(w),int(h)]))
    if candidates: return candidates[0] if len(candidates)==1 else None
    parts=[]
    for x,y,w,h,_ in cv2.connectedComponentsWithStats(ink[top:bottom,left:right])[2][1:]:
        if not gap*.25<=h<=gap or not 1<=w<=gap: continue
        if abs(left+x+w/2-(a[0]+b[0])/2)>gap: continue
        if top+y+h>min(a[1],b[1])-gap*1.15: continue
        parts.append((x,y,w,h))
    if len(parts)>=2:
        x=min(p[0] for p in parts);y=min(p[1] for p in parts)
        w=max(p[0]+p[2] for p in parts)-x;h=max(p[1]+p[3] for p in parts)-y
        if w<gap*2 and h<gap:
            patch=image[top+y:top+y+h,left+x:left+x+w]
            patch=cv2.copyMakeBorder(patch,6,6,6,6,cv2.BORDER_CONSTANT,value=(255,255,255))
            result=engine(cv2.resize(patch,None,fx=4,fy=4),use_det=False,use_cls=False,use_rec=True)
            value=result.txts[0].strip().lower().rstrip('.') if result.txts else ''
            if value=='sl' and result.scores[0]>=.85:
                return ('sl.',float(result.scores[0]),[left+x+w/2+ox,top+y+h/2+oy,int(w),int(h)])
    return None


def cross_evidence(patch,gap):
    if patch.size==0: return False
    gray=cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY)
    ink=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,8)
    horizontal=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((1,max(7,round(patch.shape[1]*.8))),np.uint8))
    ink[horizontal>0]=0
    lines=cv2.HoughLinesP(ink,1,np.pi/180,threshold=max(3,round(gap*.3)),
        minLineLength=max(4,round(gap*.5)),maxLineGap=1)
    if lines is None: return False
    positive=[];negative=[]
    for x1,y1,x2,y2 in lines.reshape(-1,4):
        if x2==x1: continue
        slope=(y2-y1)/(x2-x1)
        if not .5<=abs(slope)<=2: continue
        (positive if slope>0 else negative).append((slope,y1-slope*x1,min(x1,x2),max(x1,x2)))
    for m,c,a,b in positive:
        for n,d,e,f in negative:
            x=(d-c)/(m-n);y=m*x+c
            if not max(a,e)+1<=x<=min(b,f)-1:continue
            if abs(x-patch.shape[1]/2)<gap*.25 and abs(y-patch.shape[0]/2)<gap*.25: return True
    return False


def recognize_tab_crosses(image,lines,measures,ox,oy):
    gap=float(np.median(np.diff(lines)))
    for measure in measures:
        for beat in measure.beats:
            for note in beat.notes:
                if note.manual or len(note.source)!=4: continue
                if note.fret not in (None,0) and '闷音' not in note.effects: continue
                x,y,w,h=note.source;x-=ox;y-=oy
                left=max(0,int(x-w/2-2));right=min(image.shape[1],int(x+w/2+2))
                top=max(0,int(y-h/2-2));bottom=min(image.shape[0],int(y+h/2+2))
                if not cross_evidence(image[top:bottom,left:right],gap): continue
                if '闷音' not in note.effects: note.effects.append('闷音')
                note.fret=0;note.confidence['fret']=1.;note.structure_origin='auto_cross'
                beat.rhythm_evidence.append(dict(kind='tab_cross',source=note.source.copy()))


def recognize_staff_crosses(image,lines,measures,ox,oy,previous_bottom=0):
    """Corroborate a dead note at an existing TAB event from the staff alone."""
    gap=float(np.median(np.diff(lines)))
    top=max(previous_bottom,0,int(lines[0]-12*gap));bottom=int(lines[0]-gap)
    gray=cv2.cvtColor(image[top:bottom],cv2.COLOR_BGR2GRAY)
    grid=staff_grid(gray,gap) if gray.size else None
    if grid is None:return
    ink=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,8)
    stems=cv2.connectedComponentsWithStats(cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((max(8,int(gap*1.35)),1),np.uint8)))[2][1:,:4]
    stems=[s for s in stems if s[2]<gap*.3 and s[1]<=grid[0][-1] and s[1]+s[3]>=grid[0][0]]
    for measure in measures:
        for beat in measure.beats:
            for note in beat.notes:
                if note.manual or len(note.source)!=4 or note.fret not in (None,0):continue
                x=note.source[0]-ox
                candidates=[s for s in stems if abs(s[0]-x)<gap*.9]
                evidence=[]
                for stem in candidates:
                    spacing=grid[1]
                    for hx,y in ((stem[0]+spacing*.6,stem[1]-spacing*.45),(stem[0]-spacing*.6,stem[1]+stem[3]+spacing*.45)):
                        if abs(hx-x)>gap*.6:continue
                        left=max(0,round(hx-spacing*.85));right=min(image.shape[1],round(hx+spacing*.85))
                        upper=max(0,round(y-spacing*.85));lower=min(gray.shape[0],round(y+spacing*.85))
                        patch=image[top+upper:top+lower,left:right]
                        if cross_evidence(patch,spacing):evidence.append([float(hx+ox),float(top+y+oy),float(right-left),float(lower-upper)])
                if len(evidence)!=1:continue
                if '闷音' not in note.effects:note.effects.append('闷音')
                note.fret=0;note.confidence['fret']=1.
                if note.structure_origin!='auto_cross':note.structure_origin='auto_staff_cross'
                beat.rhythm_evidence.append(dict(kind='staff_cross',source=evidence[0]))


def tab_pair_letter(image,ink,a,b,gap,ox,oy,engine):
    ax,ay=a.source[0]-ox,a.source[1]-oy;bx=b.source[0]-ox
    left=max(0,int(ax));right=min(image.shape[1],int(bx))
    top=max(0,int(ay-gap*3));bottom=max(0,int(ay-gap*.7))
    if right<=left or bottom<=top:return None
    candidates=[]
    for x,y,w,h,_ in cv2.connectedComponentsWithStats(ink[top:bottom,left:right])[2][1:]:
        if not gap*.35<h<gap*1.1 or not gap*.2<w<gap*1.2:continue
        if abs(left+x+w/2-(ax+bx)/2)>gap*.6:continue
        patch=image[max(0,top+y-2):top+y+h+2,max(0,left+x-2):left+x+w+2]
        for padding in (2,6):
            padded=cv2.copyMakeBorder(patch,padding,padding,padding,padding,cv2.BORDER_CONSTANT,value=(255,255,255))
            found=engine(cv2.resize(padded,None,fx=6,fy=6),use_det=False,use_cls=False,use_rec=True)
            value=found.txts[0].strip() if found.txts else ''
            if value in ('H','P') and found.scores[0]>=.95:
                candidates.append((value,float(found.scores[0]),[left+x+w/2+ox,top+y+h/2+oy,int(w),int(h)]));break
    return candidates[0] if len(candidates)==1 else None


def diamond_evidence(ink,x,gap):
    left=max(0,round(x-gap*1.2));right=min(ink.shape[1],round(x+gap*1.2)+1)
    patch=ink[:,left:right];quality=0.
    for height in range(max(4,round(gap*.35)),max(5,round(gap*.95))+1):
        width=round(height*1.5)
        if width>=patch.shape[1] or height>=patch.shape[0]:continue
        template=np.zeros((height,width),np.uint8)
        cv2.fillConvexPoly(template,np.array([[width//2,0],[width-1,height//2],[width//2,height-1],[0,height//2]],np.int32),255)
        _,q,_,pos=cv2.minMaxLoc(cv2.matchTemplate(patch,template,cv2.TM_CCOEFF_NORMED))
        if abs(left+pos[0]+width/2-x)<gap*.7:quality=max(quality,float(q))
    return quality


def recognize_harmonic_ranges(image,lines,measures,engine,ox,oy,previous_bottom=0,cancel=lambda:False):
    """Require an explicit natural-harmonic label and a measured dashed range.

    Generic Harm. also requires diamond heads in at least two distinct note
    columns. No fret is inferred and no effect propagates beyond the bracket.
    """
    gap=float(np.median(np.diff(lines)))
    top=max(previous_bottom,0,int(lines[0]-12*gap));bottom=int(lines[0]-gap)
    gray=cv2.cvtColor(image[top:bottom],cv2.COLOR_BGR2GRAY)
    grid=staff_grid(gray,gap) if gray.size else None
    if grid is None:return
    start=int(top+grid[0][-1]+gap*.4);stop=int(lines[0]-gap*.5)
    if stop<=start:return
    full=cv2.adaptiveThreshold(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,8)
    components=cv2.connectedComponentsWithStats(full[start:stop])[2][1:]
    letters=sorted([r for r in components if gap*.35<=r[3]<=gap*1.5 and r[2]<=gap*1.6],key=lambda r:r[0])
    words=[]
    for part in letters:
        if words and part[0]-(words[-1][-1][0]+words[-1][-1][2])<gap*.6 and abs(part[1]+part[3]/2-np.mean([p[1]+p[3]/2 for p in words[-1]]))<gap*.4:
            words[-1].append(part)
        else:words.append([part])
    for word in words:
        if cancel():raise InterruptedError('已取消')
        x=min(p[0] for p in word);y=min(p[1] for p in word)
        w=max(p[0]+p[2] for p in word)-x;h=max(p[1]+p[3] for p in word)-y
        if not gap*1.2<w<gap*6:continue
        patch=image[max(0,start+y-2):start+y+h+2,max(0,x-2):x+w+3]
        padded=cv2.copyMakeBorder(patch,4,4,4,4,cv2.BORDER_CONSTANT,value=(255,255,255))
        result=engine(cv2.resize(padded,None,fx=4,fy=4),use_det=False,use_cls=False,use_rec=True)
        value=re.sub('[^a-z]','',result.txts[0].lower()) if result.txts else ''
        if value not in ('nh','harm') or result.scores[0]<.95:continue
        dashes=sorted([p for p in components if p[0]>x+w and 2<=p[2]<=gap*1.2 and p[3]<=max(2,gap*.3) and abs(p[1]+p[3]/2-(y+h/2))<gap*.35],key=lambda p:p[0])
        run=[];edge=x+w
        for part in dashes:
            if part[0]-edge>gap*1.3:break
            run.append(part);edge=part[0]+part[2]
        if len(run)<4 or edge-x<gap*4:continue
        notes=[(b,n) for m in measures for b in m.beats for n in b.notes if not n.manual and n.fret is not None and '闷音' not in n.effects and x-gap*.3<n.source[0]-ox<edge+gap*.3]
        staff_ink=full[top:int(top+grid[0][-1]+gap)]
        diamonds={round(n.source[0]/gap) for _,n in notes if diamond_evidence(staff_ink,n.source[0]-ox,gap)>=.75}
        if value=='harm' and len(diamonds)<2:continue
        for beat,note in notes:
            if '自然泛音' not in note.effects:note.effects.append('自然泛音')
            note.structure_origin='auto_natural_harmonic'
            beat.rhythm_evidence.append(dict(kind='natural_harmonic_range',label=value,confidence=float(result.scores[0]),source=[float(x+w/2+ox),float(start+y+h/2+oy),float(w),float(h)],range=[float(x+ox),float(edge+ox)],diamond_columns=len(diamonds)))
