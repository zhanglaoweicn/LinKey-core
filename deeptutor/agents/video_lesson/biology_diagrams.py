"""Deterministic SVG schematics for common biology structure diagrams.

Used as a last-resort fallback when image generation or visual QA fails. The
fallback is deliberately small and drawn with the *same* anchor coordinates that
``apply_biology_schematic`` writes back into the block's ``parts[].at``: the
pointer is correct by construction instead of hoping the picture matches a
9-grid cell.

The returned bytes are an SVG data URI body (UTF-8), never markup from a model:
labels stay as vector text in the player, so the SVG itself contains no text.
"""

from __future__ import annotations

import base64
import re
from typing import Any

_W, _H = 620, 360  # BASE_BOX aspect ratio (620 / 360)


def _anchor(fx: float, fy: float) -> tuple[float, float]:
    return (fx, fy)


def _plant_cell() -> tuple[str, dict[str, tuple[float, float]]]:
    anchors = {
        "细胞壁": _anchor(0.035, 0.28),
        "细胞膜": _anchor(0.095, 0.58),
        "原生质层": _anchor(0.135, 0.62),
        "细胞质": _anchor(0.24, 0.80),
        "液泡": _anchor(0.50, 0.46),
        "细胞液": _anchor(0.56, 0.38),
        "细胞核": _anchor(0.82, 0.70),
        "叶绿体": _anchor(0.25, 0.22),
        "线粒体": _anchor(0.76, 0.82),
    }
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{_W}" height="{_H}" viewBox="0 0 {_W} {_H}">
<rect width="{_W}" height="{_H}" fill="#f8fbf6"/>
<rect x="26" y="22" width="568" height="316" rx="34" fill="#eef7df" stroke="#6a9a3b" stroke-width="10"/>
<rect x="42" y="38" width="536" height="284" rx="24" fill="#f4f9ec" stroke="#9cc36b" stroke-width="4"/>
<ellipse cx="310" cy="168" rx="182" ry="112" fill="#d9c2ee" stroke="#9d78c4" stroke-width="4"/>
<ellipse cx="310" cy="168" rx="150" ry="88" fill="#e9dcf7"/>
<circle cx="508" cy="252" r="30" fill="#d7b8ef" stroke="#7d5aa8" stroke-width="4"/>
<circle cx="508" cy="252" r="11" fill="#8b64b8"/>
<g fill="#5ca84f" stroke="#3d7a34" stroke-width="3">
  <ellipse cx="155" cy="80" rx="26" ry="14" transform="rotate(-24 155 80)"/>
  <ellipse cx="462" cy="72" rx="24" ry="13" transform="rotate(18 462 72)"/>
  <ellipse cx="142" cy="292" rx="24" ry="13" transform="rotate(28 142 292)"/>
  <ellipse cx="466" cy="304" rx="22" ry="12" transform="rotate(-20 466 304)"/>
</g>
<g fill="#f2a65a" stroke="#b96b22" stroke-width="3">
  <rect x="448" y="282" width="34" height="17" rx="8"/>
  <rect x="222" y="302" width="32" height="16" rx="8"/>
</g>
</svg>"""
    return svg, anchors


def _red_cell() -> tuple[str, dict[str, tuple[float, float]]]:
    """Mature mammalian erythrocyte, cross section with biconcave contour."""
    anchors = {
        "细胞膜": _anchor(0.5, 0.4),
        "细胞质": _anchor(0.26, 0.5),
        "血红蛋白": _anchor(0.72, 0.48),
        "中央凹陷": _anchor(0.5, 0.6),
    }
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{_W}" height="{_H}" viewBox="0 0 {_W} {_H}">
<rect width="620" height="360" fill="#fffafa"/>
<path d="M65 180 C65 18 235 144 310 144 S555 18 555 180 C555 342 385 216 310 216 S65 342 65 180 Z"
 fill="#f59690" stroke="#9c2535" stroke-width="6"/>
<g fill="#b83342" opacity=".75">
<circle cx="446" cy="173" r="6"/><circle cx="420" cy="201" r="5"/>
<circle cx="470" cy="155" r="5"/><circle cx="147" cy="150" r="6"/>
<circle cx="187" cy="199" r="5"/><circle cx="335" cy="178" r="5"/>
</g></svg>"""
    return svg, anchors


