"""Local OCR cache keyed by source revision, options and recognition code."""
import hashlib
import json
from pathlib import Path
from .model import Score


class PageCache:
    def __init__(self,source,crop,strings):
        source=Path(source).resolve()
        code=Path(__file__).parent
        digest=hashlib.sha256()
        for name in ('recognition.py','rhythm.py','rhythm_extended.py','symbols.py','structure.py','techniques.py','repeats.py','rests.py','model.py','pdf_input.py'):
            digest.update((code/name).read_bytes())
        stat=source.stat()
        digest.update(json.dumps([str(source),stat.st_size,stat.st_mtime_ns,crop,strings]).encode())
        self.directory=code.parents[1]/'output'/'cache'/digest.hexdigest()
    def load(self,index):
        path=self.directory/(str(index)+'.json')
        try: return Score.load(path)
        except (OSError,ValueError,KeyError,TypeError): return None
    def save(self,index,score):
        try:
            self.directory.mkdir(parents=True,exist_ok=True)
            score.save(self.directory/(str(index)+'.json'))
        except OSError:
            pass
