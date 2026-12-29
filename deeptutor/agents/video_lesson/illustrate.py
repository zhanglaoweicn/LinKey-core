"""Turn `illustration` blocks into real image bytes, before the bundle is built.

The spec carries the *request* (`prompt` + `labels`); the bytes come from the image
service at render time. This module is the seam between the two, and it exists as a
separate step for three reasons:

* the renderer must never see a URL it did not receive from us — `lesson_spec`
  already strips any `src` the model wrote, and this is the only writer;
* a lesson may be re-laid-out several times inside one job, and an image costs
  roughly a minute and real money, so a prompt is generated once per job and the
  bytes are reused;
* a failure has to be *removable*. A block whose picture never arrived becomes an
  empty hole in a 1080p frame; removing it lets the stack close up. A skeleton box
  or a "图片加载失败" caption would teach the learner that something is broken.

Bytes travel as a `data:` URI rather than a file path: the player is a single bundle
served from a temp directory, and `layout_check`'s probe waits on `window load`, so an
inline image is decoded before the first frame is sampled. A path would add a second
failure mode (404 in whichever host renders the lesson) for no gain.
"""

from __future__ import annotations

from .diagnostics import diag as _diag

import asyncio
import base64
import hashlib
import json
import logging
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)

Generate = Callable[..., Awaitable[list[tuple[bytes, str | None]]]]

IMAGE_SIZE = "1792x1024"
"""Wide on purpose: the content column is 1680px and the stack only has ~580px of
height above the caption band. A square image in a 1680x500 box is contained down to
500px wide, i.e. a quarter of the width it could use; 16:9 reaches ~889px. Art with
its own labels needs that width — the drawn text shrinks with the picture."""

SIZE_FALLBACK = "1024x1024"
"""Square for catalogues that refuse a non-square size. Only tried after the wide
request fails, so the normal path stays one call."""

TIMEOUT_S = 90.0


def _sniff(data: bytes) -> str:
    """Read the media type off the bytes.

    An adapter may report nothing, or report the type it *asked* for rather than the
    one it got; a wrong `data:` type makes the browser refuse to decode an otherwise
    valid image. Magic bytes win, the adapter's claim is the fallback.
    """
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return ""


#: JPEG SOFn markers (0xC0-0xCF minus DHT/JPG/DAC), the frames that carry the size.
_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def _dims(data: bytes) -> tuple[int, int] | None:
    """Read the pixel size off the bytes, or ``None`` when the header is odd.

    A base picture is fitted into a box, and the label anchors are fractions of the
    *picture* — so the renderer has to know where the picture actually sits inside
    the box. Without the real size it would assume 16:9; a square fallback image
    would then be stretched into a wide rect and every pointer would drift. Reads
    the header only: nothing is decoded, and an unparseable image is simply fitted
    with the 16:9 assumption downstream.
    """
    if data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR" and len(data) >= 24:
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        return (width, height) if width and height else None
    if data.startswith(b"\xff\xd8"):
        offset = 2
        while offset + 9 < len(data):
            if data[offset] != 0xFF:
                offset += 1
                continue
            marker = data[offset + 1]
            if marker == 0xFF:
                offset += 1
                continue
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7 or marker == 0x01:
                offset += 2
                continue
            length = int.from_bytes(data[offset + 2 : offset + 4], "big")
            if length < 2:
                return None
            if marker in _SOF:
                height = int.from_bytes(data[offset + 5 : offset + 7], "big")
                width = int.from_bytes(data[offset + 7 : offset + 9], "big")
                return (width, height) if width and height else None
            offset += 2 + length
    return None


