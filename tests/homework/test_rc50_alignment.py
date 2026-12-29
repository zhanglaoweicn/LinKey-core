from deeptutor.api.routers.homework import _ocr_repair_problems, _clean_paper_problems
from deeptutor.agents.homework_reader import ocr_bboxes
from deeptutor.agents.homework_reader.line_split import split_lines


def test_choice_fragments_do_not_make_two_columns():
    lines = []
    for i in range(6):
        lines.append(dict(left=12, top=100*i, width=850, height=25, text=f"{i+1}.选择正确的答案"))
        for x, char in zip((20,250,600,820),"ABCD"):
            lines.append(dict(left=x, top=100*i+45, width=85, height=25,text=char+".选项"))
    out = split_lines(lines,1000,700)
    assert not out["two_column"]
    assert all("D.选项" in row["question_text"] for row in out["problems"])


def test_strict_repair_no_partial_overwrite(monkeypatch):
    ps = [{"question_text":"6.甲"},{"question_text":"7.乙"}]
    boxes = {6:[0,0,1,0.3]}
    monkeypatch.setattr(ocr_bboxes,"ocr_question_boxes",lambda *a,**kw:boxes)
    assert not _ocr_repair_problems("data:image/jpeg;base64,test",ps,strict=True)
    assert all("bbox" not in p for p in ps)
    boxes[7]=[0,0.4,1,0.4]
    assert _ocr_repair_problems("data:image/jpeg;base64,test",ps,strict=True)==2


def test_exact_duplicate_only():
    item = dict(question_text="9. 下列说法正确的是\nB. 内容乙\nC. 题干另有条件",options={"A":"内容甲","B":"内容乙","C":"内容丙"})
    result = _clean_paper_problems([item])[0]
    assert "B." not in result["question_text"] and "另有条件" in result["question_text"]
    assert result["options"]["B"] == "内容乙"


def test_short_stem_with_distinct_options_is_not_a_fragment():
    page = [dict(question_text="9. 下列说法正确的是",options={"A":"甲","B":"乙"}),
            dict(question_text="11. 函数的取值如下，下列说法正确的是",options={"A":"丙","B":"丁"})]
    assert len(_clean_paper_problems(page)) == 2
