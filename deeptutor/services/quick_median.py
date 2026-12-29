"""Exact right-triangle median lesson for unambiguous plain-text questions."""
from fractions import Fraction
from math import isqrt
import re

_PATTERN = re.compile(
    r"(?:[0-9]{1,2}[.、])?(?:如图[，,])?直角三角形ABC中[，,]"
    r"∠A=90°[，,]AB=([1-9][0-9]{0,2})[，,]AC=([1-9][0-9]{0,2})[。；，,]"
    r"D[为是]斜边BC的中点[。，,]求AD(?:的长度)?(?:[，,]并说明理由)?[。？?]?"
)


def median_lesson(text):
    if re.search(r"[0-9]\s+[0-9]", text):
        return None
    match = _PATTERN.fullmatch(re.sub(r"\s+", "", text))
    if not match:
        return None
    b, c = map(int, match.groups())
    length = isqrt(b*b+c*c)
    if length**2 != b*b+c*c or max(b,c) > 3*min(b,c):
        return None
    answer = str(Fraction(length, 2))
    scale = min(400/c, 240/b)
    x, y = 300-c*scale/2, 160+b*scale/2
    right, top = 600-x, 320-y
    steps = [
        f"用勾股定理求斜边，BC = √({b}² + {c}²) = {length}。",
        "补成矩形 ABEC。对角线 AE 与 BC 相等且互相平分，所以 AD = BD = CD。",
        f"D 是 BC 的中点，所以 AD = BC ÷ 2 = {answer}。",
    ]
    board = f"**答案：AD = {answer}**\n" + "\n".join(
        f"{i}. {s}" for i, s in enumerate(steps, 1)
    )
    page = f"""<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>斜边上的中线</title><style>
body{{max-width:680px;margin:auto;padding:16px;color:#18364b;font:17px/1.7 system-ui}}
svg{{display:block;width:100%;background:#f1f8f8;border-radius:14px;margin:12px 0}}
text{{fill:#18364b;font-size:22px;text-anchor:middle}}
summary,label{{color:#07685f;cursor:pointer;font-weight:600}}
details{{padding:12px 0;border-bottom:1px solid #dce6ea}}
#guide:not(:checked)~svg .guide{{visibility:hidden}}
</style><h2>斜边上的中线有多长？</h2>
<input id="guide" type="checkbox"><label for="guide">连接 AD，补成矩形，观察三条等长线段</label>
<svg viewBox="0 0 600 320" role="img" aria-label="直角三角形 ABC，D 是斜边 BC 的中点">
<path d="M{x} {y} V{top} L{right} {y} Z M{x} {y-16} h16 v16" fill="none" stroke="#08776c" stroke-width="3"/>
<g class="guide" id="rectangle">
<path d="M{x} {top} H{right} V{y}" stroke="#08776c" fill="none" stroke-width="3" stroke-dasharray="7 4"/>
<path d="M300 160 L{right} {top}" stroke="#c4521d" stroke-width="3" stroke-dasharray="7 4"/>
<text x="{right+18}" y="{top}">E</text></g>
<g class="guide" stroke="#c4521d" stroke-width="3">
<path d="M{x} {y} L300 160"/><path d="M{x} {top} L{right} {y}" stroke-dasharray="7 4"/>
</g><circle cx="300" cy="160" r="5" fill="#c4521d"/>
<text x="300" y="139">D</text><text x="{x-18}" y="{y+18}">A</text>
<text x="{x-18}" y="{top}">B</text><text x="{right+19}" y="{y+15}">C</text>
<text x="{x-26}" y="166">{b}</text><text x="300" y="{y+27}">{c}</text></svg>
<details open><summary>第 1 步 · 先求 BC</summary>{steps[0]}</details>
<details><summary>第 2 步 · 为什么 AD 等于斜边的一半？</summary>{steps[1]}
<p>沿 AB、AC 的平行方向补画 CE 和 BE，再连接 DE。观察 D 为什么也是 AE 的中点。</p></details>
<details><summary>第 3 步 · 核对答案</summary>{steps[2]}</details></html>"""
    return page, board, "直角三角形"
