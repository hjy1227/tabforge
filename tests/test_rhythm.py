import cv2
import numpy as np
from tabforge.rhythm import single_slanted_beam
from tabforge.rhythm import apply_beam_rhythm
from tabforge.rhythm import head_kind,recognize_bare_stems
import pytest
from tabforge.model import Score,Measure,Beat,Note
from tabforge.exporters import export_gp5


def test_slanted_single_beam_and_reject_double():
    ink=np.zeros((110,150),np.uint8)
    a=np.array([20,25,2,55])
    b=np.array([110,10,2,55])
    cv2.line(ink,(20,25),(111,10),255,4)
    assert single_slanted_beam(ink,a,b,23)
    cv2.line(ink,(20,35),(111,20),255,4)
    assert not single_slanted_beam(ink,a,b,23)


def test_thin_line_and_fragment_are_not_beams():
    ink=np.zeros((110,150),np.uint8)
    a=np.array([20,25,2,55]); b=np.array([110,10,2,55])
    cv2.line(ink,(20,25),(111,10),255,1)
    assert not single_slanted_beam(ink,a,b,23)
    cv2.line(ink,(20,25),(65,18),255,4)
    assert not single_slanted_beam(ink,a,b,23)


def test_auto_values_export_and_manual_values_survive(tmp_path):
    import guitarpro
    beats=[Beat([Note(1,3)],suggested_denominator=8) for _ in range(8)]
    score=Score(measures=[Measure(beats)])
    apply_beam_rhythm(score.measures)
    assert all(b.denominator==8 and b.rhythm_origin=='auto_beam' for b in beats)
    export_gp5(score,tmp_path/'auto.gp5')
    parsed=guitarpro.parse(str(tmp_path/'auto.gp5'),encoding='utf8')
    assert all(b.duration.value==8 for b in parsed.tracks[0].measures[0].voices[0].beats)
    beats[0].denominator=4; beats[0].rhythm_origin='manual'
    apply_beam_rhythm(score.measures)
    assert beats[0].denominator==4 and beats[0].rhythm_origin=='manual'


@pytest.mark.parametrize('hollow,expected',[(False,4),(True,2)])
def test_head_and_bare_stem(hollow,expected):
    ink=np.zeros((120,120),np.uint8)
    cv2.line(ink,(50,20),(50,74),255,1)
    cv2.ellipse(ink,(44,72),(8,5),-25,0,360,255,-1)
    if hollow: cv2.ellipse(ink,(44,72),(6,3),-25,0,360,0,-1)
    stem=np.array([50,20,1,55])
    assert head_kind(ink,stem,23)==(expected,True)
    measure=Measure([Beat([Note(1,3,source=[44,180,12,12])])])
    recognize_bare_stems(ink,[stem],[measure],23,0)
    assert measure.beats[0].denominator==expected
    # A flag-shaped branch at the free end must prevent bare-stem inference.
    cv2.ellipse(ink,(54,31),(5,11),-20,240,440,255,3)
    measure.beats[0].denominator=None
    recognize_bare_stems(ink,[stem],[measure],23,0)
    assert measure.beats[0].denominator in (None,8)
    assert measure.beats[0].denominator!=expected
