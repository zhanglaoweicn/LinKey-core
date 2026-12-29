"""行级 OCR → 题目切分（2026-12-04）。

## 为什么需要这一层

百度切题引擎 `paper_cut_edu` 返回的是**已经切好的块**，切错就没有任何补救入口。
真卷实测（第 2 章基础卷 1–17 题）：论文级引擎给 13 块、丢 7 个题号，「10.」被吞成
「0.」，第 13 题题干从中间断开。行级识别（`accurate`）能拿到每一行的四角点，
切题边界由我们自己按题号判定——同一张卷切出 16 个边界（只差 11），
另一张 5 道大题全部切对。

## 切题规则（按顺序生效）

1. **分栏**：先判双栏（左右各有成规模的行簇），栏内按 `top` 升序。
   单栏竖版卷不分栏——把一栏强行劈成两栏会让题号顺序全乱。
2. **题号候选**：行首 `1.` `12、` `3．`。子题 `(1)` 不触发（不是新题）。
3. **单调递增**：只接受 `prev < n <= prev + 3` 的候选；首题不限。
   这一条是治「手写解题过程里的 1. 2. 3.」——在 18 之后出现 1/2/3 一律不进。
   允许 +1~+3 的跳跃是为了不在单题漏检时把后面所有题一起丢掉。
4. **吞位修复**：候选号不大于 prev 时，试 `n + 10k`（k=1,2）能否落进
   `(prev, prev+3]`——「10.」首位被切掉成「0.」靠这条救回来。
5. **大题分节**：`一、选择题（每题 3 分，共 30 分）` 这类标题行切节，
   节内每题带 `section` / `section_kind` / `points`（见 `sections.py`）。
   标题行本身不进题干——旧行为是并进上一题，题型与分值信息跟着丢。
6. 非题号行并入当前题的题干，bbox 取并集。

## 边界

- 只负责**题号边界与框**；文本质量取决于上游行级识别，公式/图形不保证。
  下游若已有更干净的块文本（切题引擎的 `qus_result`），应按框归属取文本。
- 题号必须印刷在行首。竖排、手写题号、整页无题号（单题拍照）不在覆盖范围。
"""

from __future__ import annotations

import re
from typing import Any

from .sections import parse_section_header, question_points

#: 行首题号：`1.` `12、` `3．`；子题 `(1)` `（1）` 不算
_QNO_RE = re.compile(r"^\s*(\d{1,2})\s*[.、．]\s*(?=\S)")

#: 大题标题行末尾粘着的题号（「…共 30 分）1. 下列…」）——行级识别常把
#: 标题与紧跟的题 1 并成一行，标题吃掉题 1 会直接丢一道题。
_SEC_TAIL_QNO_RE = re.compile(r"[）)]\s*(\d{1,2})\s*[.、．]\s*(?=\S)")

#: 行内题号（题干中间冒出来的），用于「一行粘两题」时二次拆分
_QNO_INLINE_RE = re.compile(r"[。；;]\s*(\d{1,2})\s*[.、．]\s*(?=\S)")

#: 允许的题号跳跃：漏检一题仍能继续，不被一次缺失拖死整页
_MAX_JUMP = 3

#: 双栏判据：左右两侧各有这么多行，且中线附近几乎没有行。
#: 取 2 而不是 3——整卷的某一页可能右栏只有 2–3 行（比如 21/22 两道大题），
#: 门槛设 3 会把这种页判成单栏，题号顺序随即全乱（真卷 zuo01 就卡在这）。
_COL_MIN_LINES = 2
_MIDDLE_BAND = 0.04

#: 大题标题行的最小宽度（占页宽）。真标题带分值说明，通常占 20% 以上；
#: 手写覆盖/裁边后只剩「一、选择题」几个字的碎片（约 5%）不能当节起点——
#: 真卷 zuo01 就有这么一片插在第 18 题的手写过程里，把 19–22 四道解答题
#: 全标成「选择题」，打印组卷会按选择题排版、不留答题区。错分比不分严重。
_SECTION_MIN_WIDTH = 0.12


