"""Human note names in low-to-high order; storage stays high-to-low MIDI."""
import re

NAMES=('C','C#','D','D#','E','F','F#','G','G#','A','A#','B')

def note_name(midi):
    return NAMES[midi%12]+str(midi//12-1)

def format_tuning(values):
    return ' '.join(note_name(n) for n in reversed(values))

def parse_tuning(text):
    text=text.strip().replace('♯','#').replace('♭','b')
    parts=re.findall(r'[A-Ga-g](?:#|b)?(?:-?\d+)?',text)
    if re.sub(r'[A-Ga-g](?:#|b)?(?:-?\d+)?|[\s,，–—-]','',text) or len(parts) not in (4,5,6):
        raise ValueError('请输入低弦到高弦的音名，例如 EADG 或 E1 A1 D2 G2')
    pitches=[]
    for part in parts:
        m=re.fullmatch(r'([A-Ga-g])([#b]?)(-?\d+)?',part)
        pc={'C':0,'D':2,'E':4,'F':5,'G':7,'A':9,'B':11}[m[1].upper()]+({'#':1,'b':-1}.get(m[2],0))
        if m[3] is not None: value=(int(m[3])+1)*12+pc
        else:
            value=(12 if not pitches and len(parts)>=5 and m[1].upper()=='B' else 24)+pc
            while pitches and value<=pitches[-1]: value+=12
        if not 0<=value<=127 or pitches and value<=pitches[-1]: raise ValueError('请按低音到高音排列调弦；必要时标注八度，例如 B0 E1 A1 D2 G2')
        pitches.append(value)
    return list(reversed(pitches))
