"""Detect moving, saturated playback highlights in a fixed TAB system."""
import cv2
import numpy as np


def highlight_x(frame, y, height):
    top=max(0,round(y-height*.5))
    strip=frame[top:min(frame.shape[0],round(y+height*.5))]
    if strip.shape[0]<4: return None
    hsv=cv2.cvtColor(strip,cv2.COLOR_BGR2HSV)
    columns=np.mean((hsv[:,:,1]>22)&(hsv[:,:,2]>90),axis=0)>.58
    edges=np.flatnonzero(np.diff(np.r_[False,columns,False]))
    spans=[(a,b) for a,b in zip(edges[::2],edges[1::2]) if 2<=b-a<frame.shape[1]*.2]
    if len(spans)!=1: return None
    return sum(spans[0])/2


def crossings(points, notes, fps):
    result={}
    for (f0,x0),(f1,x1) in zip(points,points[1:]):
        if f1-f0>fps*.55 or x1-x0<1: continue
        for key,x in notes:
            if x0<x<=x1 and key not in result:
                result[key]=round(f0+(x-x0)*(f1-f0)/(x1-x0))
    return result
