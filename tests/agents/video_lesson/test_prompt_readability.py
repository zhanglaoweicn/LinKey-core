"""The TTS-readability contract lives in the prompts — these tests keep it there.

The narration is read aloud and becomes the subtitles word for word. That makes
the six readability rules (research doc §10.1) a *subtitle-correctness* contract,
not a style preference: a phonetic spelling ("pie" for π) is a wrong character on
screen, and a LaTeX fragment is garbled speech. The rules are cheap text in
`prompts/{zh,en}/scene_spec.md`, and prompt files are edited often — so the rules
get the same treatment as the block grammar: a test that fails when someone
softens or drops them.

Each rule is asserted via its most distinctive phrase, so a rewrite that keeps
the rule but changes wording stays green.
"""

from __future__ import annotations

import pathlib

PROMPTS = pathlib.Path(__file__).resolve().parents[3] / "deeptutor" / "agents" / "video_lesson" / "prompts"

# rule -> (zh marker, en marker). Markers are distinctive phrases, not whole lines.
RULES = {
    "1: no LaTeX/notation": (r"\frac{a}{b}", r"\frac{a}{b}"),
    "2: formula blocks not copied": ("不得抄进旁白", "do not copy its content"),
    "3: operators read as words": ("百分之", "percent"),
    "4: digits are the only exception": ("唯一例外", "the only exception"),
    "5: Greek letters as symbols": ("负π到正π", 'not "pie"'),
    "6: everything pronounceable": ("能读出来", "pronounceable"),
}


def _text(language: str) -> str:
    return (PROMPTS / language / "scene_spec.md").read_text(encoding="utf-8")


def test_all_six_readability_rules_are_in_both_prompts():
    for rule, (zh_marker, en_marker) in RULES.items():
        zh = _text("zh")
        en = _text("en")
        assert zh_marker in zh, f"{rule}: zh prompt lost the rule ({zh_marker!r})"
        assert en_marker in en, f"{rule}: en prompt lost the rule ({en_marker!r})"


def test_the_soft_version_of_the_rule_is_gone():
    """The old line「不要念公式符号」read as style advice; the hard rules replaced it.

    Keeping both would leave the model two conflicting registers — the soft one
    always wins, because it is shorter.
    """
    for language in ("zh", "en"):
        text = _text(language)
        assert "不要念公式符号" not in text, "zh soft rule still present"
        assert "do not read symbols aloud" not in text, "en soft rule still present"


def test_the_rules_are_presented_as_hard_constraints():
    """The rules must read as prohibitions, not suggestions.

    Rule 1 and rule 5 carry bold markers in both languages; that is deliberate —
    they are the two rules whose violation puts a *wrong character* on screen
    (garbled notation, phonetic spelling), versus merely awkward phrasing.
    """
    for language in ("zh", "en"):
        text = _text(language)
        assert "**" in text
        if language == "zh":
            assert "**禁止**" in text
            assert "**希腊字母写符号、不写谐音**" in text
        else:
            assert "**Never**" in text
            assert "**Greek letters are written as symbols" in text