def _section_gate(
    sec: dict[str, Any],
    box: tuple[float, float, float, float],
    page_w: float,
    cur_sec: dict[str, Any] | None,
) -> bool:
    """这条标题行配不配切节。两条闸门都是真卷误判换来的。"""
    if page_w > 0 and (box[2] - box[0]) / page_w < _SECTION_MIN_WIDTH:
        return False
    # 序号必须递增：同一标题重复印（双栏页右栏重复/跨页重印）不再切节
    order = sec.get("order") or 0
    if order and cur_sec and order <= (cur_sec.get("order") or 0):
        return False
    return True


def _is_two_column(lines: list[dict[str, Any]], width: float) -> bool:
    """判双栏。宁可判成单栏——劈错栏的代价比不分栏大得多。"""
    if width <= 0 or not lines:
        return False
    heads = [float(row.get("left") or 0) / width for row in lines
             if _QNO_RE.match(str(row.get("text") or ""))]
    if len(heads) >= 2 and max(heads) - min(heads) < 0.20:
        return False  # horizontal A/B/C/D choices do not constitute a column
    # Slightly unequal columns: the right column can start before midpage.
    if sum(x < .20 for x in heads) >= 2 and sum(.42 <= x <= .65 for x in heads) >= 2:
        return True
    left = right = middle = 0
    for ln in lines:
        x = float(ln.get("left") or 0)
        rel = x / width
        if rel < 0.45:
            left += 1
        elif rel > 0.5:
            right += 1
        else:
            middle += 1
    if left < _COL_MIN_LINES or right < _COL_MIN_LINES:
        return False
    return middle <= max(2, int(0.05 * len(lines)))


def _reading_order(lines: list[dict[str, Any]], width: float) -> tuple[list[dict[str, Any]], bool]:
    """按阅读序排行，并返回是否双栏（调用方要把这个标记传给分节逻辑）。"""
    two_col = _is_two_column(lines, width)
    if two_col:
        starts = [float(row.get("left") or 0) for row in lines
                  if _QNO_RE.match(str(row.get("text") or ""))
                  and .42*width <= float(row.get("left") or 0) <= .65*width]
        divider = min(width / 2, min(starts) - .01*width) if len(starts) >= 2 else width / 2
        for ln in lines:
            center = float(ln.get("left") or 0) + float(ln.get("width") or 0) / 2
            ln["_col"] = 0 if center < divider else 1
        return (
            sorted(lines, key=lambda l: (l["_col"], float(l.get("top") or 0), float(l.get("left") or 0))),
            True,
        )
    return sorted(lines, key=lambda l: (float(l.get("top") or 0), float(l.get("left") or 0))), False


def _fix_swallowed(n: int, prev: int | None) -> int:
    """被吞掉首位的题号：0 → 10（prev=9）、0 → 20（prev=19）。

    **只修 0**。看起来 `1 → 11` 也像吞位，但手写解题过程里的「1.」「2.」在
    21 之后会被这条规则抬成 21/22 这种合法题号，把一整页切错（真卷 zuo01
    实测：泛化成 `n + 10k` 后切出 18/21/24 三个假题号）。代价是 11 这种
    真被吞成「1.」的情况救不回来——交给缺号重读闭环。
    """
    if prev is None or n > prev or n != 0:
        return n
    for k in (1, 2, 3):
        candidate = 10 * k
        if prev < candidate <= prev + _MAX_JUMP:
            return candidate
    return n


def _box_of(ln: dict[str, Any]) -> tuple[float, float, float, float]:
    x = float(ln.get("left") or 0)
    y = float(ln.get("top") or 0)
    return x, y, x + float(ln.get("width") or 0), y + float(ln.get("height") or 0)


