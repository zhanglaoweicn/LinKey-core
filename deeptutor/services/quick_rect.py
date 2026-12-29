"""Strict local rectangle solver. Never evaluate or embed user HTML."""
import re

_PATTERN = re.compile(
    r"(?:一个)?长方形[，,]?长(?:是|为)?([1-9][0-9]{0,2})(厘米|米|毫米|cm|mm|m)[，,、]"
    r"宽(?:是|为)?([1-9][0-9]{0,2})\2[，,。](?:求|计算|请问)?(?:它的|这个长方形的|该长方形的|长方形的)?"
    r"(面积|周长)(?:是多少|为多少|多少)?[。？?]?"
)


def solve(text):
    if not isinstance(text, str) or len(text) > 120 or re.search(r"[0-9] +[0-9]", text):
        return None
    m = _PATTERN.fullmatch(text.strip().replace(" ", ""))
    if not m:
        return None
    x, unit, y, target = m.groups()
    a, b = int(x), int(y)
    if a < b or a > 5 * b:
        return None
    unit = {"mm": "毫米", "cm": "厘米", "m": "米"}.get(unit, unit)
    area = target == "面积"
    value = a * b if area else 2 * (a + b)
    result = f"{value}{'平方' if area else ''}{unit}"
    expr = f"{a} × {b}" if area else f"({a} + {b}) × 2"
    rule = "长 × 宽" if area else "（长 + 宽）× 2"
    message = f"长方形的{target} = {rule} = {expr} = {result}。"
    width = min(360, round(210 * a / b))
    height = round(width * b / a)
    left, top = (540 - width) // 2, (310 - height) // 2
    grid = ""
    if area and a <= 20:
        grid = "".join(
            f'<path d="M{left+i*width/a:.2f} {top}v{height}" stroke="#97cdc0"/>'
            for i in range(1, a)
        ) + "".join(
            f'<path d="M{left} {top+i*height/b:.2f}h{width}" stroke="#97cdc0"/>'
            for i in range(1, b)
        )
    note = ("数一数每排有几格，一共有几排。" if grid else "求内部大小，长和宽相乘。") if area else "沿边走一圈，两条长边和两条宽边都要算。"
    html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<style>body{{font:17px/1.6 system-ui;color:#183854;background:#fff;text-align:center}}
svg{{width:100%;max-width:600px}}summary{{cursor:pointer;color:#126854}}details{{padding:9px}}</style>
<h3>长方形的{target}</h3><svg viewBox="0 0 600 300" role="img" aria-label="长{x}{unit}，宽{y}{unit}">
<rect x="{left}" y="{top}" width="{width}" height="{height}" fill="{'#def6ed' if area else 'white'}" stroke="{'#148071' if area else '#cc521c'}" stroke-width="5"/>
{grid}<g text-anchor="middle" font-size="22" fill="#183854"><text x="270" y="{top-16}">{x}{unit}</text>
<text x="{left+width+68}" y="162">{y}{unit}</text></g></svg>
<div>{note}</div><details open><summary>第 1 步 · 找关系</summary>{target} = {rule}</details>
<details><summary>第 2 步 · 代入并核对</summary>{expr} = {result}</details></html>"""
    return html, message
