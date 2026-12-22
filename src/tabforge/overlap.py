"""Align adjacent score pages by evidence of upward movement on the screen."""
import cv2
import numpy as np


def page_ink(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY_INV, 21, 15)


def vertical_shift(previous, current):
    if previous.shape != current.shape:
        return None
    height, width = current.shape
    band = max(24, height // 9)
    if height < 3 * band or width < 120:
        return None
    votes = []
    # Two bands and three independent columns. Repeated grid lines or a
    # single matching riff cannot establish displacement of the viewport.
    for y in (height // 20, height // 20 + band):
        for col in range(3):
            left = (col * 30 + 5) * width // 100
            right = left + width // 4
            patch = current[y:y+band, left:right]
            if cv2.countNonZero(patch) < patch.size * .014:
                continue
            scores = cv2.matchTemplate(previous[:,left:right], patch,
                                       cv2.TM_CCOEFF_NORMED).ravel()
            peak = int(scores.argmax())
            quality = scores[peak]
            scores[max(0,peak-3):peak+4] = -1
            if quality > .82 and quality - scores.max() > .065:
                votes.append(peak-y)
    if len(votes) < 4:
        return None
    shift = int(np.median(votes))
    if shift < band or sum(abs(v-shift)<=2 for v in votes) < 4:
        return None
    return shift


def shared_measures(previous, current, shift):
    """Map current measure indices to earlier indices at the displaced position."""
    matches = {}
    used = set()
    for i, measure in enumerate(current):
        if not measure.source: continue
        x,y,w,h = measure.source
        for j, earlier in enumerate(previous):
            if j in used or not earlier.source: continue
            px,py,pw,ph = earlier.source
            if (abs(x-px)<=4 and abs(y+shift-py)<=3 and abs(w-pw)<=6 and abs(h-ph)<=4):
                matches[i] = j
                used.add(j)
                break
    return matches


def row_overlap(previous,current,old,new,top=0):
    """Compare complete systems even when page headers change height."""
    if previous.shape!=current.shape or current.shape[1]<160:return {}
    def rows(bars):
        result={}
        for i,m in enumerate(bars):
            if not m.source:return []
            result.setdefault(round(m.source[1]-top),[]).append(i)
        return list(result.items())
    a,b=rows(old),rows(new)
    if min(len(a),len(b))<2:return {}
    p,q=(cv2.GaussianBlur(im,(5,5),1.1) for im in (previous,current))
    best={}
    best_score=.79
    for k in range(1,min(len(a),len(b))+1):
        pairs={}
        scores=[]
        for (y,indices),(r,targets) in zip(a[-k:],b[:k]):
            if len(indices)!=len(targets):break
            if any(abs(old[i].source[j]-new[t].source[j])>6
                   for i,t in zip(indices,targets) for j in (0,2)):break
            h=old[indices[0]].source[3]
            up=min(round(h*2),y-3,r)
            down=min(round(h*.6),len(p)-y-3,len(q)-r)
            if min(up,down)<10:break
            patch=q[r-up:r+down,4:-4]
            if np.std(patch)<12:break
            quality=cv2.matchTemplate(p[y-up-3:y+down+3],patch,cv2.TM_CCOEFF_NORMED).max()
            if quality<.77:break
            scores.append(quality)
            pairs.update(zip(targets,indices))
        else:
            if np.mean(scores)>best_score:
                best_score=np.mean(scores)
                best=pairs
    return best


def horizontal_shift(previous,current):
    if previous.shape!=current.shape: return None
    height,width=current.shape
    votes=[]
    for low,high in ((0,height//2),(height//2,height)):
        for fraction in (.03,.12,.22,.32):
            x=int(width*fraction); patch=current[low+2:high-2,x:x+width//12]
            if cv2.countNonZero(patch)<patch.size*.015: continue
            values=cv2.matchTemplate(previous[low:high],patch,cv2.TM_CCOEFF_NORMED)
            row,peak=np.unravel_index(values.argmax(),values.shape); quality=values[row,peak]
            values[:,max(0,peak-3):peak+4]=-1
            if quality>.72 and quality-values.max()>.05: votes.append(peak-x)
    for candidate in votes:
        agreeing=[v for v in votes if abs(v-candidate)<=3]
        if len(agreeing)>=3 and -3<=candidate<width*.9:
            shift=int(np.median(agreeing))
            return 0 if abs(shift)<=3 else shift if shift>width*.08 else None
    # Repeated eighths can give several equally good small-window matches.
    # Check a wider band containing both TAB and staff, including barlines.
    start=4
    if width<160 or np.std(current[:,start:width//3])<12:return None
    values=cv2.matchTemplate(previous,current[:,start:width//3],cv2.TM_CCOEFF_NORMED).ravel()
    peak=int(values.argmax());quality=values[peak]
    values[max(0,peak-4):peak+5]=-1
    if quality>.80 and quality-values.max()>.05 and peak-start>width*.08:
        return peak-start
    return None


def shared_horizontal_measures(previous,current,shift,left,right):
    matches={}
    for i,m in enumerate(current):
        if not m.source: continue
        x,y,w,h=m.source
        for j,p in enumerate(previous):
            if j in matches.values() or not p.source: continue
            px,py,pw,ph=p.source
            # Compare the common visible intersection, including clipped edges.
            a=max(left,x-w/2,px-pw/2-shift)
            b=min(right,x+w/2,px+pw/2-shift)
            clipped_left=x-w/2<=left+3 or px-pw/2<=left+3
            clipped_right=x+w/2>=right-3 or px+pw/2>=right-3
            left_ok=clipped_left or abs(x-w/2-(px-pw/2-shift))<=6
            right_ok=clipped_right or abs(x+w/2-(px+pw/2-shift))<=6
            if b-a>min(w,pw)*.6 and left_ok and right_ok and abs(y-py)<=3 and abs(h-ph)<=max(4,.15*max(h,ph)):
                matches[i]=j; break
    return matches