def _animal_cell() -> tuple[str, dict[str, tuple[float, float]]]:
    anchors = {
        "细胞膜": _anchor(0.10, 0.52),
        "细胞质": _anchor(0.26, 0.76),
        "细胞核": _anchor(0.50, 0.46),
        "线粒体": _anchor(0.74, 0.74),
        "核糖体": _anchor(0.34, 0.28),
    }
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{_W}" height="{_H}" viewBox="0 0 {_W} {_H}">
<rect width="{_W}" height="{_H}" fill="#f8fafc"/>
<ellipse cx="310" cy="180" rx="252" ry="146" fill="#eef4fb" stroke="#4f86b8" stroke-width="9"/>
<ellipse cx="310" cy="180" rx="232" ry="126" fill="#f7fbff" stroke="#9bbad6" stroke-width="3"/>
<circle cx="310" cy="166" r="62" fill="#dbe7f5" stroke="#6c8fb5" stroke-width="5"/>
<circle cx="310" cy="166" r="26" fill="#9fb8d4"/>
<g fill="#f2a65a" stroke="#b96b22" stroke-width="3">
  <rect x="430" y="246" width="44" height="20" rx="10" transform="rotate(-18 452 256)"/>
  <rect x="160" y="232" width="40" height="18" rx="9" transform="rotate(20 180 241)"/>
</g>
<g fill="#7fa8d4">
  <circle cx="208" cy="100" r="5"/><circle cx="232" cy="124" r="4"/>
  <circle cx="392" cy="92" r="4"/><circle cx="420" cy="126" r="5"/>
  <circle cx="412" cy="198" r="4"/><circle cx="182" cy="182" r="4"/>
</g>
</svg>"""
    return svg, anchors


def _neuron() -> tuple[str, dict[str, tuple[float, float]]]:
    anchors = {
        "细胞体": _anchor(0.20, 0.46),
        "胞体": _anchor(0.20, 0.46),
        "细胞核": _anchor(0.20, 0.46),
        "树突": _anchor(0.09, 0.24),
        "轴突": _anchor(0.49, 0.52),
        "髓鞘": _anchor(0.62, 0.44),
        "神经末梢": _anchor(0.91, 0.50),
        "轴突末梢": _anchor(0.91, 0.50),
    }
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{_W}" height="{_H}" viewBox="0 0 {_W} {_H}">
<rect width="{_W}" height="{_H}" fill="#fbf9ff"/>
<g fill="none" stroke="#7a5ab0" stroke-width="10" stroke-linecap="round">
  <path d="M 142 166 L 62 86 M 62 86 L 34 74 M 62 86 L 74 52"/>
  <path d="M 130 150 L 96 196 M 96 196 L 54 216"/>
  <path d="M 148 182 L 108 244 M 108 244 L 76 266"/>
  <path d="M 166 166 L 566 180"/>
</g>
<g fill="#e6d8f8" stroke="#7a5ab0" stroke-width="4">
  <rect x="262" y="146" width="74" height="44" rx="20"/>
  <rect x="362" y="150" width="78" height="44" rx="20"/>
  <rect x="466" y="154" width="64" height="44" rx="20"/>
</g>
<circle cx="124" cy="164" r="42" fill="#d9c2ee" stroke="#6d4fa3" stroke-width="5"/>
<circle cx="124" cy="164" r="15" fill="#8b64b8"/>
<g fill="none" stroke="#7a5ab0" stroke-width="7" stroke-linecap="round">
  <path d="M 566 180 L 594 154 L 604 132"/>
  <path d="M 566 180 L 602 198 L 612 224"/>
</g>
</svg>"""
    return svg, anchors


