from pathlib import Path
import cv2
import numpy as np
import pytest
from tabforge.video import stable_pages, recognize_video, export_source_pages
from tabforge.recognition import read_image
from tabforge.model import Score
from tabforge.overlap import page_ink, vertical_shift, shared_measures
from tabforge.video import open_video, frame_at


def test_actual_page_displacement():
    videos=list(Path('samples/videos').glob('*1.mp4'))
    if not videos: pytest.skip('Local video absent')
    with open_video(videos[0]) as (cap,_,_):
        earlier=page_ink(frame_at(cap,1350))
        later=page_ink(frame_at(cap,1500))
    assert abs(vertical_shift(earlier,later)-306)<=2
    assert vertical_shift(earlier,earlier) is None
    assert vertical_shift(later,earlier) is None


def test_match_measures_by_geometry():
    from tabforge.model import Measure
    before=[Measure(source=[100,y,120,30]) for y in [80,240,400]]
    after=[Measure(source=[100,y,120,30]) for y in [80,240,400]]
    assert shared_measures(before,after,160)=={0:1,1:2}


def test_repeated_page_and_frame_references(tmp_path):
    files=[list(Path('samples/images').glob(pattern)) for pattern in ('*173129*','*173154*')]
    if not all(files): pytest.skip('Local screenshots absent')
    a,b=[read_image(matches[0]) for matches in files]
    size=(max(a.shape[1],b.shape[1]),max(a.shape[0],b.shape[0]))
    clip=tmp_path/'pages.avi'
    writer=cv2.VideoWriter(str(clip),cv2.VideoWriter_fourcc(*'FFV1'),4,size)
    try:
        for page in (b,a,b):
            frame=np.full((size[1],size[0],3),255,np.uint8)
            frame[:page.shape[0],:page.shape[1]]=page
            for _ in range(8): writer.write(frame)
    finally:
        writer.release()
    progress=[]
    score=recognize_video(clip,crop=[0,235,a.shape[1],110],progress=progress.append)
    assert [index//8 for index in score.pages]==[0,1,2]
    recognized={m.frame for m in score.measures}
    assert {score.pages[0],score.pages[-1]} <= recognized
    flagged={issue.get('frame') for issue in score.issues if isinstance(issue,dict)}
    assert set(score.pages)-recognized <= flagged
    assert progress==sorted(progress) and progress[-1]==100
    project=tmp_path/'project.json'
    score.save(project)
    restored=Score.load(project)
    assert restored==score
    pdf=tmp_path/'pages.pdf'
    export_source_pages(restored,pdf)
    import pymupdf
    with pymupdf.open(pdf) as doc: assert len(doc)==3
    with pytest.raises(InterruptedError):
        list(stable_pages(clip,None,lambda: True,lambda n:None))