def _dims_of(uri: str) -> tuple[int, int] | None:
    """Read the size back off a data URI.

    The cache only keeps the URI, and a cached picture is never decoded again — so
    the size has to be recoverable from the string itself, or a retry would fit the
    picture differently from the first attempt. Decode a small prefix first (PNG
    header is 24 bytes); providers such as Seedream may put a ~64 KB APP metadata
    segment before the JPEG SOF, so grow the decoded window until the header is
    found or the payload is exhausted.
    """
    _, _, payload = uri.partition(",")
    if not payload:
        return None
    total = len(payload)
    seen = 0
    for limit in (8192, 65536, total):
        size = min(limit, total)
        if size <= seen:
            continue
        seen = size
        chunk = payload[:size]
        chunk = chunk[: len(chunk) - len(chunk) % 4]
        try:
            dims = _dims(base64.b64decode(chunk))
        except Exception:  # noqa: BLE001 — 读不出尺寸不该影响出片
            dims = None
        if dims:
            return dims
    return None


def _prompt_for(prompt: str, labels: list[str], language: str) -> str:
    """Wrap the model's subject with the studio rules the picture has to obey.

    Labels are asked for as leader-line callouts rather than as free text: a model
    that is told to "label these structures" is far more reliable than one that is
    asked to render a scene and hope the Chinese comes out right.
    """
    if str(language).startswith("zh"):
        base = f"{prompt}。白色背景，扁平矢量，教科书风格"
        if labels:
            return (
                f"{base}。用中文标注这些结构：{'、'.join(labels)}；"
                "每个标注用细引线指向对应结构，标在图形外侧；除这些标注外不要出现其它文字。"
            )
        return f"{base}。不要出现任何文字或标注。"
    base = f"{prompt}. White background, flat vector, textbook style"
    if labels:
        return (
            f"{base}. Label these structures in English: {', '.join(labels)}; "
            "each label uses a thin leader line pointing at the structure, placed "
            "outside the drawing; no other text."
        )
    return f"{base}. Do not include any text or labels."


#: 九宫格方位 → 给画图模型看的说法。顺序与 `lesson_spec.LABEL_WHERE` 一致。
_WHERE_WORDS: dict[str, tuple[str, str]] = {
    "lefttop": ("左上", "the upper-left"),
    "midtop": ("上方中间", "the top middle"),
    "righttop": ("右上", "the upper-right"),
    "leftmid": ("左侧中部", "the middle left"),
    "center": ("正中", "the centre"),
    "rightmid": ("右侧中部", "the middle right"),
    "leftbottom": ("左下", "the lower-left"),
    "midbottom": ("下方中间", "the bottom middle"),
    "rightbottom": ("右下", "the lower-right"),
}


def _structure_prompt(prompt: str, placements: list[tuple[str, str]], language: str) -> str:
    """Build the base-picture prompt for a labelled structure.

    Two differences from `_prompt_for`, both deliberate:

    * **no text in the picture.** The words are drawn by the renderer as vector
      text, so any characters baked into the art would be a second, misspelled
      copy of the same label — and the copy that shrinks with the picture.
    * **composition is spelled out.** Each label's 9-grid cell becomes an
      instruction ("put the nucleus in the upper-left"), which is the same cell
      the leader line will point at. That is what makes the pointer trustworthy:
      picture and pointer are two renderings of one sentence, not two guesses.
    """
    zh = str(language).startswith("zh")
    base = f"{prompt}。白色背景，扁平矢量，教科书风格" if zh else f"{prompt}. White background, flat vector, textbook style."
    if not placements:
        return (
            f"{base}。不要出现任何文字或标注。"
            if zh
            else f"{base} Do not include any text or labels."
        )
    if zh:
        parts = "；".join(
            f"把「{label}」画在画面{_WHERE_WORDS.get(where, _WHERE_WORDS['center'])[0]}区域"
            for label, where in placements
        )
        return (
            f"{base}。构图：{parts}。只画结构本身，不要出现任何文字、字母、数字、标注或箭头。"
        )
    parts = ", ".join(
        f'"{label}" in {_WHERE_WORDS.get(where, _WHERE_WORDS["center"])[1]} of the frame'
        for label, where in placements
    )
    return (
        f"{base} Composition: place {parts}. Draw the structure itself only — "
        "no text, letters, numbers, labels or arrows."
    )


