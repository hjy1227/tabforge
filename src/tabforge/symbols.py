"""Scale-normalized SMuFL glyph matching using the bundled Bravura font."""
from functools import lru_cache
from pathlib import Path
import cv2
import numpy as np
from PIL import Image,ImageDraw,ImageFont


@lru_cache(maxsize=1)
def glyphs():
    font_path=Path(__file__).resolve().parents[2]/'node_modules/@coderline/alphatab/dist/font/Bravura.woff'
    font=ImageFont.truetype(str(font_path),64)
    result={}
    codes={'rest4':0xE4E5,'rest8':0xE4E6,'rest16':0xE4E7,'rest32':0xE4E8,
           'whole':0xE0A2,'half_head':0xE0A3,'flag16up':0xE242,'flag16down':0xE243,
           'flag32up':0xE244,'flag32down':0xE245}
    for name,code in codes.items():
        text=chr(code)
        box=font.getbbox(text)
        canvas=Image.new('L',(box[2]-box[0]+4,box[3]-box[1]+4))
        ImageDraw.Draw(canvas).text((2-box[0],2-box[1]),text,font=font,fill=255)
        data=np.array(canvas)
        coords=cv2.findNonZero(data)
        x,y,w,h=cv2.boundingRect(coords)
        result[name]=data[y:y+h,x:x+w]
    return result


def match_glyph(patch,names,minimum=.72):
    coords=cv2.findNonZero(patch)
    if coords is None: return None
    x,y,w,h=cv2.boundingRect(coords)
    if w<3 or h<4: return None
    cropped=patch[y:y+h,x:x+w]
    ranked=[]
    for name in names:
        template=glyphs()[name]
        tolerance=.45 if minimum<.72 and h<=10 and name.startswith('rest') else .3
        if abs(np.log((w/h)/(template.shape[1]/template.shape[0])))>tolerance: continue
        normalized=cv2.resize(cropped,(40,64),interpolation=cv2.INTER_AREA)>100
        expected=cv2.resize(template,(40,64),interpolation=cv2.INTER_AREA)>100
        union=np.count_nonzero(normalized|expected)
        similarity=np.count_nonzero(normalized&expected)/max(1,union)
        ranked.append((similarity,name))
    ranked.sort(reverse=True)
    if ranked and ranked[0][0]>=minimum and (len(ranked)==1 or ranked[0][0]-ranked[1][0]>=.07):
        return ranked[0][1],float(ranked[0][0])
    return None
