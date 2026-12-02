from pathlib import Path
import pytest
from tabforge.recognition import read_image, systems


def test_faint_staff_with_bass_clef():
    files=list(Path('samples/images').glob('*173027*'))
    if not files: pytest.skip('Local screenshot absent')
    groups,_=systems(read_image(files[0]))
    assert len(groups)==3
    assert all(abs(lines[0]-y)<=2 for lines,y in zip(groups,[141,369,569]))
    import cv2
    from tabforge.recognition import measure_boundaries
    image=read_image(files[0])
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    _,binary=systems(image)
    assert [len(measure_boundaries(binary,g,gray))-1 for g in groups]==[8,4,4]


def test_review_navigation(monkeypatch):
    from PySide6.QtWidgets import QApplication, QWidget
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from tabforge import main
    from tabforge.model import Score, Measure, Beat, Note
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    app=QApplication.instance() or QApplication([])
    class Preview(QWidget):
        def setUrl(self,url): pass
    monkeypatch.setattr(main,'QWebEngineView',Preview)
    window=main.Window()
    box=[50,20,8,12]
    window.score=Score(measures=[Measure([Beat([Note(1,2)]),Beat([Note(3,None,box)])])])
    window.refresh(); window.show(); app.processEvents()
    item=window.issues.findItems('品位待确认',Qt.MatchContains)[0]
    pos=window.issues.visualItemRect(item).center()
    QTest.mouseClick(window.issues.viewport(),Qt.LeftButton,pos=pos)
    QTest.mouseDClick(window.issues.viewport(),Qt.LeftButton,pos=pos)
    assert window.table.currentRow()==1
    assert window.source.mark==box
    beat=window.score.measures[0].beats[1]
    beat.suggested_denominator=8
    window.accept_rhythm()
    assert beat.denominator==8 and beat.rhythm_origin=='confirmed_beam'
    window.undo()
    assert window.score.measures[0].beats[1].denominator is None
    window.hide(); window.deleteLater()