def _synapse() -> tuple[str, dict[str, tuple[float, float]]]:
    anchors = {
        "突触小体": _anchor(0.28, 0.50),
        "突触前膜": _anchor(0.405, 0.50),
        "突触小泡": _anchor(0.26, 0.37),
        "突触间隙": _anchor(0.46, 0.50),
        "突触后膜": _anchor(0.525, 0.50),
        "受体": _anchor(0.535, 0.35),
        "特异性受体": _anchor(0.535, 0.35),
    }
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{_W}" height="{_H}" viewBox="0 0 {_W} {_H}">
<rect width="{_W}" height="{_H}" fill="#fbf9ff"/>
<path d="M 18 72 Q 218 42 384 84 L 384 276 Q 210 322 18 292 Z" fill="#f0e6fb" stroke="#8b64b8" stroke-width="5"/>
<path d="M 384 84 Q 500 108 602 86 L 602 274 Q 500 300 384 276 Z" fill="#e8f1fb" stroke="#5c86b5" stroke-width="5"/>
<line x1="384" y1="84" x2="384" y2="276" stroke="#8b64b8" stroke-width="8"/>
<line x1="410" y1="86" x2="410" y2="278" stroke="#5c86b5" stroke-width="8"/>
<g fill="#c8a9e6" stroke="#7a5ab0" stroke-width="3">
  <circle cx="150" cy="132" r="14"/><circle cx="198" cy="176" r="13"/>
  <circle cx="158" cy="224" r="15"/><circle cx="242" cy="118" r="12"/>
  <circle cx="256" cy="212" r="12"/>
</g>
<g fill="#e58c8c" stroke="#b85454" stroke-width="3">
  <rect x="404" y="112" width="18" height="32" rx="8"/>
  <rect x="404" y="178" width="18" height="32" rx="8"/>
  <rect x="404" y="244" width="18" height="26" rx="8"/>
</g>
</svg>"""
    return svg, anchors


def _reflex_arc() -> tuple[str, dict[str, tuple[float, float]]]:
    anchors = {
        "感受器": _anchor(0.10, 0.50),
        "传入神经": _anchor(0.30, 0.27),
        "神经中枢": _anchor(0.50, 0.50),
        "传出神经": _anchor(0.70, 0.73),
        "效应器": _anchor(0.90, 0.50),
    }
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{_W}" height="{_H}" viewBox="0 0 {_W} {_H}">
<rect width="{_W}" height="{_H}" fill="#f9fbfd"/>
<path d="M 96 180 Q 180 60 310 180" fill="none" stroke="#4f86b8" stroke-width="9" stroke-linecap="round"/>
<path d="M 310 180 Q 440 300 524 180" fill="none" stroke="#4f86b8" stroke-width="9" stroke-linecap="round"/>
<circle cx="62" cy="180" r="28" fill="#f2c7a0" stroke="#b87a47" stroke-width="4"/>
<circle cx="310" cy="180" r="48" fill="#dceaf7" stroke="#4f86b8" stroke-width="5"/>
<circle cx="310" cy="180" r="20" fill="#9fbfdc"/>
<rect x="524" y="148" width="52" height="64" rx="14" fill="#f2c7a0" stroke="#b87a47" stroke-width="4"/>
<g fill="#4f86b8">
  <circle cx="150" cy="93" r="5"/><circle cx="190" cy="66" r="5"/><circle cx="238" cy="68" r="5"/>
  <circle cx="400" cy="268" r="5"/><circle cx="448" cy="292" r="5"/><circle cx="494" cy="264" r="5"/>
</g>
</svg>"""
    return svg, anchors


def _template_entry(builder: Any, keywords: tuple[str, ...]):
    svg, anchors = builder()
    return keywords, anchors, builder, svg


