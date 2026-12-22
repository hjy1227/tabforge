"""Severity shared by the issue list and automatic preview."""
import ast
import re


def event_hint(problems,measure,mi,bi,ni):
    beat=measure.beats[bi]
    source=beat.notes[ni].source if 0<=ni<len(beat.notes) else beat.source
    hints=[]
    for p in problems:
        if p.get('severity')=='info':continue
        if p.get('measure') is None:
            box=p.get('source')
            if p.get('frame') not in (None,measure.frame) or not box or not source:continue
            if any(abs(box[j]-source[j])>=1 for j in (0,1)):continue
        elif p['measure']!=mi or p.get('beat') not in (None,bi) or p.get('note') not in (None,ni):
            continue
        elif p.get('beat') is None and bi!=0:continue
        text=p.get('message','')
        if p.get('candidate'):
            text={'fret':'请核对品位','string':'请核对弦号','duration':'请核对八分休止符','effects':'请核对演奏技巧'}[p['field']]
        elif p.get('field')=='duration' and beat.denominator is None:text='时值未知，请选择时值'
        elif p.get('field')=='fret':text='品位未知，红色 × 为占位'
        elif '总时值' in text:text='小节时长与拍号不符，请检查漏音或休止'
        if text and text not in hints:hints.append(text)
    return '\n'.join(hints)


def uncertain_notes(score):
    """Recognition scores are heuristics, not calibrated probabilities."""
    for mi,m in enumerate(score.measures):
        for bi,b in enumerate(m.beats):
            for evidence in b.rhythm_evidence:
                if evidence.get('verified'):continue
                kind=evidence.get('kind')
                if (kind=='rest8' and b.rest and b.denominator==8 and b.rhythm_origin=='auto_rest'
                        and evidence.get('similarity',1)<.8):
                    field,label='duration','八分休止符'
                elif (kind in ('percussive_label','hammer_pull') and not b.rest
                      and evidence.get('confidence',1)<.95 and any(n.effects for n in b.notes)):
                    field,label='effects','技巧标记'
                else:continue
                yield dict(measure=mi,beat=bi,note=None,field=field,severity='review',candidate=True,
                           message=f'第 {mi+1} 小节 · 第 {bi+1} 个位置的{label}不确定，请对照原图确认')
            if b.rest:continue
            for ni,n in enumerate(b.notes):
                if n.manual or n.fret is None:continue
                fields=[]
                if n.confidence.get('fret',1)<.95:fields.append('品位')
                if n.confidence.get('string',1)<.55:fields.append('弦号')
                if fields:
                    yield dict(measure=mi,beat=bi,note=ni,field='fret' if '品位' in fields else 'string',
                               severity='review',candidate=True,
                               message=f'第 {mi+1} 小节 · 第 {bi+1} 个位置的{"、".join(fields)}不确定，请对照原图确认')


def review_score(score):
    """Only send fields used by the renderer, without copying OCR evidence."""
    bars=[]
    for m in score.measures:
        beats=[]
        for b in m.beats:
            notes=[dict(string=n.string,fret=n.fret,source=n.source,tie=n.tie,slur=n.slur,effects=n.effects)
                   for n in b.notes]
            beats.append(dict(notes=notes,rest=b.rest,denominator=b.denominator,dotted=b.dotted,triplet=b.triplet))
        bars.append(dict(beats=beats,frame=m.frame,meter=m.meter,repeat_start=m.repeat_start,
                         repeat_end=m.repeat_end,alternate_ending=m.alternate_ending))
    return dict(title=score.title,source=score.source,tuning=score.tuning,bpm=score.bpm,
                numerator=score.numerator,denominator=score.denominator,measures=bars)


def classify_issue(issue):
    result=dict(issue)
    if result.get('severity') in ('info','review','error'): return result
    message=result.get('message','')
    harmless=message.startswith('小节线附近的低置信窄笔画')
    match=re.search(r'未采用 OCR 文本 (.+)，',message)
    if match:
        try: token=ast.literal_eval(match.group(1))
        except (ValueError,SyntaxError): token=None
        if isinstance(token,str) and (not token.strip() or set(token.strip())<=set('Iil|丨!.,_-')):
            harmless=True
    result['severity']='info' if harmless else 'review'
    return result
