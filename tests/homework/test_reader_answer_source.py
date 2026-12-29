from deeptutor.agents.homework_reader.homework_reader_agent import _coerce_problems


def test_printed_key_is_not_a_child_answer_or_teacher_mark():
    for verdict in ("correct", "incorrect"):
        raw = dict(question_text="求 x+y 的值。", answer_source="printed", answer_text="A",
                   teacher_verdict=verdict, teacher_comment="答案A", answer_bbox=[0.1, 0.2, 0.2, 0.1],
                   options={"A":"-8", "D":"8"})
        p, = _coerce_problems([raw])
        assert not p["answer_text"] and not p["answer_bbox"]
        assert not p["teacher_comment"] and p["teacher_verdict"] == "unknown"
        assert p["options"]["A"] == "-8" and p["options"]["D"] == "8"
        assert raw["answer_text"] == "A"


def test_handwriting_with_printed_material_and_legacy_input_survive():
    for extra in ({}, {"answer_source":"handwritten"}):
        p, = _coerce_problems([dict(question_text="求 x+y 的值。", answer_text="B",
                                   teacher_verdict="incorrect", **extra)])
        assert p["answer_text"] == "B" and p["teacher_verdict"] == "incorrect"


def test_numbering_restart_preserves_page_order_and_distinct_questions():
    import asyncio
    from deeptutor.api.routers.homework import _fill_missing_qnos
    rows = [dict(question_text=f"{i}. 填空", section="一、填空题", confidence=.8)
            for i in range(1, 13)]
    rows.extend(dict(question_text=f"{i}. 判断", section="二、判断题", confidence=.9)
                for i in (1, 2))
    repeat = dict(rows[0], confidence=.1)
    result = asyncio.run(_fill_missing_qnos(None, "", [*rows, repeat]))
    assert result == rows
    single = asyncio.run(_fill_missing_qnos(None, "", [repeat, rows[0], rows[1]]))
    assert single == rows[:2]


def test_answer_grid_preserves_repeated_letters_and_ambiguous_cells():
    from deeptutor.agents.homework_reader.homework_reader_agent import _grid_answers
    rows = [dict(question_text=f"{i}. 选择", options={"A":"甲","B":"乙","C":"丙"}, answer_text="B")
            for i in (2, 1, 3, 4, 4, 5, 6, 7)]
    rows[0]["answer_text"] = ""
    rows[-1]["has_correction"] = True
    rows[-2]["answer_source"] = "printed"
    grid = {"1":"C", "2":"C", "3":"", "4":"A", "5":"D", "6":"A", "7":"C"}
    out = _grid_answers({"problems":rows,"answer_grid":grid})
    assert [r["answer_text"] for r in out] == ["C", "", *list("BBBBBB")]
    assert "核对" in out[1]["answer_note"]
    assert rows[1]["answer_text"] == "B"


def test_material_stem_survives_standalone_repair():
    import asyncio
    from deeptutor.api.routers.homework import _fill_missing_qnos
    full = dict(question_text="1935年提出。\n4．与北段相比", confidence=.8)
    short = dict(question_text="4. 与北段相比", confidence=.95)
    for rows in ([full, short], [short, full]):
        assert asyncio.run(_fill_missing_qnos(None, "", rows)) == [full]
