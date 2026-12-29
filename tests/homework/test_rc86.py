from deeptutor.agents.homework_reader.ocr_bboxes import _filter_inline_numbers


def test_inline_number():
    a = dict(n=7,x=.025,y=.05,w=.209,h=.033)
    b = dict(a,n=8,y=.2)
    c = dict(n=1,x=.274,y=.042,w=.033,h=.018)
    assert _filter_inline_numbers([c,a,b]) == [a,b]
    assert _filter_inline_numbers([c,a]) == [c,a]
    assert _filter_inline_numbers([c,a,b],[1]) == [c,a,b]
    assert len(_filter_inline_numbers([c,a,b,dict(c,n=2,y=.3)])) == 4