def _key(text: str, language: str) -> str:
    return hashlib.sha256(f"{language}|{text}".encode("utf-8")).hexdigest()


def _blocks_of(spec: Any):
    """Yield ``(kind, scene_index, blocks, block)`` for every block wanting a picture."""
    for index, scene in enumerate(spec.get("scenes") or []):
        blocks = scene.get("blocks") if isinstance(scene, dict) else None
        if not isinstance(blocks, list):
            continue
        for block in blocks:
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "illustration":
                yield "illustration", index, blocks, block
            elif kind == "labeled" and isinstance(block.get("base"), dict) and str(block["base"].get("prompt") or "").strip():
                yield "labeled", index, blocks, block


def has_picture_requests(spec: Any) -> bool:
    """True when the spec contains any image request that fill_illustrations handles."""
    if not isinstance(spec, dict):
        return False
    for _kind, _index, _blocks, block in _blocks_of(spec):
        prompt, _labels, _placements = _request(block)
        if prompt:
            return True
    return False


def _request(block: dict[str, Any]) -> tuple[str, list[str], list[tuple[str, str]]]:
    """Read a block's drawing request: subject, label list, and grid placements."""
    if block.get("type") == "labeled":
        base = block.get("base") if isinstance(block.get("base"), dict) else {}
        prompt = str(base.get("prompt") or "").strip()
        placements = [
            (str(part.get("label") or ""), str(part.get("where") or "center"))
            for part in block.get("parts") or []
            if isinstance(part, dict) and str(part.get("label") or "").strip()
        ]
        return prompt, [label for label, _where in placements], placements
    prompt = str(block.get("prompt") or "").strip()
    labels = [str(label) for label in (block.get("labels") or []) if str(label).strip()]
    return prompt, labels, []


def _studio_rules(prompt: str, labels: list[str], language: str) -> str:
    if not str(language).startswith("zh"):
        return ""
    topic = prompt + " " + " ".join(labels)
    if "肺泡" in topic:
        return "。只画一个肺泡和紧邻的毛细血管剖面，区分肺泡腔与血管腔，红细胞限于血管内，不绘制气体箭头或文字。"
    if any(term in topic for term in ("河曲", "曲流", "河弯", "凹岸", "凸岸")):
        return "。俯视同一处典型曲流，河道连续，凹岸在外侧，凸岸在内侧，内侧沙洲和外侧侵蚀岸清楚分离，不画文字、箭头或地图边界。"
    if "过滤" in topic and "漏斗" in topic:
        return "。普通重力过滤装置侧视，滤纸贴合漏斗内壁，滤纸边缘低于漏斗口，漏斗下端紧贴接收烧杯内壁，不能穿过杯壁。不画文字或刻度。"
    if any(term in topic for term in ("细胞", "组织切片", "器官", "叶绿体", "叶片", "花蕊", "心脏")):
        return "。生物结构图保持同一观察方向，完整保留外轮廓与内部层次；区分相邻薄膜，避免装饰纹理遮挡边界，不混入其他物种的特有结构。"
    if any(term in topic for term in ("地貌", "地层", "河流", "山脉", "冰川", "流域", "海陆", "降水")):
        return "。地理示意保持同一视角和高低关系，地表与剖面分界清楚。不要虚构行政边界、比例尺、经纬度或观测数值。"
    if any(term in topic for term in ("试管", "烧杯", "化学实验", "集气瓶", "导管", "量筒", "玻璃仪器")):
        return "。化学仪器保持玻璃内外轮廓和液面可辨，连接处清楚，不能让管路穿过玻璃壁。不要绘制化学式、读数或刻度数字。"
    return ""


def _text_for(block: dict[str, Any], language: str) -> str:
    prompt, labels, placements = _request(block)
    rules = _studio_rules(prompt, labels, language)
    if block.get("type") == "labeled":
        return _structure_prompt(prompt, placements, language) + rules
    return _prompt_for(prompt, labels, language) + rules


