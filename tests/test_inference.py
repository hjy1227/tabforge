import pytest
from tabforge.model import Score,Measure,Beat,Note,validate
from tabforge.inference import remaining_duration,apply_remaining_duration


def score():
    return Score(measures=[Measure([Beat([Note(1,2)],8) for _ in range(7)]+[Beat([Note(1,3)])])])


def test_unique_remaining_roundtrip(tmp_path):
    s=score(); apply_remaining_duration(s,0)
    assert s.measures[0].beats[-1].denominator==8
    assert not validate(s)
    assert s.history[-1]['remaining']=='1/8'
    s.save(tmp_path/'s.json')
    assert Score.load(tmp_path/'s.json')==s


def test_dotted_and_triplet():
    s=Score(measures=[Measure([Beat([Note(1,2)],2),Beat([Note(1,3)],8),Beat([Note(1,4)])])])
    apply_remaining_duration(s,0)
    assert s.measures[0].beats[-1].dotted and s.measures[0].beats[-1].denominator==4
    s=Score(measures=[Measure([Beat([Note(1,2)],2),Beat([Note(1,3)],4,triplet=True),Beat([Note(1,4)])])])
    apply_remaining_duration(s,0)
    assert s.measures[0].beats[-1].triplet and s.measures[0].beats[-1].denominator==2


@pytest.mark.parametrize('case',['partial','multiple','overfull','unknown_fret'])
def test_reject_unsafe_cases(case):
    s=score()
    if case=='partial': s.measures[0].partial=True
    if case=='multiple': s.measures[0].beats[0].denominator=None
    if case=='overfull': s.measures[0].beats[0].denominator=1
    if case=='unknown_fret': s.measures[0].beats[-1].notes[0].fret=None
    with pytest.raises(ValueError): remaining_duration(s,0)
    assert s.measures[0].beats[-1].denominator is None
