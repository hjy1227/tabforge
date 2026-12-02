from pathlib import Path
import pytest
import pymupdf
from tabforge.pdf_input import score_rows,page_scale
from tabforge.recognition import systems


def test_native_pdf_pixels_and_mapping():
    files=list(Path('samples/scores').glob('*.pdf'))
    if not files: pytest.skip('Local PDF absent')
    with pymupdf.open(files[0]) as doc:
        image,ratio,ox,oy=next(score_rows(doc,0))
        assert image.shape[:2]==(220,1153)
        assert systems(image)[0]==[[165,180,195,210]]
        assert ratio>0 and ox>0 and oy>0
        assert ox+image.shape[1]*ratio<=doc[0].rect.width*page_scale(doc[0])+2
