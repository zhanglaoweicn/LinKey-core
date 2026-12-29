"""Visual QA for generated lesson illustrations.

Two checks live here, both fail-open when no vision model or provider is
reachable (a missing QA model must not lose a working illustration):

* ``assess_generated_image`` — is the picture itself usable (not blank, not a
  different subject, required structures present, no baked text/watermark)?
* ``assess_labeled_alignment`` — for a ``labeled`` block with a generated base
  picture, does every numbered pointer actually land on the structure its
  vector label names? The base picture is annotated with numbered red rings by
  ``annotate_labeled_image`` and the vision model checks each ring in one call.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

TIMEOUT_S = 30.0
_RESULT_RE = re.compile(r"\{.*\}", re.DOTALL)

PROMPT = """你是 K12 教材插图质检员。根据下面的绘制要求，检查这张生成图片是否适合放进课件。
只输出一个 JSON 对象，不要输出其他内容：
{{"ok": true, "reason": "简短理由", "missing": [], "wrong": []}}
判定为不通过（ok=false）的情况：
- 图片空白、纯色、严重模糊/损坏，或主体与要求明显无关；
- 出现大面积乱码文字、错误标注、水印、拼贴/多格漫画式无关内容；
- 结构与要求明显矛盾（例如要求细胞却画成风景）；
- 必须画出的结构缺失，或明显画错（逐项列在 `missing` / `wrong` 中）。
不要因为风格朴素、扁平或没有装饰而拒绝；标注由播放器用矢量文字叠加，图片中出现少量不可避免的纹理不算错误。
{required_block}绘制要求：{prompt}
"""

ALIGN_PROMPT = """你是 K12 课件结构图质检员。这张底图上用红色圆圈和编号标出了若干个标注点（图片本身不含文字，结构名称由播放器另行叠加）。请逐个核对每个编号圆圈的位置是否真的落在对应名称的结构上：
{items}
判定规则：
- 只有红圈明显落在错误结构上，或该结构根本不存在时，才把该项判为 ok=false；
- 位置只是略有偏差但仍在同一结构内，算通过；
- 不能确认时判为不通过，在 seen 中说明原因。每个编号恰好返回一项，逐字保留名称，不得省略或重复。
只输出一个 JSON 对象：
{{"ok": true, "labels": [{{"index": 1, "label": "细胞壁", "ok": true, "seen": "红圈内看到的结构"}}], "reason": "简短理由"}}
结构图要求：{prompt}
"""


def _vision_kwargs(data: bytes, mime: str, filename: str) -> dict[str, Any]:
    return {
        "image_data": base64.b64encode(data).decode("ascii"),
        "image_mime_type": mime or "image/png",
        "image_filename": filename,
    }


async def _ask_vision(
    prompt_text: str,
    data: bytes,
    mime: str,
    filename: str,
    *,
    complete: Any,
    timeout: float,
) -> tuple[str | None, str]:
    """Call the injected ``complete`` or the configured vision model.

    Returns ``(reply, status)``; ``reply`` is ``None`` when QA is unavailable and
    ``status`` explains why (callers treat that as fail-open).
    """
    kwargs = _vision_kwargs(data, mime, filename)
    cfg = None
    if complete is None:
        try:
            from deeptutor.agents.video_lesson.question_figure import vision_llm_config
            from deeptutor.services.llm.factory import complete as llm_complete

            cfg = vision_llm_config(None)
            if cfg is None:
                return None, "no_vision_model"
            complete = llm_complete
        except Exception:  # noqa: BLE001
            return None, "qa_unavailable"
    if cfg is not None:
        kwargs.update(
            model=getattr(cfg, "model", None),
            api_key=getattr(cfg, "api_key", None),
            base_url=getattr(cfg, "base_url", None),
            api_version=getattr(cfg, "api_version", None),
            binding=getattr(cfg, "binding", None),
        )
    # 通用 LLM 默认发送 4096，但 glm-4v-flash 等视觉模型上限只有 1024，
    # 超限会 400 后被 fail-open 当成通过——质检就形同虚设。质检只回一小段
    # JSON，按模型声明的上限（或 1024）发请求即可。
    limit = getattr(cfg, "max_output_tokens", None) if cfg is not None else None
    try:
        limit_int = int(limit) if limit is not None else 1024
    except (TypeError, ValueError):
        limit_int = 1024
    kwargs["max_tokens"] = max(64, min(limit_int, 1024))
    try:
        reply = await asyncio.wait_for(complete(prompt_text, **kwargs), timeout)
    except asyncio.TimeoutError:
        logger.info("illustration visual QA timed out")
        return None, "qa_timeout"
    except Exception as error:  # noqa: BLE001 — fail-open
        logger.info("illustration visual QA failed: %s", type(error).__name__)
        return None, "qa_error"
    return str(reply or ""), ""


def _parse_json_reply(reply: str) -> dict[str, Any] | None:
    match = _RESULT_RE.search(str(reply or ""))
    if not match:
        return None
    try:
        payload = json.loads(match.group(0))
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def _string_list(value: Any, limit: int = 8) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if text and text not in out:
            out.append(text[:80])
        if len(out) >= limit:
            break
    return out


async def assess_generated_image(
    data: bytes,
    mime: str,
    prompt: str,
    *,
    required: list[str] | None = None,
    complete: Any = None,
    timeout: float = TIMEOUT_S,
) -> tuple[bool, str]:
    """Return (passed, reason). Unavailable QA fails open as (True, "unavailable")."""
    if not data:
        return False, "empty image"
    required_list = _string_list(required or [])
    required_block = (
        f"本图必须画出的结构：{'、'.join(required_list)}。逐项检查，缺少或画错任何一项都要 ok=false，"
        "并把缺失项写入 missing、画错项写入 wrong。\n"
        if required_list
        else ""
    )
    reply, status = await _ask_vision(
        PROMPT.format(
            prompt=str(prompt or "")[:600],
            required_block=required_block,
        ),
        data,
        mime or "image/png",
        "illustration.png",
        complete=complete,
        timeout=timeout,
    )
    if reply is None:
        return True, status
    payload = _parse_json_reply(reply)
    if payload is None:
        return True, "qa_unparsed"
    missing = _string_list(payload.get("missing"))
    wrong = _string_list(payload.get("wrong"))
    if payload.get("ok") is False or missing or wrong:
        reason = str(payload.get("reason") or "visual QA rejected image").strip()
        details: list[str] = []
        if missing:
            details.append("缺失：" + "、".join(missing))
        if wrong:
            details.append("画错：" + "、".join(wrong))
        if details:
            reason = f"{reason}（{'；'.join(details)}）" if reason else "；".join(details)
        return False, reason[:300]
    if payload.get("ok") is not True:
        return False, "qa_unparsed"
    return True, str(payload.get("reason") or "ok")[:120]


# ───────────────────────────────────────── labeled pointer alignment ──────────


def label_anchor_points(
    block: dict[str, Any], iw: float, ih: float
) -> list[tuple[float, float]]:
    """Map each label anchor to base-image pixel coordinates.

    Mirrors ``figures.tsx``: the normalized part point (``at`` inside ``body``)
    maps to the same relative position on the fitted picture, so pixel =
    ratio × image dimensions. Invalid/missing points are skipped.
    """
    if iw <= 0 or ih <= 0:
        return []
    body = block.get("body") if isinstance(block.get("body"), dict) else {}
    bx = float(body.get("x") or 0)
    by = float(body.get("y") or 0)
    bw = float(body.get("w") or 0)
    bh = float(body.get("h") or 0)
    if bw <= 0 or bh <= 0:
        return []
    out: list[tuple[float, float]] = []
    for part in block.get("parts") or []:
        if not isinstance(part, dict):
            continue
        at = part.get("at")
        if not isinstance(at, (list, tuple)) or len(at) != 2:
            continue
        try:
            ax, ay = float(at[0]), float(at[1])
        except (TypeError, ValueError):
            continue
        u = max(0.0, min(1.0, (ax - bx) / bw))
        v = max(0.0, min(1.0, (ay - by) / bh))
        out.append((u * iw, v * ih))
    return out


def _load_font(size: int):
    try:
        from PIL import ImageFont

        for name in ("arial.ttf", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf"):
            try:
                return ImageFont.truetype(name, size)
            except Exception:  # noqa: BLE001
                continue
        return ImageFont.load_default()
    except Exception:  # noqa: BLE001
        return None


def annotate_labeled_image(
    data: bytes, block: dict[str, Any]
) -> tuple[bytes, list[dict[str, Any]]] | None:
    """Draw numbered red rings at every label anchor and return annotated JPEG.

    Returns ``(jpeg_bytes, annotations)`` where each annotation is
    ``{"index", "label", "px", "py"}``. Returns ``None`` when the image cannot be
    opened (callers then fail open).
    """
    try:
        from PIL import Image, ImageDraw

        img = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:  # noqa: BLE001 — missing Pillow / undecodable image
        return None
    iw, ih = img.size
    points = label_anchor_points(block, iw, ih)
    parts = [
        part
        for part in (block.get("parts") or [])
        if isinstance(part, dict) and isinstance(part.get("at"), (list, tuple)) and len(part["at"]) == 2
    ]
    if not points or len(points) != len(parts):
        return None
    annotations: list[dict[str, Any]] = []
    for index, (part, (px, py)) in enumerate(zip(parts, points), start=1):
        label = str(part.get("label") or "").strip()
        if not label:
            continue
        annotations.append({"index": index, "label": label, "px": round(px, 1), "py": round(py, 1)})
    if not annotations:
        return None
    draw = ImageDraw.Draw(img)
    radius = max(18, int(min(iw, ih) * 0.045))
    font = _load_font(max(16, int(radius * 0.75)))
    for item in annotations:
        cx, cy = int(round(item["px"])), int(round(item["py"]))
        draw.ellipse(
            [cx - radius - 4, cy - radius - 4, cx + radius + 4, cy + radius + 4],
            outline=(255, 255, 255),
            width=max(4, radius // 5),
        )
        draw.ellipse(
            [cx - radius, cy - radius, cx + radius, cy + radius],
            outline=(220, 38, 38),
            width=max(3, radius // 7),
        )
        # A filled centre dot makes the exact target unambiguous inside the ring.
        dot = max(4, radius // 5)
        draw.ellipse([cx - dot, cy - dot, cx + dot, cy + dot], fill=(220, 38, 38))
        badge = str(item["index"])
        box = draw.textbbox((0, 0), badge, font=font) if font else (0, 0, 8, 12)
        tw, th = box[2] - box[0], box[3] - box[1]
        bx0, by0 = cx - radius - 10, cy - radius - th - 16
        draw.rectangle(
            [bx0, by0, bx0 + tw + 10, by0 + th + 10],
            fill=(220, 38, 38),
        )
        if font:
            draw.text((bx0 + 5 - box[0], by0 + 5 - box[1]), badge, fill=(255, 255, 255), font=font)
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=88)
    return out.getvalue(), annotations


async def assess_labeled_alignment(
    data: bytes,
    mime: str,
    block: dict[str, Any],
    *,
    complete: Any = None,
    timeout: float = TIMEOUT_S,
) -> tuple[bool, str]:
    """Check every numbered pointer in a labeled base picture against its label.

    Fail-open on missing vision model / undecodable image / unparsed reply, so
    the only rejection is a clear mismatch reported by the vision model.
    """
    parts = [part for part in (block.get("parts") or []) if isinstance(part, dict)]
    if not parts:
        return True, "no_labels"
    annotated = annotate_labeled_image(data, block)
    if annotated is None:
        return True, "image_unavailable"
    annotated_bytes, annotations = annotated
    if not annotations:
        return True, "no_labels"
    items = "\n".join(
        f"{item['index']}. {item['label']}" for item in annotations
    )
    base_prompt = ""
    base = block.get("base") if isinstance(block.get("base"), dict) else {}
    base_prompt = str(base.get("prompt") or "")[:300]
    reply, status = await _ask_vision(
        ALIGN_PROMPT.format(items=items, prompt=base_prompt),
        annotated_bytes,
        "image/jpeg",
        "labeled-pointers.jpg",
        complete=complete,
        timeout=timeout,
    )
    if reply is None:
        return True, status
    payload = _parse_json_reply(reply)
    if payload is None:
        return True, "alignment_unparsed"
    mismatches: list[str] = []
    labels = payload.get("labels")
    if isinstance(labels, list):
        for item in labels:
            if not isinstance(item, dict):
                continue
            if item.get("ok") is False:
                name = str(item.get("label") or item.get("index") or "?").strip()
                seen = str(item.get("seen") or item.get("reason") or "指向不正确").strip()
                mismatches.append(f"「{name}」→ {seen}")
    if mismatches:
        return False, ("标注位置与结构不符：" + "；".join(mismatches[:4]))[:260]
    if payload.get("ok") is False:
        return False, str(payload.get("reason") or "pointer alignment rejected")[:220]
    # A positive verdict must account for every pointer, including its name.
    expected = {item["index"]: item["label"] for item in annotations}
    if (payload.get("ok") is not True or not isinstance(labels, list)
            or len(expected) != len(parts) or len(labels) != len(expected)):
        return False, "alignment_incomplete"
    for item in labels:
        if (not isinstance(item, dict) or type(item.get("index")) is not int
                or item["index"] not in expected or item.get("ok") is not True
                or item.get("label") != expected.pop(item["index"])):
            return False, "alignment_incomplete"
    return True, str(payload.get("reason") or "aligned")[:120]


__all__ = [
    "annotate_labeled_image",
    "assess_generated_image",
    "assess_labeled_alignment",
    "label_anchor_points",
]