def split_lines(
    lines: list[dict[str, Any]],
    width: float,
    height: float,
    *,
    split_inline: bool = True,
) -> dict[str, Any]:
    """行 → {problems, paper_title, dropped}。

    ``lines`` 用像素坐标（``left/top/width/height``），返回的 bbox 是 0–1 归一化
    ——与画布、题框、笔迹层同一套坐标系。
    """
    items = [dict(ln) for ln in lines if str(ln.get("text") or "").strip()]
    if not items or width <= 0 or height <= 0:
        return {"problems": [], "paper_title": "", "dropped": [], "sections": [], "two_column": False}

    ordered, two_col = _reading_order(items, width)
    problems: list[dict[str, Any]] = []
    dropped: list[tuple[int, str]] = []
    header: list[str] = []
    sections: list[dict[str, Any]] = []
    prev: int | None = None
    cur: dict[str, Any] | None = None
    #: 当前大题（2026-12-04）：标题行出现就换节，节内每题带 section/points。
    #: 打印端「按题型重排」靠这两个字段分块、算答题区高度。
    cur_sec: dict[str, Any] | None = None

    def _open(qno: int, text: str, box: tuple[float, float, float, float]) -> None:
        nonlocal cur, prev
        entry: dict[str, Any] = {
            "question_text": text,
            "options": {},
            "answer_text": "",
            "bbox": _norm_box(box, width, height),
            "answer_bbox": None,
            "confidence": 0.8,
            "qus_type": "other",
            "_qno": qno,
            "_box": box,
            # 题号行的 y（**归一化**，与 bbox 同一坐标系）：块归属要用「块的中心
            # 离哪一题的题号行最近」，而不是「块落在哪个题的 bbox 里」——骨架题
            # 的 bbox 会吃掉整题的选项区，上一题的 bbox 常把下一题的块整个包进去。
            "_head_y": box[1] / height,
        }
        if cur_sec is not None:
            entry["section"] = cur_sec["section"]
            entry["section_no"] = cur_sec.get("section_no")
            entry["section_kind"] = cur_sec.get("kind") or "other"
            if cur_sec.get("per_points"):
                entry["points"] = cur_sec["per_points"]
        # 单题自标分值优先于大题默认值（大题每题 6 分，个别题标了 10 分）
        own = question_points(text)
        if own is not None:
            entry["points"] = own
        problems.append(entry)
        cur = problems[-1]
        prev = qno

    def _absorb(text: str, box: tuple[float, float, float, float]) -> None:
        if cur is None:
            if len(text) > 4:
                header.append(text)
            return
        cur["question_text"] = f"{cur['question_text']}\n{text}".strip()
        x0, y0, x1, y1 = cur["_box"]
        bx0, by0, bx1, by1 = box
        cur["_box"] = (min(x0, bx0), min(y0, by0), max(x1, bx1), max(y1, by1))
        cur["bbox"] = _norm_box(cur["_box"], width, height)

    for ln in ordered:
        text = str(ln.get("text") or "").strip()
        box = _box_of(ln)
        m = _QNO_RE.match(text)
        # A decimal at the beginning of a continuation line is not a question.
        if m and cur is not None and re.match(r"^\d{1,2}[.．]\d+\s*(?:cm|mm|kg|m/s|米|千克|克|元|%|％)", text):
            _absorb(text, box)
            continue
        if m:
            raw = int(m.group(1))
            n = _fix_swallowed(raw, prev)
            if prev is None or prev < n <= prev + _MAX_JUMP:
                if n != raw:
                    # 题号被修正（0 → 10）时文本也要跟着改：下游的缺号重读、
                    # 题卡显示、错题溯源全都从题干开头读题号，只改内部字段会让
                    # 第 10 题在下游变成"0 号题"（真卷实测：排序跑最后、缺号补不上）。
                    text = _QNO_RE.sub(f"{n}.", text, count=1)
                _open(n, text, box)
                continue
            # 不满足递增：手写过程里的序号、或上一题的重复引用
            dropped.append((raw, text[:40]))
            _absorb(text, box)
            continue

        # 大题标题行（2026-12-04）：切节，文本不进题干。
        # 旧行为是当普通行 absorb 进上一题，于是「二、填空题（每题 2 分）」
        # 变成上一题题干的尾巴，题型与分值信息就这么没了。
        sec = parse_section_header(text)
        if sec is not None and _section_gate(sec, box, width, cur_sec):
            cur_sec = sec
            sections.append({
                **sec,
                # 位置（归一化）：骨架不被采用时，靠「块在哪个标题下方」
                # 给切题引擎的块补 section（见 assign_sections_to_blocks）
                "top": round(box[1] / height, 4),
                "left": round(box[0] / width, 4),
                "col": 0 if (box[0] + box[2]) / 2 < width / 2 else 1,
            })
            # 标题行常与紧跟的题 1 粘成一行，题号后的部分要按题号行再走一遍
            tail = _SEC_TAIL_QNO_RE.search(text)
            if tail:
                n = int(tail.group(1))
                if prev is None or prev < n <= prev + _MAX_JUMP:
                    _open(n, text[tail.start(1):].strip(), box)
            continue

        # 一行里粘了下一题（行级识别把两行合一行）
        if split_inline and cur is not None:
            hit = _QNO_INLINE_RE.search(text)
            if hit:
                n = int(hit.group(1))
                if n == (prev or 0) + 1:
                    cut = hit.start() + 1
                    _absorb(text[:cut].strip(), box)
                    _open(n, text[cut:].strip(), box)
                    continue

        _absorb(text, box)

    for p in problems:
        p.pop("_box", None)
    return {
        "problems": problems,
        "paper_title": (header[0][:60] if header else ""),
        "dropped": dropped,
        # 本页识别出的大题（按出现顺序）：打印端组卷的分组依据
        "sections": sections,
        "two_column": two_col,
    }


