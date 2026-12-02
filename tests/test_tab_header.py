import cv2
import numpy as np
from tabforge.recognition import tab_label_end


def image_with_lines():
    image=np.zeros((120,600),np.uint8)
    for y in (30,50,70,90): cv2.line(image,(20,y),(599,y),255,1)
    cv2.line(image,(20,30),(20,90),255,1)
    return image


def test_stacked_label_is_excluded():
    image=image_with_lines()
    for letter,y in zip('TAB',(46,66,86)):
        cv2.putText(image,letter,(35,y),cv2.FONT_HERSHEY_SIMPLEX,.5,255,1,cv2.LINE_8)
    end=tab_label_end(image,[30,50,70,90])
    assert 40<end<60


def test_opening_notes_and_chord_without_label_are_preserved():
    image=image_with_lines()
    for y in (30,50,70,90):
        cv2.putText(image,'3',(35,y+5),cv2.FONT_HERSHEY_SIMPLEX,.5,255,1,cv2.LINE_8)
    assert tab_label_end(image,[30,50,70,90])==0


def test_two_glyphs_do_not_establish_tab_label():
    image=image_with_lines()
    for letter,y in zip('TA',(46,66)):
        cv2.putText(image,letter,(35,y),cv2.FONT_HERSHEY_SIMPLEX,.5,255,1,cv2.LINE_8)
    assert tab_label_end(image,[30,50,70,90])==0
