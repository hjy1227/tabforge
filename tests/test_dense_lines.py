import cv2
import numpy as np
from tabforge.recognition import systems


def test_interrupted_string_lines_use_short_segment_fallback():
    image=np.full((125,1200,3),255,np.uint8)
    for y in (30,47,64,81):
        for x in range(0,1200,100):
            cv2.line(image,(x,y),(x+70,y),(0,0,0),1)
    assert systems(image,line_length=150)[0]==[]
    assert systems(image)[0]==[[30,47,64,81]]