def _norm_box(box: tuple[float, float, float, float], width: float, height: float) -> list[float]:
    x0, y0, x1, y1 = box
    nx0 = max(0.0, min(1.0, x0 / width))
    ny0 = max(0.0, min(1.0, y0 / height))
    nx1 = max(0.0, min(1.0, x1 / width))
    ny1 = max(0.0, min(1.0, y1 / height))
    return [round(nx0, 4), round(ny0, 4), round(max(0.0, nx1 - nx0), 4), round(max(0.0, ny1 - ny0), 4)]


def question_numbers(problems: list[dict[str, Any]]) -> list[int]:
    """题号序列（排障/闸门共用）。"""
    out: list[int] = []
    for p in problems:
        qno = p.get("_qno")
        if isinstance(qno, int):
            out.append(qno)
            continue
        m = _QNO_RE.match(str(p.get("question_text") or p.get("text") or ""))
        if m:
            out.append(int(m.group(1)))
    return out


def max_question_number(problems: list[dict[str, Any]]) -> int:
    """最大题号——判断「骨架覆盖到卷面哪儿」用。

    只读题号，不读块数：切题引擎常把一道题的选项拆成独立块，块数本来就不等于
    题数。但**最大题号**是硬事实：块里出现「22.」而骨架停在「6.」，说明行级
    识别丢了后半页，不能用骨架替换。
    """
    nums = question_numbers(problems)
    return max(nums) if nums else 0


def missing_numbers(problems: list[dict[str, Any]]) -> list[int]:
    """题号缺号（只算首尾之间，页尾未拍全不算缺）。"""
    nums = question_numbers(problems)
    if not nums:
        return []
    have = set(nums)
    return [n for n in range(min(nums), max(nums) + 1) if n not in have]