def _alveolus():
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="620" height="360" viewBox="0 0 620 360">
    <path d="M252 12 V55 C32 58 18 181 134 189 H486 C602 181 588 58 368 55 V12" fill="#d9f0fb" stroke="#3286a4" stroke-width="8"/>
    <rect x="50" y="201" width="520" height="115" rx="55" fill="#fde5dc" stroke="#b8674a" stroke-width="8"/>
    <g fill="#cb5547" stroke="#903a3a" stroke-width="3">
    <ellipse cx="141" cy="264" rx="47" ry="24"/><ellipse cx="306" cy="258" rx="47" ry="24"/><ellipse cx="464" cy="264" rx="47" ry="24"/></g></svg>"""
    return svg, {"肺泡":(.5,.30),"肺泡腔":(.5,.30),"肺泡壁":(.38,189/360),
                 "毛细血管壁":(.63,201/360),"红细胞":(306/620,258/360),"毛细血管":(.35,.7),"血浆":(.65,.72)}


def _gravity_filter():
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="620" height="360" viewBox="0 0 620 360">
    <path d="M132 270 H333 V329 H132Z" fill="#bde8ed"/>
    <path d="M117 197 H131 V331 H337 V197 H350" stroke="#22566d" stroke-width="6" stroke-linejoin="round" fill="none"/>
    <path d="M169 34 H475 L333 169 V238 L311 250 V169Z" fill="#d3eff8" fill-opacity=".65" stroke="#27617a" stroke-width="4"/>
    <path d="M195 53 L322 163 L449 53 Z" stroke="#956936" stroke-width="5" fill="#fff4dc"/>
    <path d="M272 118 Q312 98 372 118 L322 159Z" fill="#a36939"/>
    <circle cx="320" cy="259" r="5" fill="#3593ac"/></svg>"""
    return svg, {"漏斗":(416/620,90/360),"滤纸":(244/620,95/360),"滤渣":(322/620,127/360),
                 "烧杯":(131/620,240/360),"滤液":(220/620,295/360),"漏斗下端":(329/620,237/360)}


_PLANT_CELL = _template_entry(_plant_cell, ("植物细胞", "洋葱", "细胞壁", "液泡", "叶绿体", "质壁分离"))
_RED_CELL = _template_entry(_red_cell, ("红细胞",))
_ANIMAL_CELL = _template_entry(_animal_cell, ("动物细胞", "口腔上皮细胞", "细胞膜"))
_NEURON = _template_entry(_neuron, ("神经元", "神经纤维", "轴突", "树突", "髓鞘", "动作电位"))
_SYNAPSE = _template_entry(_synapse, ("突触", "突触小泡", "突触间隙", "神经递质"))
_REFLEX_ARC = _template_entry(_reflex_arc, ("反射弧", "感受器", "效应器", "神经中枢", "传入神经", "传出神经"))

_TEMPLATES: dict[str, tuple[tuple[str, ...], dict[str, tuple[float, float]], Any, str]] = {
    "alveolus": _template_entry(_alveolus, ("肺泡",)),
    "filter": _template_entry(_gravity_filter, ("过滤", "漏斗")),
    "plant_cell": _PLANT_CELL,
    "animal_cell": _ANIMAL_CELL,
    "red_cell": _RED_CELL,
    "neuron": _NEURON,
    "synapse": _SYNAPSE,
    "reflex_arc": _REFLEX_ARC,
}


def _norm_label(text: str) -> str:
    return re.sub(r"[\s（）()：:，,。.、\-—_]", "", str(text or "")).lower()


def _label_key(template: str, labels: list[str]) -> dict[int, tuple[float, float]]:
    """Map each block part index to a template anchor when all labels match.

    Template selection requires *every* label in the block to be one the
    schematic actually draws; a partial match would leave one pointer pointing
    at an unrelated blob, which is worse than the plain outline fallback.
    """
    if template not in _TEMPLATES:
        return {}
    _keywords, anchors, _builder, _svg = _TEMPLATES[template]
    normalized = {_norm_label(key): value for key, value in anchors.items()}
    out: dict[int, tuple[float, float]] = {}
    for index, label in enumerate(labels):
        point = normalized.get(_norm_label(label))
        if point is None:
            return {}
        out[index] = point
    return out


