"""Real pixels -> OCR -> explicitly manual rhythm correction -> exports."""
from pathlib import Path
import pytest
from tabforge.recognition import recognize
from tabforge.model import Score,Measure
from tabforge.exporters import export_gp,export_gp5,export_pdf

def test_real_screenshot_with_manual_correction(tmp_path):
    images=list(Path('samples/images').glob('*173129*'))
    if not images: pytest.skip('User-owned sample is not distributed')
    s=recognize(str(images[0]))
    assert len(s.measures)==4  # printed measures 53–56, with a cursor inside 54
    assert all(m.source for m in s.measures)
    expected=[
        [8,8,8,4,8,4],
        [4,8,4,8,8,8],
        [8,8,4,8,8,4],
        [4,8,4,8,8,8],
    ]
    assert [[b.denominator for b in m.beats] for m in s.measures]==expected
    assert sum(len(b.notes) for m in s.measures for b in m.beats)==24
    # All four visible measures use image-derived durations, with no manual fill.
    export_gp5(s,tmp_path/'full-automatic.gp5')
    export_gp(s,tmp_path/'full-automatic.gp')
    export_pdf(s,tmp_path/'full-automatic.pdf')
    # Reviewer correction: first complete visible measure at x~65..305.
    beats=[b for m in s.measures for b in m.beats if 40<b.notes[0].source[0]<320 and b.notes[0].source[1]>285]
    assert [b.notes[0].fret for b in beats]==[7,7,7,10,10,9]
    assert [b.notes[0].string for b in beats]==[4,4,4,4,4,3]
    assert [b.suggested_denominator for b in beats]==[8,8,None,None,None,None]
    assert [b.suggested_denominator for b in s.measures[-1].beats[-2:]]==[8,8]
    assert [b.denominator for b in beats]==[8,8,8,4,8,4]
    assert beats[2].rhythm_origin==beats[4].rhythm_origin=='auto_flag'
    assert all(b.rhythm_origin=='auto_beam' for b in beats[:2])
    assert all(b.denominator==8 for b in s.measures[-1].beats[-2:])
    # Printed measure 55 is recognized end-to-end without assigning durations.
    automatic=Score(measures=[s.measures[2]])
    assert [b.denominator for b in automatic.measures[0].beats]==[8,8,4,8,8,4]
    export_gp5(automatic,tmp_path/'automatic.gp5')
    export_gp(automatic,tmp_path/'automatic.gp')
    # Measure 53 now exports using only image-derived durations as well.
    s.measures=[Measure(beats)]
    s.save(tmp_path/'project.json'); s=Score.load(tmp_path/'project.json')
    export_gp(s,tmp_path/'out.gp'); export_gp5(s,tmp_path/'out.gp5'); export_pdf(s,tmp_path/'out.pdf')
