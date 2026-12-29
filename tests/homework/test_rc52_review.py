import numpy as np
from deeptutor.agents.homework_reader.line_split import split_lines,question_numbers
from deeptutor.services.page_rectify import _lift_paper_shadows

def row(x,y,t,w=80):
    return dict(left=x,top=y,width=w,height=20,text=t)

def test_uneven():
    lines=[row(40,20,"1.甲"),row(440,20,"3.丙"),row(40,100,"2.乙"),row(440,100,"4.丁")]
    result=split_lines(lines,1000,1200)
    assert result["two_column"]
    assert question_numbers(result["problems"])==[1,2,3,4]

def test_decimal():
    lines=[row(40,20,"2.长度"),row(40,60,"3.5米"),row(40,80,"3.下一题")]
    items=split_lines(lines,1000,1200)["problems"]
    assert "3.5米" in items[0]["question_text"]
    assert items[1]["question_text"]=="3.下一题"

def test_illumination():
    page=np.full((600,400,3),232,np.uint8)
    page[:,:180]=108
    page[50:53]=0
    out=_lift_paper_shadows(page)
    assert out.shape==page.shape and out[30,30,0]>175
    assert out[51,30,0]==0 and out[30,360,0]==232
    page[:,:,2]=12
    assert np.array_equal(_lift_paper_shadows(page),page)
