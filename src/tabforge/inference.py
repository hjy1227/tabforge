"""Exact remaining-duration calculation for a user-verified complete measure."""
from fractions import Fraction


def remaining_duration(score,index):
    measure=score.measures[index]
    if measure.partial: raise ValueError('弱起或不完整小节不能按满拍推断')
    unknown=[i for i,b in enumerate(measure.beats) if b.denominator is None]
    if len(unknown)!=1: raise ValueError('需要且只能有一个未知时值事件')
    if any(n.fret is None for b in measure.beats if not b.rest for n in b.notes):
        raise ValueError('请先确认未知品位，排除假音符或漏识别')
    meter=measure.meter or [score.numerator,score.denominator]
    if len(meter)!=2 or meter[0]<1 or meter[1] not in (1,2,4,8,16):
        raise ValueError('拍号无效')
    total=Fraction(0)
    for b in measure.beats:
        if b.denominator is None: continue
        if b.denominator not in (1,2,4,8,16,32): raise ValueError('已有时值无效')
        total+=Fraction(1,b.denominator)*(Fraction(3,2) if b.dotted else 1)*(Fraction(2,3) if b.triplet else 1)
    remaining=Fraction(*meter)-total
    options=[]
    for denominator in (1,2,4,8,16,32):
        for dotted,triplet in ((False,False),(True,False),(False,True)):
            value=Fraction(1,denominator)*(Fraction(3,2) if dotted else 1)*(Fraction(2,3) if triplet else 1)
            if value==remaining: options.append((denominator,dotted,triplet))
    if len(options)!=1: raise ValueError(f'剩余时值 {remaining} 无法唯一表示为当前支持的音符')
    return unknown[0],options[0],total,remaining


def apply_remaining_duration(score,index):
    event,values,total,remaining=remaining_duration(score,index)
    beat=score.measures[index].beats[event]
    beat.denominator,beat.dotted,beat.triplet=values
    beat.rhythm_origin='inferred_remainder'
    score.history.append(dict(action='infer_remaining',measure=index,beat=event,
        known_total=str(total),remaining=str(remaining),meter=score.measures[index].meter or [score.numerator,score.denominator],
        completeness_confirmed=True))