def pick_template(prompt: str, labels: list[str]) -> str | None:
    """Choose a schematic only when the prompt and *all* labels agree."""
    text = _norm_label(prompt)
    if not labels:
        return None
    if "红细胞" in text and "肺泡" not in text:
        if (any(term in text for term in ("未成熟", "非哺乳", "蛙", "鸟", "鸡", "鱼", "细胞核"))
                or not any(term in text for term in ("人体", "人的", "人类", "哺乳", "人红细胞"))):
            return None
        return "red_cell" if _label_key("red_cell", labels) else None
    best: tuple[int, str] | None = None
    for name, (keywords, _anchors, _builder, _svg) in _TEMPLATES.items():
        if name == "filter" and ("过滤" not in text or any(w in text for w in ("抽滤","分液","长颈","布氏","真空","加压","热过滤"))):
            continue
        if name == "alveolus" and any(w in text for w in ("病变","肺炎","水肿","肺气肿")):
            continue
        if name == "red_cell" or not _label_key(name, labels):
            continue
        hits = sum(1 for word in keywords if _norm_label(word) in text)
        if hits <= 0:
            continue
        # Specific templates (synapse/neuron) outrank generic cell terms.
        score = hits * 10 + (5 if name in {"synapse", "neuron", "reflex_arc"} else 0)
        if best is None or score > best[0]:
            best = (score, name)
    return best[1] if best else None


def build_schematic_uri(
    block: dict[str, Any], template: str
) -> tuple[str, int, int, dict[int, tuple[float, float]]] | None:
    """Render the schematic and return ``(data_uri, iw, ih, anchor_overrides)``."""
    entry = _TEMPLATES.get(template)
    if entry is None:
        return None
    _keywords, _anchors, _builder, base_svg = entry
    parts = [part for part in (block.get("parts") or []) if isinstance(part, dict)]
    labels = [str(part.get("label") or "") for part in parts]
    anchors = _label_key(template, labels)
    if not anchors:
        return None
    body = block.get("body") if isinstance(block.get("body"), dict) else {}
    iw = int(round(float(body.get("w") or _W)))
    ih = int(round(float(body.get("h") or _H)))
    if iw <= 0 or ih <= 0:
        iw, ih = _W, _H
    svg = base_svg
    # Re-scale the 620×360 design box to the block's actual body rectangle.
    if (iw, ih) != (_W, _H):
        svg = svg.replace(
            f'width="{_W}" height="{_H}" viewBox="0 0 {_W} {_H}"',
            f'width="{iw}" height="{ih}" viewBox="0 0 {_W} {_H}" preserveAspectRatio="none"',
            1,
        )
    uri = "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return uri, iw, ih, anchors


def apply_biology_schematic(block: dict[str, Any]) -> tuple[str, int, int] | None:
    """Fill a ``labeled`` block with a deterministic schematic when one fits.

    Rewrites matched ``parts[].at`` to the diagram's own anchor coordinates so
    the player's vector labels point at the drawn structure. Returns
    ``(data_uri, pixel_width, pixel_height)`` or ``None`` when no template fits.
    """
    base = block.get("base") if isinstance(block.get("base"), dict) else {}
    prompt = str(base.get("prompt") or block.get("prompt") or "")
    parts = [part for part in (block.get("parts") or []) if isinstance(part, dict)]
    labels = [str(part.get("label") or "") for part in parts]
    template = pick_template(prompt, labels)
    if template is None:
        return None
    built = build_schematic_uri(block, template)
    if built is None:
        return None
    uri, iw, ih, anchors = built
    body = block.get("body") if isinstance(block.get("body"), dict) else {}
    bx, by = float(body.get("x") or 0), float(body.get("y") or 0)
    bw, bh = float(body.get("w") or _W), float(body.get("h") or _H)
    for index, (fx, fy) in anchors.items():
        if 0 <= index < len(parts):
            parts[index]["at"] = [
                round(bx + fx * bw, 1),
                round(by + fy * bh, 1),
            ]
    return uri, iw, ih


__all__ = [
    "apply_biology_schematic",
    "build_schematic_uri",
    "pick_template",
]