def needs_fallback(problems: list[dict[str, Any]], *, max_missing: int = 1) -> tuple[bool, str]:
    """题号闸门：这一页的行级切题结果是否可信到可以直接用。

    判据只有一条——**缺号数**。题号是印刷的、连续的，缺两个以上基本意味着
    切题边界错了（要么漏检出题号行，要么把两题粘成一行）；此时应回退视觉通道，
    而不是把半截题留给用户去手框。
    """
    nums = question_numbers(problems)
    if not nums:
        return True, "行级切题没有识别出任何题号"
    missing = missing_numbers(problems)
    if len(missing) > max_missing:
        return True, f"题号缺 {len(missing)} 个（{','.join(str(n) for n in missing[:6])}）"
    # 题号重复 = 同一题被切成两块
    if len(set(nums)) != len(nums):
        return True, "题号重复"
    return False, ""


def skeleton_worth_replacing(
    blocks: list[dict[str, Any]], skeleton: list[dict[str, Any]]
) -> tuple[bool, str]:
    """骨架能不能替换切题引擎的块。

    `needs_fallback` 只看**首尾之间**缺不缺号，看不出「只认出前半页」：
    骨架只切到 1–6（题号连续，闸门判可信），后面 7–22 整段没识别，14 块就被
    6 题替掉——整份卷子少一半（真机 zuo02 实测，只回来 6 题）。

    两条判据都不看块数本身（切题引擎常把一道题的选项拆成独立块）：
    1. **最大题号**：块里出现「22.」而骨架停在「6.」，后半页丢了
    2. **规模**：骨架题数不到块数的六成，且块数已经够多（≥6）
    """
    sk_max, blk_max = max_question_number(skeleton), max_question_number(blocks)
    if blk_max and sk_max and blk_max - sk_max >= 2:
        return False, f"骨架只到第 {sk_max} 题，块到第 {blk_max} 题"
    if len(blocks) >= 6 and len(skeleton) < len(blocks) * 0.6:
        return False, f"骨架 {len(skeleton)} 题远少于块 {len(blocks)} 个"
    return True, ""


def assign_sections_to_blocks(
    blocks: list[dict[str, Any]],
    sections: list[dict[str, Any]],
    *,
    two_column: bool = False,
) -> int:
    """骨架不被采用时，用标题行的位置给切题引擎的块补 section。

    骨架只切出前半页 → 不能替换块（会丢题），但**标题行的位置仍然可信**。
    按「块属于它上方最近的同栏标题」打标：题号与文本仍用块，只补分组与分值。

    双栏页必须按栏归属：左右两栏的标题 y 常常几乎一样（真卷 zuo02 的
    「一、选择题」在左栏 y=0.18、「二、填空题」在右栏 y=0.18），不判栏会把
    右栏的题算进左栏的大题。

    返回打标的块数。
    """
    if not sections or not blocks:
        return 0
    marked = 0
    for blk in blocks:
        box = _as_box(blk.get("bbox"))
        if box is None:
            continue
        x, y, w, h = box
        cy = y + h * 0.35  # 取顶部略偏下：标题在块上方，不会被块自身越过
        col = 0 if (x + w / 2) < 0.5 else 1
        best: dict[str, Any] | None = None
        for sec in sections:
            if two_column and sec.get("col", 0) != col:
                continue
            if float(sec.get("top") or 0) <= cy:
                if best is None or float(sec["top"]) > float(best["top"]):
                    best = sec
        if best is None:
            continue
        blk["section"] = best["section"]
        blk["section_no"] = best.get("section_no")
        blk["section_kind"] = best.get("kind") or "other"
        if best.get("per_points") and blk.get("points") is None:
            blk["points"] = best["per_points"]
        marked += 1
    return marked


