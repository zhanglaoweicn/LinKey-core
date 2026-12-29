"""「题目语言 ≠ 教学语言」契约测试（吸收自 OpenMAIC 语言推断规则，研究文档 §15.3-5）。

背景：LinKey 的输出语言由界面语言锁定（``services/prompt/language.py``），但
「外语学科该怎么教」此前没有约定——英语作业题会被整段翻译，学生看不到原文，
违背「用母语学外语」的常识。契约落在四处：对话辅导（k12_tutor/prompts.py）、
解题（solve system.md）、板书（system_lean.md）、课件（scene_spec.md）。

与 test_prompt_readability.py 同一手法：每条规则用最独特的短语做 marker，
改措辞不换含义时测试仍然绿；把规则删掉或软化就会红。
"""

from __future__ import annotations

import pathlib

PKG = pathlib.Path(__file__).resolve().parents[2] / "deeptutor"

K12_PROMPTS = PKG / "capabilities" / "k12_tutor" / "prompts.py"
SOLVE = PKG / "capabilities" / "solve" / "prompts"
LESSON = PKG / "agents" / "video_lesson" / "prompts"

# marker -> (zh text, en text)
MARKERS = {
    "title": ("题目语言 ≠ 教学语言", "Problem language ≠ teaching language"),
    "native-tongue rule": ("用母语学外语", "learn a language through your native tongue"),
    "material verbatim": ("保留原文", "in the original wording"),
}


def _read(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


def test_k12_dialogue_carries_the_contract():
    text = _read(K12_PROMPTS)
    for name, (zh_marker, _) in MARKERS.items():
        assert zh_marker in text, f"k12 prompts.py lost {name} ({zh_marker!r})"
    # 契约必须真的进了系统块，不能只是定义了没挂上。
    assert "lines.append(LANGUAGE)" in text


def test_deep_solve_prompts_carry_the_contract():
    for language, marker in (("zh", MARKERS["title"][0]), ("en", MARKERS["title"][1])):
        text = _read(SOLVE / language / "system.md")
        assert marker in text, f"solve system.md ({language}) lost the contract ({marker!r})"
        native = MARKERS["native-tongue rule"][0 if language == "zh" else 1]
        assert native in text, f"solve system.md ({language}) lost the native-tongue rule"


def test_lean_board_prompts_carry_the_contract():
    for language, marker in (("zh", MARKERS["title"][0]), ("en", MARKERS["title"][1])):
        text = _read(SOLVE / language / "system_lean.md")
        assert marker in text, f"system_lean.md ({language}) lost the contract ({marker!r})"


def test_lesson_scene_spec_carries_the_contract():
    for language, marker in (("zh", MARKERS["title"][0]), ("en", MARKERS["title"][1])):
        text = _read(LESSON / language / "scene_spec.md")
        assert marker in text, f"scene_spec.md ({language}) lost the contract ({marker!r})"
        material = MARKERS["material verbatim"][0 if language == "zh" else 1]
        assert material in text, f"scene_spec.md ({language}) lost the material-verbatim rule"
