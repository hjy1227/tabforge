from pathlib import Path
import json
from tabforge.recognition import recognize
Path('output').mkdir(exist_ok=True)
rows=[]
for p in Path('samples/images').glob('*'):
    try:
        s=recognize(str(p)); s.save(Path('output')/(p.stem+'.json'))
        rows.append({'file':p.name,'measures':len(s.measures),'notes':sum(len(b.notes) for m in s.measures for b in m.beats),'issues':s.issues})
    except Exception as e: rows.append({'file':p.name,'error':str(e)})
Path('docs/recognition-results.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(rows,ensure_ascii=False))