def _picture_key(block, language):
    text = _text_for(block, language)
    if block.get("type") == "labeled":
        # A reviewed pointer layout cannot endorse a different set of anchors.
        text += json.dumps([block.get("body"), [part.get("at") for part in
                            block.get("parts") or [] if isinstance(part, dict)]], sort_keys=True)
    return _key(text, language)


async def fill_illustrations(
    spec: Any,
    *,
    language: str = "zh",
    cache: dict[str, str] | None = None,
    max_requests: int | None = None,
    require_review: bool = False,
    generate: Generate | None = None,
    validate: Callable[[bytes, str, str], Awaitable[tuple[bool, str]]] | None = None,
    validate_alignment: Callable[[bytes, str, dict], Awaitable[tuple[bool, str]]] | None = None,
    timeout: float = TIMEOUT_S,
) -> list[dict[str, str]]:
    """Fill every picture request in `spec` in place; return diagnostics.

    Two kinds of request share one step because they share one cost model: an
    `illustration` block (a picture on its own) and a `labeled` block with a
    `base` (a picture with leader lines on top). Both pay per image, both are
    cached per prompt, and both have to survive a re-layout without paying twice.

    `cache` is shared across attempts of one job so a re-layout never pays for the
    same picture twice. A failed key is cached as an empty string, so a retry does
    not hammer a provider that already said no.
    """
    if not isinstance(spec, dict):
        return []
    using_default_provider = generate is None
    native_review = using_default_provider and validate is None
    native_alignment = using_default_provider and validate_alignment is None
    if generate is None:
        from deeptutor.services.imagegen import generate_image as generate
    if validate is None and using_default_provider:
        from deeptutor.agents.video_lesson.image_qa import assess_generated_image as validate
    if validate_alignment is None and using_default_provider:
        from deeptutor.agents.video_lesson.image_qa import (
            assess_labeled_alignment as validate_alignment,
        )

    cache = {} if cache is None else cache
    jobs: dict[str, str] = {}
    labeled_by_key: dict[str, list[dict]] = {}
    for kind, _index, _blocks, block in _blocks_of(spec):
        text = _text_for(block, language)
        prompt, _labels, _placements = _request(block)
        if not prompt:
            continue
        key = _picture_key(block, language)
        jobs.setdefault(key, text)
        if kind == "labeled":
            labeled_by_key.setdefault(key, []).append(block)

    pending = [key for key in jobs if key not in cache]
    unreviewable = set()
    if pending and ((native_review and require_review) or
                    (native_alignment and any(k in labeled_by_key for k in pending))):
        try:
            from .question_figure import vision_llm_config
            has_vision = vision_llm_config(None) is not None
        except Exception:
            has_vision = False
        if not has_vision:
            unreviewable = set(pending) if require_review and native_review else set(pending).intersection(labeled_by_key)
            pending = [k for k in pending if k not in unreviewable]
    blocked = set()
    if max_requests is not None:
        remaining = max(0, max_requests - len(cache))
        blocked = set(pending[remaining:])
        pending = pending[:remaining]
    sizes = (IMAGE_SIZE, SIZE_FALLBACK) if max_requests is None else (IMAGE_SIZE,)
    if pending and using_default_provider:
        try:
            from deeptutor.services.config.provider_runtime import resolve_imagegen_runtime_config
            config = resolve_imagegen_runtime_config()
            if config.provider_name == "volcengine" and "seedream" in config.model.lower():
                # Respect the selected model's size (or provider default). Don't
                # retry the same billable request at an unrelated DALL-E size.
                sizes = (config.size or None,)
        except Exception:
            pass

    async def one(key: str) -> tuple[str, str, str]:
        text = jobs[key]
        last = "generation failed"
        # 先要宽图，被拒再退方形。两次都失败才算这张图没成——尺寸不兼容是
        # provider 的常态，不该让整张图因此消失。
        for size in sizes:
            try:
                images = await asyncio.wait_for(generate(text, size=size), timeout)
                if not images:
                    return key, "", "provider returned no image"
                data, ctype = images[0]
                if not data:
                    return key, "", "provider returned empty bytes"
                mime = _sniff(data) or str(ctype or "").strip().lower() or "image/png"
                if validate is not None:
                    try:
                        if native_review and labeled_by_key.get(key):
                            required = _request(labeled_by_key[key][0])[1]
                            checked = validate(data, mime, text, required=required)
                        else:
                            checked = validate(data, mime, text)
                        if hasattr(checked, "__await__"):
                            checked = await checked
                        passed, reason = checked
                    except Exception as error:  # noqa: BLE001 — QA 失败开放
                        passed, reason = True, f"qa_error: {error}"[:160]
                    if (require_review or labeled_by_key.get(key)) and (str(reason).startswith("qa_")
                                                    or reason in ("no_vision_model", "unavailable")):
                        return key, "", "结构图未能通过视觉核验，改用内置示意图或轮廓"
                    if not passed:
                        last = f"visual QA rejected image: {reason}"[:200]
                        # Fixed correction only; never relay arbitrary reviewer text.
                        text = jobs[key] + ("。重画时突出单一主体，保持全部关键结构完整，去掉装饰和多余文字。"
                                            if language.startswith("zh") else
                                            " Redraw one complete subject without clutter or extra lettering.")
                        logger.warning("illustration visual QA rejected (%s)", key[:12])
                        continue
                if validate_alignment is not None and labeled_by_key.get(key):
                    alignment_failed = ""
                    for labeled_block in labeled_by_key.get(key, [])[:1]:
                        try:
                            checked = validate_alignment(data, mime, labeled_block)
                            if hasattr(checked, "__await__"):
                                checked = await checked
                            aligned, align_reason = checked
                        except Exception as error:  # noqa: BLE001 — QA 失败开放
                            aligned, align_reason = True, f"alignment_error: {error}"[:160]
                        if (str(align_reason).startswith(("alignment_error", "qa_"))
                                or align_reason in ("no_vision_model", "alignment_unparsed", "alignment_incomplete",
                                                    "image_unavailable", "no_labels", "unavailable")):
                            return key, "", "结构图引线无法核验，改用内置示意图或轮廓"
                        if not aligned:
                            alignment_failed = str(align_reason or "pointer mismatch")
                            break
                    if alignment_failed:
                        last = f"label alignment rejected image: {alignment_failed}"[:220]
                        text = jobs[key] + ("。按指定方位重新构图，各部位中心落在各自指定区域，边界分离，禁止文字和引线。"
                                            if language.startswith("zh") else
                                            " Recenter each part in its assigned cell. Separate outlines. No text or arrows.")
                        logger.warning("illustration label alignment rejected (%s)", key[:12])
                        continue
                uri = f"data:{mime};base64," + base64.b64encode(data).decode("ascii")
                return key, uri, ""
            except asyncio.TimeoutError:
                return key, "", f"timed out after {timeout:.0f}s at {size}"
            except Exception as error:  # noqa: BLE001 — 插图失败不能挡出片
                last = f"{type(error).__name__}: {error}"[:200]
                logger.info("illustration size %s refused: %s", size, type(error).__name__)
        return key, "", last

    if pending:
        for key, uri, reason in await asyncio.gather(*(one(key) for key in pending)):
            cache[key] = uri
            if not uri:
                # 只记在日志里：诊断要带上是哪张图，而不只是"失败了"。
                logger.warning("illustration failed (%s)", key[:12])

    diagnostics: list[dict[str, str]] = []
    # 反向遍历：删除块会让后面的下标失效，但这里删的是"当前块"，
    # 用 list 副本上的 block 身份匹配，避免下标错位。
    for scene_index, scene in enumerate(spec.get("scenes") or []):
        blocks = scene.get("blocks") if isinstance(scene, dict) else None
        if not isinstance(blocks, list):
            continue
        for block_index in range(len(blocks) - 1, -1, -1):
            block = blocks[block_index]
            if not isinstance(block, dict) or block.get("type") not in {"illustration", "labeled"}:
                continue
            if block.get("type") == "labeled" and not isinstance(block.get("base"), dict):
                continue
            prompt, _labels, _placements = _request(block)
            if not prompt:
                continue
            key = _picture_key(block, language)
            uri = cache.get(key, "")
            path = f"scenes[{scene_index}].blocks[{block_index}]"
            if key in unreviewable:
                diagnostics.append(_diag("info", "image-review-unavailable", path,
                    "未配置可用的视觉核验模型，跳过本次插图生成。" if language.startswith("zh") else "Skipped image generation: no vision reviewer available."))
            if key in blocked:
                diagnostics.append(_diag("info", "image-budget-exhausted", path,
                    "本节图片请求额度已用完，跳过额外生成。" if language.startswith("zh") else "Lesson image request limit reached."))
            if uri:
                if block["type"] == "labeled":
                    block["base"].pop("failed", None)
                    block["base"]["src"] = uri
                    dims = _dims_of(uri)
                    if dims:
                        # 底图尺寸交给渲染器：它要把底图按比例装进画布，
                        # 再把标注点的相对位置映射到装好之后的那块矩形上。
                        block["base"]["w"], block["base"]["h"] = dims
                    diagnostics.append(
                        _diag("info", "base-filled", path, f"Filled the base picture for “{prompt[:40]}”.")
                    )
                else:
                    block["src"] = uri
                    diagnostics.append(
                        _diag("info", "illustration-filled", path, f"Filled the illustration for “{prompt[:40]}”.")
                    )
                continue
            if block["type"] == "labeled":
                # 常见生物结构图生成/质检失败时，用确定性的内置 SVG 示意底图兜底：
                # 图案与标注点是同一套坐标，指针不会指错。模板不匹配再退回纯轮廓。
                try:
                    from deeptutor.agents.video_lesson.biology_diagrams import (
                        apply_biology_schematic,
                    )

                    schematic = apply_biology_schematic(block)
                except Exception as error:  # noqa: BLE001 — 兜底失败仍走纯轮廓
                    logger.info("biology schematic fallback failed: %s", str(error)[:120])
                    schematic = None
                if schematic is not None:
                    uri, iw, ih = schematic
                    block["base"].pop("failed", None)
                    block["base"]["src"] = uri
                    block["base"]["w"], block["base"]["h"] = iw, ih
                    diagnostics.append(
                        _diag(
                            "info",
                            "base-schematic",
                            path,
                            f"The base picture for “{prompt[:40]}” fell back to a built-in "
                            "schematic with matching pointer anchors.",
                        )
                    )
                    continue
                # 结构图与插图故意不同：轮廓和引线还在，去掉底图仍然是一张
                # 示意图（只是没有实物细节），所以降级而不是整块删掉。
                block["base"].pop("src", None)
                block["base"].pop("w", None)
                block["base"].pop("h", None)
                block["base"]["failed"] = True
                diagnostics.append(
                    _diag(
                        "warn",
                        "base-dropped",
                        path,
                        f"The base picture for “{prompt[:40]}” never arrived; the figure "
                        "falls back to a plain outline with the same labels.",
                    )
                )
                continue
            if len(blocks) == 1 and max_requests is not None:
                line = next((n for n in spec.get("narration", []) if isinstance(n, dict)
                             and n.get("id") == scene.get("voice")), {})
                note = str(line.get("text") or block.get("caption") or scene.get("heading") or "").strip()
                if note:
                    blocks[block_index] = {"type":"card", "title":"观察要点" if language.startswith("zh") else "Key idea", "text":note[:160]}
                    diagnostics.append(_diag("warn","illustration-summary",path,"Replaced unavailable illustration with scene summary."))
                    continue
            blocks.pop(block_index)
            diagnostics.append(
                _diag(
                    "warn",
                    "illustration-dropped",
                    path,
                    f"Dropped the illustration for “{prompt[:40]}”: the picture never arrived, "
                    "and an empty frame is worse than no figure. Fall back to a vector block.",
                )
            )
    return diagnostics
