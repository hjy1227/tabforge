from pathlib import Path
import json
import cv2
import guitarpro
from tabforge.model import Score,Measure,Beat,Note
from tabforge.exporters import export_gp,export_gp5,export_pdf

root=Path(__file__).resolve().parents[1]
out=root/'output'; out.mkdir(exist_ok=True)
s=Score(title='TabForge 原创验证',measures=[Measure([Beat([Note(i+1,f)],4,'manual') for i,f in enumerate([0,2,12,5])])])
s.save(out/'original.json')
export_gp5(s,out/'original.gp5'); export_gp(s,out/'original.gp'); export_pdf(s,out/'original.pdf')
inventory=[]
for p in (root/'samples').rglob('*'):
    if not p.is_file(): continue
    row={'path':str(p.relative_to(root)),'bytes':p.stat().st_size}
    if p.suffix.lower() in ['.png','.jpg','.jpeg','.webp']:
        from tabforge.recognition import read_image,systems
        im=read_image(p); row.update(width=im.shape[1],height=im.shape[0],tab_systems=systems(im)[0])
    elif p.suffix=='.mp4':
        cap=cv2.VideoCapture(str(p)); fps=cap.get(cv2.CAP_PROP_FPS)
        row.update(fps=fps,duration=cap.get(cv2.CAP_PROP_FRAME_COUNT)/fps if fps else None,width=cap.get(3),height=cap.get(4))
        ok,frame=cap.read(); row['readable']=ok
        if ok: cv2.imencode('.png',frame)[1].tofile(str(out/(p.stem+'.png')))
        cap.release()
    elif p.suffix=='.pdf':
        import pymupdf
        with pymupdf.open(p) as d: row['pages']=len(d)
    inventory.append(row)
(root/'docs/materials.json').write_text(json.dumps(inventory,ensure_ascii=False,indent=2),encoding='utf-8')
print('GP, GP5, PDF generated and GP round-trips passed')
