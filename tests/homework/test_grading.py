"""T3.4/T4.3 验收：算术复核、双重验证分歧、入库+调度器挂接、路由。"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from deeptutor.services.mistakes import MistakeSource, MistakeStatus, MistakeStore
from deeptutor.services.mistakes.grading import (
    arithmetic_cross_check,
    grade_answer,
    ingest_graded_mistake,
)


# ---- 算术验证器 ----------------------------------------------------------------

def test_cross_check_basic_subtraction():
    r = arithmetic_cross_check("小明有12颗糖，给了同学5颗，还剩几颗？",
                               question_latex="12 - 5 = ?", child_answer="还剩 9 颗")
    assert r == {"verified": False, "expected": "7"}


def test_cross_check_correct_answer():
    r = arithmetic_cross_check("12 - 5 = ?", question_latex="12 - 5 = ?", child_answer="7")
    assert r["verified"] is True and r["expected"] == "7"


def test_cross_check_not_applicable():
    r = arithmetic_cross_check("鸡兔同笼问题", question_latex="", child_answer="5")
    assert r is None


def test_cross_check_multiplication_division():
    assert arithmetic_cross_check("3 × 4 = ?", question_latex="3 × 4 = ?", child_answer="12")["verified"] is True
    assert arithmetic_cross_check("3 × 4 = ?", question_latex="3 × 4 = ?", child_answer="7")["verified"] is False


# ---- 作答形态：分数 / 余数 / 中文 / 四舍五入 ---------------------------------------
#
# 回归背景：旧实现取"答案里最后一个数字"（`_NUM_RE.findall(...)[-1]`），
# 于是 5/12 被读成 12、3 余 1 被读成 1、3.33 按 1e-6 判定与 3.3333 不等 ——
# 三类**正确**作答全被判错，再经 grade_answer 的分歧覆盖 + 路由的判错即入库，
# 最终写进错题本。这几条用例锁的就是这个。


def test_cross_check_fraction_answer_abstains_even_when_numerically_equal():
    """分数作答**不判"对"**：数值相等时退出复核，交回 LLM。

    理由（这是本文件最容易被"改进"回去的一条）："10/24" 与 "5/12" 数值相等，
    但它到底对不对取决于题目要不要约分、要不要求最简形式 ——
    "把 10/24 化成最简分数" 答 "10/24" 是**错的**，而那个要求
    `arithmetic_cross_check` 判断不了（题干里可能根本不写）。
    没有那个信息就判对，等于替题目表态"这题不要求约分"。

    所以带不带单位都一样：能解析出分数，但结论只能是"判错"或"不判"。
    """
    for answer in ("5/12", "10/24", "5/12 千克"):
        assert arithmetic_cross_check(
            "3/4 - 1/3 = ?", question_latex="3/4 - 1/3 = ?", child_answer=answer
        ) is None, answer


def test_cross_check_simplify_question_not_judged():
    """约分题曾出现的假阳性：孩子没约分却被记为 verified=True。

    与上一条同源，但用**题干本身就是一个分数**的形态锁死 —— 这种题里
    "期望值"就是题干那个分数本身，任何数值比较都会把"没约分"判成对。
    """
    assert arithmetic_cross_check(
        "把 10/24 化成最简分数", question_latex="10/24 = ?", child_answer="10/24"
    ) is None


def test_cross_check_fraction_answer_wrong_stays_wrong():
    """数值确实不等的分数作答仍判错 —— 放弃判"对"不等于放弃抓错。"""
    for answer in ("1/2", "1/2 千克"):
        r = arithmetic_cross_check(
            "3/4 - 1/3 = ?", question_latex="3/4 - 1/3 = ?", child_answer=answer
        )
        assert r is not None and r["verified"] is False, answer


def test_cross_check_fraction_with_unit_parsed_as_fraction():
    """带单位的分数要读成 5/12，而不是读成两个数里的 12（分母）。

    判据是"不判"而不是"判错"：若实现退回按最后一个数字取值，这条会变成
    verified=False（12 ≠ 0.4167），正解与错解都被判错。
    """
    assert arithmetic_cross_check(
        "3/4 - 1/3 = ?", question_latex="3/4 - 1/3 = ?", child_answer="5/12 千克"
    ) is None


def test_cross_check_remainder_answer_not_judged():
    """带余数的作答不猜（多个数值 → 退出复核，交回 LLM）。"""
    assert arithmetic_cross_check("10 ÷ 3 = ?", question_latex="10 ÷ 3 = ?", child_answer="3 余 1") is None


def test_cross_check_chinese_numeral_not_judged():
    """中文数字不当成答错，而是不适用。"""
    assert arithmetic_cross_check("12 - 5 = ?", question_latex="12 - 5 = ?", child_answer="七") is None


def test_cross_check_rounded_answer_accepted():
    """按孩子写的位数取整后相等 → 判对（10÷3 保留两位）。"""
    r = arithmetic_cross_check("10 ÷ 3 = ?", question_latex="10 ÷ 3 = ?", child_answer="3.33")
    assert r is not None and r["verified"] is True


def test_cross_check_wrong_rounded_answer_rejected():
    """放宽容差会漏掉这条：100÷7 写 14.73 是错的（应为 14.29）。"""
    r = arithmetic_cross_check("100 ÷ 7 = ?", question_latex="100 ÷ 7 = ?", child_answer="14.73")
    assert r is not None and r["verified"] is False


def test_cross_check_answer_with_unit_uses_single_number():
    """只出现一个数值时，单位与修饰词不影响作答值。"""
    r = arithmetic_cross_check("12 - 5 = ?", question_latex="12 - 5 = ?", child_answer="7 颗")
    assert r is not None and r["verified"] is True


def test_cross_check_wrong_single_number_still_fails():
    """收紧不是放宽：真错的单数作答必须仍然判错。"""
    r = arithmetic_cross_check("12 - 5 = ?", question_latex="12 - 5 = ?", child_answer="5")
    assert r is not None and r["verified"] is False


def test_cross_check_integer_answer_to_repeating_division_stays_wrong():
    """没写小数位就不取整：10÷3 答「3」不能被凑成 3.3333 判对。

    这是 decimals>0 这道守卫的回归点——若允许 decimals==0 取整，
    舍入比对会变成"任何整数都算对"。
    """
    r = arithmetic_cross_check("10 ÷ 3 = ?", question_latex="10 ÷ 3 = ?", child_answer="3")
    assert r is not None and r["verified"] is False


def test_cross_check_mixed_number_not_judged():
    """带分数「3 又 1/3」是三个数值，不猜（交回 LLM）。"""
    assert arithmetic_cross_check(
        "10 ÷ 3 = ?", question_latex="10 ÷ 3 = ?", child_answer="3 又 1/3") is None


def test_cross_check_echoed_equation_not_judged():
    """孩子把题干算式抄回一遍：12/5/7 三个数，取「最后一个」纯属运气。"""
    assert arithmetic_cross_check(
        "12 - 5 = ?", question_latex="12 - 5 = ?", child_answer="12 - 5 = 7") is None


def test_cross_check_empty_answer_not_judged():
    """空答案不归复核管（是否算错由 LLM 判），不能在这里被钉成错题。"""
    assert arithmetic_cross_check("12 - 5 = ?", question_latex="12 - 5 = ?", child_answer="   ") is None


@pytest.mark.asyncio
async def test_fraction_answer_not_flagged_or_ingested(store, monkeypatch):
    """端到端：分数题答对时不得判错、不得标记复核、不得入库。"""
    monkeypatch.setattr("deeptutor.services.mistakes.grading.GradingAgent", FakeAgentCorrect)
    v = await grade_answer("3/4 - 1/3 = ?", "5/12", question_latex="3/4 - 1/3 = ?")
    assert v["correct"] is True
    assert v["needs_review"] is False
    assert store.list() == []


# ---- 双重验证 + 入库 ---------------------------------------------------------------

class FakeAgentWrong:
    async def process(self, question_text, child_answer, *, question_latex="", grade_band="",
                          subject="", image_base64=None, step_rubric=None):
        return {"correct": False, "correct_answer": "7", "error_tags": ["calculation"],
                "explanation": "算错了", "confidence": 0.9}


class FakeAgentCorrect:
    async def process(self, question_text, child_answer, *, question_latex="", grade_band="",
                          subject="", image_base64=None, step_rubric=None):
        return {"correct": True, "correct_answer": "9", "error_tags": [],
                "explanation": "", "confidence": 0.9}


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    return MistakeStore(tmp_path)


@pytest.mark.asyncio
async def test_wrong_answer_ingested_with_schedule(store, monkeypatch):
    monkeypatch.setattr("deeptutor.services.mistakes.grading.GradingAgent", FakeAgentWrong)
    v = await grade_answer("小明有12颗糖，给了同学5颗，还剩几颗？", "9",
                           question_latex="12 - 5 = ?")  # 参数序：(text, answer)
    # LLM 判错 + 沙箱判错 → 一致，无复核标记
    assert v["correct"] is False and v["needs_review"] is False
    m = ingest_graded_mistake(store, question_text="q", child_answer="9", verdict=v)
    assert m.source == MistakeSource.GRADING
    assert m.repetition is not None and m.repetition.next_review_at > time.time()
    assert m.status == MistakeStatus.ACTIVE


@pytest.mark.asyncio
async def test_conflict_flags_needs_review(store, monkeypatch):
    # LLM 判对（9 对）+ 沙箱判错（7 才对）→ 分歧 → needs_review，结论随沙箱
    monkeypatch.setattr("deeptutor.services.mistakes.grading.GradingAgent", FakeAgentCorrect)
    v = await grade_answer("小明有12颗糖，给了同学5颗，还剩几颗？", "9",
                           question_latex="12 - 5 = ?")  # 参数序：(text, answer)
    assert v["needs_review"] is True and v["correct"] is False


@pytest.mark.asyncio
async def test_correct_answer_not_ingested(store, monkeypatch):
    monkeypatch.setattr("deeptutor.services.mistakes.grading.GradingAgent", FakeAgentCorrect)
    v = await grade_answer("1 + 1 = ?", "2", question_latex="1 + 1 = ?")
    assert v["correct"] is True
    assert store.list() == []  # 对题不入库


# ---- 路由 -----------------------------------------------------------------------

@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    from fastapi import FastAPI
    from deeptutor.api.routers.homework import router
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app)


@pytest.mark.asyncio
async def test_grade_route_ingests(client, monkeypatch, tmp_path):
    from deeptutor.services.mistakes.models import Mistake

    fake_store = MistakeStore(tmp_path / "route")

    async def fake_grade_answer(*args, **kwargs):
        return {"correct": False, "correct_answer": "7", "error_tags": ["misread"],
                "explanation": "看错问题", "confidence": 0.8, "needs_review": False,
                "cross_check": None}

    def fake_ingest(*args, **kwargs):
        return fake_store.add(Mistake(
            question_text=kwargs.get("question_text", ""),
            wrong_answer=kwargs.get("child_answer", ""),
            source=MistakeSource.GRADING))

    # 路由在函数体内延迟导入——patch 源模块即可生效
    monkeypatch.setattr("deeptutor.services.mistakes.grading.grade_answer", fake_grade_answer)
    monkeypatch.setattr("deeptutor.services.mistakes.grading.ingest_graded_mistake", fake_ingest)

    r = client.post("/api/homework/grade", json={
        "question_text": "12 - 5 = ?", "child_answer": "9", "question_latex": "12 - 5 = ?"})
    d = r.json()
    assert d["ok"] is True and d["correct"] is False
    assert d.get("mistake_id")


def test_grade_route_requires_fields(client):
    r = client.post("/api/homework/grade", json={})
    assert r.json()["ok"] is False


def test_grade_route_strips_answer_fields(client, monkeypatch):
    """学生端边界：`correct_answer` 与 `cross_check.expected` 都不得出现在响应体里。

    两者装的是同一样东西 —— 答案本身。前端 `toSafeGrade` 的白名单会丢掉它们，
    但白名单只管渲染、不管传输：原样发出去，打开 devtools 就读得到。
    这条用例锁的是"答案不出网"，不是"界面不渲染"。
    """

    async def fake_grade_answer(*args, **kwargs):
        return {"correct": False, "correct_answer": "7", "error_tags": ["calculation"],
                "explanation": "算错了", "confidence": 0.8, "needs_review": False,
                "cross_check": {"verified": False, "expected": "7"}}

    monkeypatch.setattr("deeptutor.services.mistakes.grading.grade_answer", fake_grade_answer)
    r = client.post("/api/homework/grade", json={
        "question_text": "12 - 5 = ?", "child_answer": "5", "question_latex": "12 - 5 = ?",
        "ingest": False})
    d = r.json()
    assert d["ok"] is True and d["correct"] is False
    assert "cross_check" not in d
    assert "correct_answer" not in d
    # 整个 body 里都不许出现 expected（含嵌套）
    assert "expected" not in r.text


# ---- 三态判定：没判准 ≠ 判错 ----------------------------------------------------

def test_normalize_missing_correct_is_none_not_false():
    """模型没给 `correct` 时必须为 None。

    旧实现是 ``bool(data.get("correct"))``，缺字段 → False。下游链条会把它放大成：
    路由 `correct is False` 命中 → 入库错题本 → 进复习调度 → 进家长报告。
    一次**没判定**因此变成一次**答错**，孩子三天后要重做一道他答对的题。
    """
    from deeptutor.agents.grading.grading_agent import _normalize

    assert _normalize({"explanation": "看不出来"})["correct"] is None
    assert _normalize({"correct": None})["correct"] is None
    assert _normalize({"correct": "不确定"})["correct"] is None
    assert _normalize({"correct": False})["correct"] is False
    assert _normalize({"correct": True})["correct"] is True
    assert _normalize({"correct": "对"})["correct"] is True


def test_normalize_does_not_invent_error_tag_when_undecided():
    """没判定时不许兜底成"计算失误" —— 那是替模型编了一个结论。"""
    from deeptutor.agents.grading.grading_agent import _normalize

    assert _normalize({"explanation": "看不清"})["error_tags"] == []
    assert _normalize({"correct": False})["error_tags"] == ["calculation"]


def test_normalize_strips_error_tags_when_correct():
    """判对时留着错因标签，判定条会显示"对了 + 计算失误"这种自相矛盾的组合。"""
    from deeptutor.agents.grading.grading_agent import _normalize

    out = _normalize({"correct": True, "error_tags": ["calculation"]})
    assert out["correct"] is True and out["error_tags"] == []


@pytest.mark.asyncio
async def test_undecided_verdict_is_not_ingested(store, monkeypatch):
    """端到端：模型判不出 → correct None + needs_review，且**不入库**。"""

    class FakeAgentUndecided:
        async def process(self, question_text, child_answer, *, question_latex="",
                          grade_band="", subject="", image_base64=None, step_rubric=None):
            return {"explanation": "孩子的答案看不清", "correct": None}

    monkeypatch.setattr(
        "deeptutor.services.mistakes.grading.GradingAgent", FakeAgentUndecided
    )
    # 用一道沙箱也插不上手的题（非纯算式），走纯 LLM 分支
    v = await grade_answer("下面这句话用了什么修辞手法？", "比喻")
    assert v["correct"] is None
    assert v["needs_review"] is True
    assert store.list() == []


def test_grade_route_returns_ok_for_undecided(client, monkeypatch):
    """没判准要走 ok:true + needs_review，而不是一个没有内容的失败。

    区别在界面：ok:false 前端只能给一句"没判出来"；ok:true + needs_review
    能显示模型给的解释（"这句看不清楚"），孩子知道下一步该做什么。
    """

    async def fake_grade_answer(*args, **kwargs):
        return {"correct": None, "correct_answer": "", "error_tags": [],
                "explanation": "字形太挤，看不准写的是 7 还是 1",
                "confidence": 0.3, "needs_review": True, "cross_check": None}

    monkeypatch.setattr("deeptutor.services.mistakes.grading.grade_answer", fake_grade_answer)
    r = client.post("/api/homework/grade", json={
        "question_text": "12 - 5 = ?", "child_answer": "1", "question_latex": "12 - 5 = ?"})
    d = r.json()
    assert d["ok"] is True
    assert d["correct"] is None
    assert d["needs_review"] is True
    assert d["explanation"]


def test_grade_route_still_fails_when_agent_produces_nothing(client, monkeypatch):
    """真失败（agent 无输出）仍要 ok:false —— 不能把故障说成"没判准"。"""

    async def fake_grade_answer(*args, **kwargs):
        return {"correct": None, "needs_review": True, "error": "grading agent 无输出",
                "error_tags": [], "cross_check": None}

    monkeypatch.setattr("deeptutor.services.mistakes.grading.grade_answer", fake_grade_answer)
    r = client.post("/api/homework/grade", json={
        "question_text": "12 - 5 = ?", "child_answer": "5"})
    d = r.json()
    assert d["ok"] is False


# ---- 数值确定性预判 --------------------------------------------------------------

def test_numeric_local_verdict_handles_notations():
    from deeptutor.services.mistakes.grading import numeric_local_verdict

    v = numeric_local_verdict("1.250,50", "1250.50")
    assert v is not None and v["correct"] is True and v["graded_locally"] is True
    v = numeric_local_verdict("1250.60", "1250.50")
    assert v is not None and v["correct"] is False
    assert numeric_local_verdict("12,5 %", "12.5%")["correct"] is True


def test_numeric_local_verdict_abstains_on_ambiguity_form_and_fraction():
    from deeptutor.services.mistakes.grading import numeric_local_verdict

    assert numeric_local_verdict("12.5", "12.500 €") is None
    assert numeric_local_verdict("416,67", "417") is None
    assert numeric_local_verdict("10/24", "5/12") is None
    assert numeric_local_verdict("0.75", "3/4", question_text="结果用分数表示") is None
    assert numeric_local_verdict("0.75", "3/4") is None
    assert numeric_local_verdict("a) 1; b) 2", "a) 1; b) 3") is None
    assert numeric_local_verdict("大约 1250", "1250") is None
