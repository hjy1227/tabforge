"""Exercise desktop rendering and bundled runtime without touching user projects."""
import sys
import tempfile
import base64
import json
from pathlib import Path
if '--bundle' in sys.argv:
    sys.path.insert(0,str(Path.cwd()/'src'))
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from tabforge.main import Window
from tabforge.model import Score,Measure,Beat,Note
from tabforge.exporters import export_gp,export_gp5,export_pdf

app=QApplication([])
window=Window()
window.timer.stop()
window.score=Score(title='Release validation',measures=[Measure([Beat([Note(4,0)],1)])])
window.refresh()
temporary=tempfile.TemporaryDirectory()
directory=Path(temporary.name)
export_gp(window.score,directory/'test.gp')
export_gp5(window.score,directory/'test.gp5')
export_pdf(window.score,directory/'test.pdf')
window.show()
payload=base64.b64encode((directory/'test.gp').read_bytes()).decode()
QTimer.singleShot(2000,lambda:window.preview.page().runJavaScript('loadScore('+json.dumps(payload)+')'))
def finish():
    def report(value):
        if isinstance(value,str):
            try: value=json.loads(value)
            except ValueError: value={}
        print(json.dumps(value,ensure_ascii=False),flush=True)
        window.score.measures=[]
        app.exit(0 if value.get('svg',0)>0 and value.get('ready') else 1)
    window.preview.page().runJavaScript("JSON.stringify({svg:document.querySelectorAll('svg').length,ready:!document.querySelector('#play').disabled,status:document.querySelector('#status').textContent})",report)
QTimer.singleShot(12000,finish)
code=app.exec()
temporary.cleanup()
sys.exit(code)
