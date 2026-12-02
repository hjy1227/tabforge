from pathlib import Path
import cv2
import numpy as np
import pytest
import guitarpro
from tabforge.cursor import highlight_x,crossings
from tabforge.scroll import displacement,recognize_scroll
from tabforge.overlap import page_ink
from tabforge.model import Score,Measure,Beat,Note
from tabforge.exporters import export_gp5,export_gp
from tabforge.recognition import systems,read_image
from tabforge.assist import fetch_video,api_request


def test_scroll_and_cursor():
    items=list(Path('samples/images').glob('*173129*'))
    if not items: pytest.skip('Local screenshot absent')
    ink=page_ink(read_image(items[0])[220:])
    assert displacement(ink[:,:900],ink[:,120:1020])==120
    blank=np.zeros((40,320),np.uint8)
    assert displacement(blank,blank) is None
    img=np.full((50,300,3),255,np.uint8); img[:,70:73]=[10,100,250]
    assert highlight_x(img,25,40)==71.5
    assert crossings([(30,50),(40,80)],[(0,65)],30)=={0:35}
    assert not crossings([(30,90),(40,60)],[(0,75)],30)


@pytest.mark.parametrize('strings',[5,6])
def test_multistring_roundtrip(tmp_path,strings):
    img=np.full((200,500,3),255,np.uint8)
    lines=[30+20*i for i in range(strings)]
    for y in lines: cv2.line(img,(10,y),(490,y),(0,0,0),1)
    assert systems(img,strings)[0]==[lines]
    s=Score(tuning=[48,43,38,33,28,23][-strings:],author='Tester',
            measures=[Measure([Beat([Note(strings,7,effects=['揉弦','制音'])],4,dotted=True),
                               Beat([Note(2,0,effects=['闷音'])],8)],meter=[2,4])])
    export_gp5(s,tmp_path/'test.gp5'); export_gp(s,tmp_path/'test.gp')
    parsed=guitarpro.parse(str(tmp_path/'test.gp5'),encoding='utf-8')
    beats=parsed.tracks[0].measures[0].voices[0].beats
    assert parsed.artist=='Tester' and len(parsed.tracks[0].strings)==strings
    assert beats[0].duration.isDotted and beats[0].notes[0].effect.palmMute
    assert beats[1].notes[0].type==guitarpro.models.NoteType.dead


def test_service_validation(tmp_path):
    with pytest.raises(ValueError): fetch_video('http://example.com/x',tmp_path,lambda:False,lambda n:None)
    with pytest.raises(ValueError): api_request('http://example.com/v1','unused','unused')
