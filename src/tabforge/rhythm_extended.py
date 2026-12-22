"""Conservative multi-beam and augmentation-dot evidence."""
import cv2
import numpy as np


def beam_count(ink,a,b,gap):
    left,right=int(a[0]+a[2]),int(b[0])
    if right-left<gap*.7: return None
    answers=[]
    for bottom in (False,True):
        ya=float(a[1]+a[3]-1 if bottom else a[1])
        yb=float(b[1]+b[3]-1 if bottom else b[1])
        if abs(yb-ya)>(right-left)*.6: continue
        profiles=[]
        for x in np.linspace(left+2,right-2,15).astype(int):
            y=ya+(yb-ya)*(x-left)/(right-left)
            offsets=np.arange(-int(gap*1.25),int(gap*1.25)+1)
            yy=np.rint(y+offsets).astype(int)
            profile=np.zeros(len(offsets),bool)
            valid=(yy>=0)&(yy<ink.shape[0])
            profile[valid]=ink[yy[valid],x]>0
            profiles.append(profile)
        consensus=np.mean(profiles,axis=0)>=.87
        edges=np.flatnonzero(np.diff(np.r_[False,consensus,False]))
        runs=[(s,t) for s,t in zip(edges[::2],edges[1::2]) if gap*.13<=t-s<=gap*.5]
        if len(runs) in (2,3) and any(s-2<=int(gap*1.25)<=t+2 for s,t in runs):
            # Beams must be parallel, spaced and connected to both stems.
            if all(gap*.15<=runs[i+1][0]-runs[i][1]<=gap*.55 for i in range(len(runs)-1)):
                answers.append(len(runs))
    return answers[0] if len(set(answers))==1 and answers else None


def augmentation_dot(ink,stem,gap,upwards):
    x,y,w,h=map(int,stem)
    head_y=y+h-.12*gap if upwards else y+.12*gap
    start=int(x+gap*.25 if upwards else x+gap*.7)
    stop=min(ink.shape[1],int(x+gap*1.25))
    top=max(0,int(head_y-gap*.45)); bottom=min(ink.shape[0],int(head_y+gap*.45))
    if start<0 or stop<=start or bottom<=top: return None
    stats=cv2.connectedComponentsWithStats(ink[top:bottom,start:stop])[2][1:]
    dots=[r for r in stats if gap*.1<=r[2]<=gap*.3 and gap*.1<=r[3]<=gap*.3
          and r[4]>=2 and .65<=r[2]/r[3]<=1.5 and r[4]/(r[2]*r[3])>=.5]
    if len(dots)!=1: return None
    dx,dy,dw,dh,_=map(int,dots[0])
    # Broken tie arcs may leave a dot-sized island. A true augmentation dot
    # has no continuation immediately to its right at the same height.
    cx=start+dx; cy=top+dy
    adjacent=ink[max(0,cy-round(gap*.3)):min(ink.shape[0],cy+dh+round(gap*.3)),
                 cx+dw:min(ink.shape[1],cx+dw+max(2,round(gap*.65)))]
    if cv2.countNonZero(adjacent)>max(1,round(gap*.12)): return None
    return [start+dx+dw/2,top+dy+dh/2,dw,dh]
