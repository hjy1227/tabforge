from tabforge.model import *
from tabforge.exporters import export_gp,export_gp5
import pytest

def sample():
    return Score(measures=[Measure([Beat([Note(1,12),Note(3,0)],1,'manual')])])

def test_json(tmp_path):
    s=sample(); s.save(tmp_path/'s.json'); assert Score.load(tmp_path/'s.json')==s

def test_unknown_and_meter():
    s=sample(); s.measures[0].beats[0].denominator=None
    assert any('时值待确认' in x for x in validate(s))
    s.measures[0].beats[0].denominator=8
    assert any('总时值' in x for x in validate(s))

def test_exports(tmp_path):
    export_gp5(sample(),tmp_path/'score.gp5')
    export_gp(sample(),tmp_path/'score.gp')
    assert (tmp_path/'score.gp').read_bytes()[:2]==b'PK'

def test_invalid_export(tmp_path):
    s=sample(); s.measures[0].beats[0].notes[0].fret=None
    with pytest.raises(ValueError): export_gp5(s,tmp_path/'bad.gp5')

def test_line_detection():
    import numpy as np, cv2
    from tabforge.recognition import systems
    image=np.full((200,600,3),255,np.uint8)
    for y in [30,50,70,90]: cv2.line(image,(0,y),(599,y),(0,0,0),1)
    assert systems(image)[0]==[[30,50,70,90]]