def merge_skeleton_with_blocks(
    skeleton: list[dict[str, Any]],
    blocks: list[dict[str, Any]],
    *,
    min_ratio: float = 0.3,
    max_dist: float = 0.08,
) -> list[dict[str, Any]]:
    """用切题引擎的块文本填充行级骨架。

    两个来源各管一半：行级识别给**准确的题号与边界**，切题引擎给**干净的文本**
    （它去手写、拆选项，行级识别做不到）。

    归属规则是「**块的中心离哪一题的题号行最近**」，不是「块落在哪个题的 bbox
    里」——骨架题的 bbox 会吃掉整题选项区，上一题的框常常把下一题的块整个包进去
    （真卷实测：q1 拿走了"2.表示 a 与 b 的和的 2 倍"的文本）。距离阈值取
    `max_dist`（整页高度归一化），超过就不归属、保留行级原文。

    文本取「骨架的题号 + 块的正文明」，把块自带的题号前缀剥掉：题号只能来自
    行级（那是唯一可信的），正文用块的（干净）。没有归属块的题保留行级原文——
    宁可文本带手写噪声，也不能因为怕脏把整道题丢掉。
    """
    # 只按「块自带题号」配对，不做距离兜底。
    #
    # 距离配对看起来能救「不带题号的续行块」，实际会把别的题塞进来：真卷 zuo01
    # 的块 p2 是第 18 题的 (2) 小问（无题号），按距离被配给了第 19 题，题卡上
    # 就出现"19.（2）-xy+(10xy-…"这种张冠李戴。错配比文本略脏严重得多——
    # 宁可让这一题保留行级原文（题号是对的），也不能给它安上别的题的题干。
    by_qno = {sk.get("_qno"): i for i, sk in enumerate(skeleton) if isinstance(sk.get("_qno"), int)}
    matches: dict[int, list[tuple[float, dict[str, Any]]]] = {}
    for blk in blocks:
        if _as_box(blk.get("bbox")) is None:
            continue
        m = _QNO_RE.match(str(blk.get("question_text") or ""))
        idx = by_qno.get(int(m.group(1))) if m else None
        if idx is not None:
            matches.setdefault(idx, []).append((float(blk["bbox"][1]), blk))

    out: list[dict[str, Any]] = []
    for i, sk in enumerate(skeleton):
        item = dict(sk)
        qno = item.get("_qno")
        picked = sorted(matches.get(i) or [], key=lambda pair: pair[0])
        if picked:
            body = "\n".join(
                re.sub(r"^\s*\d{1,2}\s*[.、．]\s*", "", str(blk.get("question_text") or "").strip(), count=1)
                for _, blk in picked
                if str(blk.get("question_text") or "").strip()
            ).strip()
            head = f"{qno}." if isinstance(qno, int) else ""
            merged_text = f"{head}{body}".strip()
            if merged_text:
                item["question_text"] = merged_text
            options: dict[str, str] = {}
            for _, blk in picked:
                options.update(blk.get("options") or {})
            if options:
                item["options"] = options
                item["qus_type"] = "choice"
        # 骨架（行级）比块更可信，但**节信息块可能更全**：这一页没有大题
        # 标题行（标题在前一页末尾）时，切题引擎的块反而带着 section。
        # 只在骨架确实没有时补，不覆盖行级结果。
        if picked and not item.get("section"):
            for _, blk in picked:
                if blk.get("section"):
                    item["section"] = blk["section"]
                    if blk.get("section_no"):
                        item["section_no"] = blk["section_no"]
                    if blk.get("section_kind"):
                        item["section_kind"] = blk["section_kind"]
                    break
        if item.get("points") is None and picked:
            for _, blk in picked:
                if blk.get("points") is not None:
                    item["points"] = blk["points"]
                    break
        # 下游（归档/画布/错题溯源/单题编辑）全用 id 做键；骨架题必须自带，
        # 否则会话里会出现 id=None 的题，点开就报"找不到题目"。
        if not item.get("id") and isinstance(qno, int):
            item["id"] = f"q{qno}"
        item.pop("_head_y", None)
        out.append(item)
    return out


def _as_box(raw: Any) -> tuple[float, float, float, float] | None:
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    try:
        x, y, w, h = (float(v) for v in raw)
    except (TypeError, ValueError):
        return None
    if w <= 0 or h <= 0:
        return None
    return x, y, w, h
