"""Beat stamping: turn a scene's beats into absolute frame numbers.

A *beat* is one spoken sentence plus the blocks it puts on screen. Scenes stay
the layout container; beats are the performance. This module is the only place
that decides **when** each block appears — and, for blocks that are drawn
(geometry / optics / flow), when each stroke inside them appears — so the
renderer can remain a dumb consumer that just reads a frame number.

Why frame numbers here and not in the model (2026-12-11): the model cannot know
how long a sentence takes to speak, so any `at: 3.5s` it writes is a guess.
Two sources of truth exist, in order of quality:

1. **The TTS sentence boundaries.** edge-tts emits a ``SentenceBoundary`` per
   sentence with a real offset; the PCM path measures each sentence it
   synthesises and concatenates. When the captions transcribe the beats
   exactly, those frames *are* the answer (:func:`measured_frames`).
2. **Character weight inside the measured clip window.** Only the fallback for
   when (1) is unavailable or does not line up — a single caption, a
   transducer that spelled a number out, no audio at all.

Picture and subtitle must never disagree, so both sources are anchored on the
same clip window that ``narration.split_captions`` uses.

Pure: standard library plus the narration clip dataclass. No IO, no rendering.
"""

from __future__ import annotations

import math
import re
from typing import Any, Mapping

from .lesson_spec import MAX_BEATS, SpecDiagnostic
from .narration import FPS, _cue_units  # 与 split_captions 同一套字符权重（CJK=1, ASCII=0.5）
from .timeline import LEAD_FRAMES, TAIL_FRAMES

#: 一拍就 reveal 两个以上 block，等于没分拍——画面还是"一下子全出来"。
BATCH_REVEAL_MIN = 2

#: 两拍之间（含末拍到收尾）超过 4 秒没动静，观感就退回"PPT 配旁白"。
#: 这是本改动的验收口径，也是唯一能量化"画面跟着话走"的指标。
STATIC_GAP_FRAMES = 4 * FPS

#: 句末标点：中文三种 + 英文 ! ?；英文句号必须后面跟空白或行尾才算，
#: 否则 `3.5` 会被小数点切成两拍。逗号分号不算——一句话没说完不算一拍。
_SENTENCE_RE = re.compile(r"[^。！？!?]+?(?:[。！？!?]+|\.(?=\s|$)|$)")

#: 短于这个长度的"句子"多半是切错的碎片（`3.5` 被小数点切开、英文缩写），并回上一句。
MIN_SENTENCE_CHARS = 4

#: 这几种块的内部是"一笔一笔画出来"的（几何的线、光学的光线、流程的步骤）。
#: 分拍只解决了"什么时候出现整块"，块内部如果还是一次性铺满，讲到第二步时
#: 整张图早就画完了——这一项把块内部也摊到这一拍的时长里。
DRAWABLE_TYPES = frozenset({
    "geometry", "optics", "flow", "timeline", "chinamap", "labeled", "solid",
    "force", "circuit",
})

#: Block types whose renderer actually consumes drawWindow/itemWindow. Used by
#: the static-gap check so a scene with a progressively drawn flow/table/plot is
#: not reported as frozen just because no new beat starts during that window.
ANIMATED_WINDOW_TYPES = frozenset({
    "geometry", "optics", "flow", "bullets", "table", "numberline", "plot",
    "tree", "timeline", "chinamap", "labeled", "solid", "force", "circuit",
})

#: 块内部含多个并列条目的类型：表格行、要点、流程步骤、数轴点、树节点、
#: 公式/曲线。它们不需要"整块什么时候出现"以外的时机，而是需要在本幕旁白
#: 窗口内逐项显现——否则一拍掏出整张表，剩下三拍画面全静止。
ITEM_WINDOW_TYPES = frozenset({
    "table", "bullets", "formula", "flow", "numberline", "tree", "chart", "plot",
})

#: 窗口短于 0.8 秒就干脆一次出现：8 个图元挤在 20 帧里闪一下，比不动更糟。
DRAW_MIN_WINDOW = 24

#: 画完留几帧给下一拍，让下一拍是"从一张画好的图上"开始，而不是接着上一笔抖。
DRAW_SETTLE = 6


def _merge_spot(
    spans: list[list[Any]], start: int, end: int, element: str
) -> list[list[Any]]:
    """Append a spot span, joining it to the previous one when it is the same target.

    Why merge (2026-12-11): two consecutive beats pointing at ``point:A`` would
    otherwise write ``[a,b]`` and ``[b,c]``. The renderer fades out at the end of
    a span and back in at the start of the next, so the point would blink exactly
    where the sentence continues — the one moment it must not.
    """
    if spans and spans[-1][2] == element and int(spans[-1][1]) >= start:
        spans[-1][1] = max(int(spans[-1][1]), end)
        return spans
    spans.append([start, end, element])
    return spans


def _diag(
    diagnostics: list[SpecDiagnostic], severity: str, code: str, path: str, message: str
) -> None:
    diagnostics.append(SpecDiagnostic(severity, code, path, message))


def _clip_frames(clip: Any, scene: Mapping[str, Any]) -> int:
    frames = getattr(clip, "frames", 0) if clip is not None else 0
    if isinstance(frames, bool) or not isinstance(frames, (int, float)) or frames <= 0:
        frames = scene.get("frames")
    if isinstance(frames, bool) or not isinstance(frames, (int, float)) or frames <= 0:
        return 180
    return int(frames)


def _align_text(text: Any) -> str:
    """Ignore prosody punctuation but preserve operators, decimals and ratios."""
    return "".join(ch for ch in str(text or "") if not ch.isspace()
                   and ch not in "，。！？；、…“”‘’!?;")


def _frame_for_text(
    marks: list[tuple[int, int, int, int | None]], offset: int, total_frames: int
) -> int:
    for index, (start, end, at, spoken_end) in enumerate(marks):
        if start <= offset < end:
            if offset == start:
                return at
            following = marks[index + 1][2] if index + 1 < len(marks) else total_frames
            # Do not interpolate the last syllables through a thinking pause.
            if spoken_end is not None and spoken_end > at:
                following = min(following, spoken_end)
            span = end - start
            return at + round((offset - start) / span * (max(at, following) - at))
    return marks[-1][2]


def measured_frames_from_marks(
    beats: list[Any], marks: Any, total_frames: int
) -> list[int] | None:
    """Frame each beat starts at, read off word-level speech marks.

    Word timings are the ground truth behind the lesson's ``speech_mark``
    contract. They let a beat start on the exact word its sentence begins with
    even when the captions were split/rephrased, and they work with a single
    caption (where sentence-boundary matching has nothing to key on).
    """
    if not isinstance(marks, list) or not marks:
        return None
    spans: list[tuple[int, int, int, int | None]] = []
    pieces: list[str] = []
    cursor = 0
    for item in marks:
        if not isinstance(item, dict):
            continue
        piece = _align_text(item.get("text"))
        at = item.get("at")
        if not piece or isinstance(at, bool) or not isinstance(at, (int, float)):
            continue
        if not math.isfinite(at) or not 0 <= at < total_frames or (spans and at < spans[-1][2]):
            return None
        end = item.get("end")
        spans.append((cursor, cursor + len(piece), int(at),
                      int(end) if isinstance(end, (int, float)) and at < end <= total_frames else None))
        pieces.append(piece)
        cursor += len(piece)
    if not spans:
        return None
    joined = "".join(pieces)
    says = [_align_text(beat.get("say")) for beat in beats if isinstance(beat, dict)]
    if not says or not all(says) or "".join(says) != joined:
        return None
    frames: list[int] = []
    offset = 0
    previous = 0
    for say in says:
        if not say:
            continue
        at = max(previous, min(total_frames, _frame_for_text(spans, offset, total_frames)))
        frames.append(at)
        previous = at
        offset += len(say)
    return frames if len(frames) == len(says) else None


def _caption_marks(
    captions: Any, total_frames: int, normalize=_align_text
) -> tuple[str, list[tuple[int, int, int]]] | None:
    """Join the caption sentences into one string; remember where each starts.

    Returns ``(joined_text, [(char_start, char_end, frame), ...])`` or ``None``
    when the clip carries fewer than two sentences — one caption spans the whole
    line, so it says nothing about where the second beat begins.
    """
    if not isinstance(captions, list):
        return None
    pieces: list[str] = []
    marks: list[tuple[int, int, int]] = []
    cursor = 0
    for item in captions:
        if not isinstance(item, (tuple, list)) or len(item) < 2:
            continue
        at, text = item[0], item[1]
        if isinstance(at, bool) or not isinstance(at, (int, float)):
            continue
        piece = normalize(text)
        if not piece:
            continue
        if not math.isfinite(at):
            return None
        marks.append((cursor, cursor + len(piece), int(at)))
        pieces.append(piece)
        cursor += len(piece)
    if len(marks) < 2:
        return None
    return "".join(pieces), marks


def _frame_for(marks: list[tuple[int, int, int]], offset: int, total_frames: int) -> int:
    """Map a character offset to a frame: exact on a sentence start, else interpolated."""
    for index, (start, end, at) in enumerate(marks):
        if start <= offset < end:
            if offset == start:
                return at
            following = marks[index + 1][2] if index + 1 < len(marks) else total_frames
            span = end - start
            return at + round((offset - start) / span * (max(at, following) - at))
    return marks[-1][2]


def measured_frames(
    beats: list[Any], captions: Any, total_frames: int
) -> list[int] | None:
    """Frame each beat starts at, read off the TTS sentence boundaries.

    Why this replaces character weights when it can (2026-12-11): the synthesiser
    already knows where every sentence begins — edge-tts emits a
    ``SentenceBoundary`` per sentence and the PCM path measures each sentence's
    own length. Weighting by characters was only ever the fallback for not
    having that truth. Using it made ``beat-static-gap`` report an estimated
    gap and dragged every dependent number (reveal, spotlight, draw windows)
    along with it.

    Returns ``None`` whenever the captions cannot be trusted as an exact
    transcription of the beats — different text (TTS spelled out a number, read
    a symbol away), a single caption, or no captions at all. The caller then
    keeps the weight allocation, so a wrong alignment can never happen: it can
    only fail to improve.
    """
    # Keep original interpolation weights whenever the transcript matches.
    for normalize in (lambda text: "".join(str(text or "").split()), _align_text):
        built = _caption_marks(captions, total_frames, normalize)
        if built is None:
            continue
        joined, marks = built
        says = [normalize(beat.get("say")) for beat in beats if isinstance(beat, dict)]
        if says and all(says) and "".join(says) == joined:
            break
    else:
        return None
    frames: list[int] = []
    offset = 0
    previous = 0
    for say in says:
        # 字幕时间戳理论上是递增的，但截断/降噪过的音轨会给出乱序值。
        # 单调化一次：画面宁可停在同一帧，也不能往回跳。
        at = max(previous, min(total_frames, _frame_for(marks, offset, total_frames)))
        frames.append(at)
        previous = at
        offset += len(say)
    return frames


def derive_beats(narration_text: str, block_count: int) -> list[dict[str, Any]]:
    """Fall back to one beat per spoken sentence when the model wrote none.

    Why this exists (2026-12-11): a model-authored ``say`` that drifts from the
    narration gets the whole group thrown away, which would quietly put most
    lessons back to "everything appears in the first two seconds". Spotting
    sentences needs no model cooperation: the narration already has 2–3 of them,
    exactly as the prompt asks, and the blocks are already stacked in the order
    they should be revealed. So even a lesson with no beats moves with the voice.

    Returns ``[]`` when there is nothing to stagger (one sentence, one block) —
    the caller then keeps the renderer's old fixed stagger.
    """
    text = str(narration_text or "").strip()
    if not text or block_count < 1:
        return []
    sentences = [m.group(0).strip() for m in _SENTENCE_RE.finditer(text) if m.group(0).strip()]
    merged: list[str] = []
    for piece in sentences:
        if merged and len(piece) < MIN_SENTENCE_CHARS:
            merged[-1] += piece  # `3.5` 的小数点、`Mr.` 之类，别当成一句
        else:
            merged.append(piece)
    sentences = merged
    if len(sentences) < 2:
        return []
    groups = min(len(sentences), block_count, MAX_BEATS)
    if groups < 2:
        return []

    per = max(1, len(sentences) // groups)
    chunked: list[str] = []
    cursor = 0
    for group in range(groups):
        take = per if group < groups - 1 else len(sentences) - cursor
        chunked.append("".join(sentences[cursor : cursor + take]))
        cursor += take

    beats: list[dict[str, Any]] = []
    for group, say in enumerate(chunked):
        last = group == len(chunked) - 1
        # 块比拍多时，剩下的块跟最后一拍一起上——不能有块永远不出现。
        reveal = list(range(group, block_count)) if last else [group]
        beats.append({"say": say, "reveal": reveal})
    return beats


def _item_names(block):
    """Only use visible, unique row/category names. No semantic guessing."""
    kind = block.get("type")
    if kind == "bullets":
        items = [re.split(r"[:：]", str(item), maxsplit=1)[0] for item in block.get("items", [])]
    elif kind == "table":
        items = [row[0] for row in block.get("rows", []) if isinstance(row, list) and row]
    elif kind == "timeline":
        items = [event.get("label") for event in block.get("events", [])]
    elif kind == "chart":
        items = block.get("labels") or []
    elif kind == "flow":
        items = [item.get("title") if isinstance(item, dict) else item
                 for item in block.get("steps", [])]
    elif kind == "labeled":
        items = [item.get("label") for item in block.get("parts", [])]
    else:
        return []
    names = [str(item or "").strip().casefold() for item in items]
    if not 2 <= len(names) <= MAX_BEATS or any(len(n) < 2 for n in names):
        return []
    if any(a in b for i, a in enumerate(names) for j, b in enumerate(names) if i != j):
        return []
    return names


def _match_items(block, beats, index):
    names = _item_names(block)
    if not names:
        return []
    matched = []
    for beat in beats:
        if not isinstance(beat, dict) or beat.get("focus") not in (None, index):
            continue
        if beat.get("focusElement"):
            return []
        text = str(beat.get("say", "")).casefold()
        hits = [i for i, name in enumerate(names)
                if re.search(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", text)]
        if len(hits) == 1 and hits[0] not in [i for i, _ in matched]:
            matched.append((hits[0], beat))
    if [i for i, _ in matched] != list(range(len(names))):
        return []
    return [b for _, b in matched]


_ATOM_NAMES = {"H": "氢", "O": "氧", "C": "碳", "N": "氮", "Cl": "氯",
               "S": "硫", "P": "磷", "Na": "钠", "Fe": "铁", "Mg": "镁"}


def _named_targets(block):
    """Keep the same preorder as TreeFigure and the same years as TimelineFigure."""
    if block["type"] == "tree":
        pending = list(reversed(block.get("branches") or []))
        while pending:
            node = pending.pop()
            yield str(node.get("label") or "").strip()
            pending.extend(reversed(node.get("children") or []))
    else:
        for event in block.get("events") or []:
            yield str(event.get("label") or "").strip()


def _subject_target(block, say):
    """Match one visible subject element without guessing from question context."""
    hits = []
    if block.get("type") == "chinaMap":
        for i, place in enumerate(block.get("places", [])):
            name = place.get("label") or place.get("at")
            if isinstance(name, str) and len(name) >= 2 and name in say:
                hits.append(f"place:{i}")
        for i, route in enumerate(block.get("routes") or []):
            label = str(route.get("label") or "").strip()
            if len(label) >= 2 and label in say:
                hits.append(f"route:{i}")
    elif block.get("type") in ("timeline", "tree"):
        years = [e.get("year") for e in block.get("events") or []]
        for i, name in enumerate(_named_targets(block)):
            if len(name) < 2 or not re.search(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", say, re.I):
                continue
            if block["type"] == "tree":
                hits.append(f"node:{i}")
            elif years[i] is not None and years.count(years[i]) == 1:
                hits.append(f"event:{years[i]}")
    elif block.get("type") == "chemEq":
        names = {"H2":"氢气","O2":"氧气","H2O":"水","N2":"氮气","NH3":"氨气",
                 "CO2":"二氧化碳","CO":"一氧化碳","CaO":"氧化钙","CaCO3":"碳酸钙",
                 "Mg":"镁","MgO":"氧化镁","Fe":"铁","Fe3O4":"四氧化三铁",
                 "C":"碳","Cu":"铜","CuO":"氧化铜","CH4":"甲烷"}
        digits = str.maketrans("₀₁₂₃₄₅₆₇₈₉","0123456789")
        spoken = say.translate(digits)
        # Mask compound names before matching a shorter element name.
        mentioned = set()
        for symbol, name in sorted(names.items(),key=lambda item:-len(item[1])):
            if name in spoken:
                spoken = spoken.replace(name," ")
                mentioned.add(symbol)
        for side in ("left","right"):
            for pos, term in enumerate(block.get(side) or []):
                symbol = re.sub(r"^\d+", "", "".join(str(term).split()).translate(digits))
                if symbol and (symbol in mentioned or re.search(r"(?<![A-Za-z])"+re.escape(symbol)+r"(?![A-Za-z0-9])",spoken)):
                    hits.append(f"{side}:{pos}")
    elif block.get("type") == "particle":
        symbols = {a.get("element") for a in block.get("atoms", [])}
        hits = [f"element:{symbol}" for symbol, name in _ATOM_NAMES.items()
                if symbol in symbols and name + "原子" in say]
        for order, term in enumerate(("单键", "双键", "三键"), 1):
            if term in say and any(b.get("order", 1) == order and not b.get("dashed")
                                   for b in block.get("bonds") or []):
                hits.append(f"order:{order}")
    elif block.get("type") == "geometry":
        # Only compare two explicitly named edges, in narration order.
        names = list(dict.fromkeys(re.findall(r"(?<![a-zA-Z])([A-Z]{2})(?![a-zA-Z])", say)))
        if len(names) == 2 and re.search(r"对应|对照|比较|等于|相等|平行|垂直|[=∥⊥]", say):
            pair = []
            for name in names:
                matches = [f"segment:{e['from']}-{e['to']}" for e in block.get("segments", [])
                           if (e.get("from"), e.get("to")) in (tuple(name), tuple(name[::-1]))]
                if len(matches) != 1:
                    return None
                pair.append(matches[0])
            if pair[0] != pair[1]:
                return "pair:" + "|".join(pair)
        for edge in block.get("segments", []):
            a, b = str(edge.get("from", "")), str(edge.get("to", ""))
            if re.fullmatch("[A-Z]", a) and re.fullmatch("[A-Z]", b):
                if re.search(rf"(?<![a-zA-Z])(?:{a}{b}|{b}{a})(?![a-zA-Z])", say):
                    hits.append(f"segment:{a}-{b}")
    elif block.get("type") == "force":
        for force in block.get("forces", []):
            label = str(force.get("label") or "").strip()
            if len(label) >= 2 and label in say:
                hits.append("force:" + str(force.get("id", "")))
    return hits[0] if len(hits) == 1 else None


def _label_beats(block, text):
    """Isolate spoken label onsets even when multiple parts share a sentence."""
    names = _item_names(block)
    if not names:
        return []
    positions = []
    for name in names:
        hits = list(re.finditer(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", text, re.I))
        if len(hits) != 1:
            return []
        positions.append(hits[0].start())
    positions.sort()
    if _align_text(text[:positions[0]]) and len(positions) < MAX_BEATS:
        positions.insert(0, 0)
    else:
        positions[0] = 0
    return [{"say": text[start:stop], "reveal": [0] if i == 0 else []}
            for i, (start, stop) in enumerate(zip(positions, positions[1:] + [len(text)]))]


def _single_block_beats(block, text):
    if isinstance(block, dict) and block.get("type") == "timeline":
        ordered = _label_beats(block, text)
        if ordered:
            return ordered
    if isinstance(block, dict) and block.get("type") == "labeled":
        parts = _label_beats(block, text)
        if parts:
            return parts
        lines = [m.group(0).strip() for m in _SENTENCE_RE.finditer(text) if m.group(0).strip()]
        if 2 <= len(lines) <= MAX_BEATS and any(n in text.casefold() for n in _item_names(block)):
            return [{"say": s, "reveal": [0] if i == 0 else []} for i, s in enumerate(lines)]
    if isinstance(block, dict) and block.get("type") in ("chinaMap", "particle", "geometry", "force", "tree", "timeline", "chemEq"):
        lines = [m.group(0).strip() for m in _SENTENCE_RE.finditer(text) if m.group(0).strip()]
        if block.get("type")=="chemEq" and len(lines)>MAX_BEATS:
            grouped = []
            for line in lines:
                if grouped and not _subject_target(block,line):
                    grouped[-1] += line
                else:
                    grouped.append(line)
            lines = grouped
        if 2 <= len(lines) <= MAX_BEATS and any(_subject_target(block, s) for s in lines):
            return [{"say": s, "reveal": [0] if i == 0 else []} for i, s in enumerate(lines)]
        return []
    if not isinstance(block, dict) or not _item_names(block):
        return []
    candidates = [{"say": m.group(0).strip(), "reveal": []}
                  for m in _SENTENCE_RE.finditer(text) if m.group(0).strip()]
    if len(candidates) > MAX_BEATS or not _match_items(block, candidates, 0):
        return []
    candidates[0]["reveal"] = [0]
    return candidates


def _rain_timeline(block, beats, marks, frames):
    """Recognize only a complete windward-to-leeward sequence; keep flow as fallback."""
    starts = block.get("stepFrames", [])
    steps = block.get("steps", [])
    if len(starts) != 4 or len(steps) != 4 or any(b-a < 24 for a,b in zip(starts, starts[1:])):
        return None
    patterns = ("暖湿|湿润|水汽", "抬升|上升", "凝结|降雨|降水|致雨", "背风|下沉")
    if not all(isinstance(step, dict) and re.search(pattern, str(step.get("title", "")))
               for pattern, step in zip(patterns, steps)):
        return None
    text = "".join(str(b.get("say", "")) for b in beats)
    if not all(word in text for word in ("迎风坡", "背风坡", "下沉", "雨")):
        return None
    a, b, c, d = starts
    end = frames + LEAD_FRAMES
    if end - d < 50:
        return None

    def cue(words, lo, hi, fraction):
        for m in re.finditer(words, text):
            if m.start() == 0:
                continue
            parts = [{"say": text[:m.start()]}, {"say": text[m.start():]}]
            times = measured_frames_from_marks(parts, marks, frames)
            if times and lo <= times[1] + LEAD_FRAMES <= hi:
                return times[1] + LEAD_FRAMES
        return round(lo + fraction * (hi - lo))

    cloud = cue("凝结|成云", c, d-20, .25)
    rain = cue("致雨|降雨|降水|下雨", cloud+10, d-5, .45)
    descent = cue("下沉|下降", d+5, end-38, .25)
    compare = cue("所以|两侧|相比", descent+24, end-8, .55)
    return [a, b, c, cloud, rain, d, descent, compare]


def _align_flow_actions(block, beats):
    """Anchor a complete, ordered explanation to distinctive title phrases.

    Only split at spoken clause boundaries. Ambiguous, partial and out-of-order
    evidence leaves the authored sequence intact. Timing is assigned afterwards
    by the normal word-mark / caption / weight compiler.
    """
    steps = block.get("steps", [])
    if not 2 <= len(steps) <= 5 or any(b.get("focus") != 0 for b in beats):
        return None
    if not all(isinstance(s, dict) for s in steps):
        return None
    titles = [str(s.get("title", "")) for s in steps]
    clauses = []
    for i, beat in enumerate(beats):
        for part in re.split(r"(?<=[，；。！？])", beat["say"]):
            if part.strip():
                clauses.append((i, part))
    anchors = []
    for title in titles:
        hits = []
        for j, (_, part) in enumerate(clauses):
            # Require three consecutive characters unique to one step title.
            score = max((n for n in range(3, min(len(title), len(part), 12) + 1)
                         for k in range(len(title) - n + 1)
                         if title[k:k+n] in part
                         and sum(title[k:k+n] in t for t in titles) == 1), default=0)
            if score:
                hits.append((score, j))
        if not hits:
            return None
        best = max(hits)[0]
        winners = [j for score, j in hits if score == best]
        if len(winners) != 1 or (anchors and winners[0] <= anchors[-1]):
            return None
        anchors.append(winners[0])
    if anchors[0] != 0:
        return None
    # Keep authored beats (and the MAX_BEATS contract) intact. A beat can
    # contain multiple actions. Compile a separate, bounded list of cues.
    cuts = anchors + [len(clauses)]
    return [{"say": "".join(part for _, part in clauses[start:stop]),
             "focus": 0, "focusElement": f"step:{i}"}
            for i, (start, stop) in enumerate(zip(cuts, cuts[1:]))]


def _flow_starts(block, index, beats):
    """Use explicit pointers or unique spoken labels, never guess missing steps."""
    steps = block.get("steps")
    if not isinstance(steps, list) or len(steps) < 2:
        return None
    starts = []
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            return None
        label = re.split(r"[:：=]", str(step.get("title", "")), 1)[0].strip()
        focused = [b for b in beats if isinstance(b, dict) and b.get("focus") == index]
        hits = [b for b in focused if b.get("focusElement") == f"step:{i}"]
        if not hits and re.fullmatch(r"[一-龥]{2,12}", label):
            hits = [b for b in focused if label in str(b.get("say", ""))
                    and (not starts or b["atFrames"] > starts[-1])]
        if not hits:
            return None
        at = hits[0]["atFrames"]
        if at < block["revealAtFrames"] or (starts and at - starts[-1] < 6):
            return None
        starts.append(at)
    return starts


def _direct_labels(block, beats, end):
    """Synchronise unambiguous label mentions. Keep authored focus cues intact."""
    parts = block.get("parts") or []
    labels = [str(p.get("label") or "").strip() for p in parts if isinstance(p, dict)]
    if (len(labels) < 2 or len(set(labels)) != len(parts) or min(map(len, labels)) < 2
            or block.get("spotSpans")):
        return
    starts = {}
    spans = []
    for i, beat in enumerate(beats):
        if not isinstance(beat, dict) or beat.get("focus") not in (None, 0):
            continue
        at = beat["atFrames"]
        if at < block["revealAtFrames"]:
            continue
        hits = [j for j, label in enumerate(labels)
                if re.search(r"(?<![a-z0-9])" + re.escape(label) + r"(?![a-z0-9])",
                             str(beat.get("say") or ""), re.I)]
        if len(hits) == 1:
            j = hits[0]
            starts.setdefault(j, at)
            until = beats[i + 1]["atFrames"] if i + 1 < len(beats) else end
            if until - at >= 12:
                _merge_spot(spans, at, until, f"part:{j}")
    if spans:
        block["spotSpans"] = spans
    if len(starts) == len(parts) and spans:
        block["partFrames"] = [starts[j] for j in range(len(parts))]


def add_force_check(spec, language):
    """A counterfactual about two opposite forces on the same body."""
    scenes = spec.get("scenes") or []
    if not str(language).startswith("zh") or any(s.get("checkpoint") for s in scenes):
        return
    for scene in scenes:
        blocks = scene.get("blocks") or []
        if len(blocks) != 1 or blocks[0].get("type") != "force":
            continue
        forces = blocks[0].get("forces", [])
        if len(forces) != 2 or any("deg" in f or f.get("style") == "dashed" for f in forces):
            continue
        dirs = {f.get("dir") for f in forces}
        if dirs not in ({"up", "down"}, {"left", "right"}):
            continue
        a, b = forces
        if not a.get("mag") or a["mag"] != b.get("mag"):
            continue
        positive, negative = ("右", "左") if "right" in dirs else ("上", "下")
        scene["checkpoint"] = {
            "question": f"图中两力原本平衡。假设只把向{positive}的力减半，合力怎样变化？",
            "options": ["仍为零", f"指向{negative}", f"指向{positive}"], "answer": 1,
            "hint": "把缩短后的箭头和另一支箭头比较，哪边更长？",
            "explain": f"两力方向相反，减半后向{negative}的力更大。合力向{negative}，大小为原来单个力的一半。",
        }
        return


def add_chart_check(spec, language):
    """One data-reading task at most. Existing authored checks take precedence."""
    if not str(language).startswith("zh"):
        return
    scenes = spec.get("scenes") or []
    if any(s.get("checkpoint") for s in scenes):
        return
    for scene in scenes:
        blocks = scene.get("blocks") or []
        if len(blocks) != 1 or blocks[0].get("type") != "chart":
            continue
        block = blocks[0]
        labels, series = block.get("labels") or [], block.get("series") or []
        if not 3 <= len(labels) <= 4 or len(series) != 1 or not _item_names(block):
            continue
        values = series[0].get("values") or []
        if (len(values) != len(labels) or any(type(v) not in (int, float) or not -9999 <= v <= 9999
                                             or v != round(v, 2) for v in values)
                or len(set(values)) != len(values) or any(len(label) > 12 for label in labels)):
            continue
        answer = values.index(max(values))
        scene["checkpoint"] = {
            "question": "根据图中的数据，哪一项的数值最大？",
            "options": list(labels), "answer": answer,
            "hint": "按纵轴刻度比较各项的数值，注意零线的位置。",
            "explain": f"{labels[answer]}的数值是{values[answer]:g}，大于图中其余各项。",
            "option_feedback": ["" if i == answer else
                                f"{labels[i]}的数值是{v:g}，再找找位置更高的数据点或柱端。"
                                for i, v in enumerate(values)],
        }
        return


def stamp_beats(
    spec: dict[str, Any], clips: Mapping[str, Any]
) -> list[SpecDiagnostic]:
    """Write ``beats[i].atFrames`` and ``blocks[j].revealAtFrames`` in place.

    A scene the model gave no beats for is derived from its own narration
    (:func:`derive_beats`) instead of falling back to the fixed stagger. Only a
    scene with nothing to stagger (single sentence, single block) is left
    byte-identical, and then the renderer's ``20 + i*15`` still applies.

    Blocks no beat reveals stay visible from the first beat: a missing reveal
    must never mean "this content never appears".
    """
    diagnostics: list[SpecDiagnostic] = []
    scenes = spec.get("scenes")
    if not isinstance(scenes, list):
        return diagnostics

    narration_text: dict[str, str] = {}
    lines = spec.get("narration")
    for line in lines if isinstance(lines, list) else []:
        if isinstance(line, dict):
            narration_text[str(line.get("id") or "")] = str(line.get("text") or "")

    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        blocks = scene.get("blocks")
        blocks = blocks if isinstance(blocks, list) else []

        beats = scene.get("beats")
        derived = False
        if not isinstance(beats, list) or not beats:
            # 模型没写（或写了但被校验丢掉）→ 按旁白的句号自己切，画面照样跟话走。
            text = narration_text.get(str(scene.get("voice") or ""), "")
            beats = (_single_block_beats(blocks[0], text) if len(blocks) == 1
                     else derive_beats(text, len(blocks)))
            if not beats:
                continue  # 无可分拍：保留渲染器的旧固定 stagger，spec 一字不改
            scene["beats"] = beats
            derived = True

        path = f"scenes[{index}]"
        clip = clips.get(str(scene.get("voice") or ""))
        frames = _clip_frames(clip, scene)
        # 真值优先：词级 speech marks → 句级字幕边界 → 字符权重。词级 marks 让
        # 每一拍在它第一个词开口的帧出现（即使只有一条字幕、或字幕被改写）。
        measured_marks = measured_frames_from_marks(
            beats, getattr(clip, "marks", None), frames
        )
        measured = (
            measured_marks
            if measured_marks is not None
            else measured_frames(beats, getattr(clip, "captions", None), frames)
        )
        if measured is not None:
            for beat, at in zip([b for b in beats if isinstance(b, dict)], measured):
                beat["atFrames"] = LEAD_FRAMES + max(0, min(frames, at))
            _diag(
                diagnostics,
                "info",
                "beat-timing-from-marks"
                if measured_marks is not None
                else "beat-timing-from-captions",
                path,
                "Beat starts were read from the TTS word marks."
                if measured_marks is not None
                else "Beat starts were read from the TTS sentence boundaries.",
            )
        else:
            weights = [
                max(0.5, _cue_units(str(beat.get("say") or "")))
                for beat in beats
                if isinstance(beat, dict)
            ]
            total = sum(weights) or 1.0

            offset = 0.0
            for beat in beats:
                if not isinstance(beat, dict):
                    continue
                weight = max(0.5, _cue_units(str(beat.get("say") or "")))
                beat["atFrames"] = LEAD_FRAMES + round(frames * offset / total)
                offset += weight

        actions = beats
        if (len(blocks) == 1 and isinstance(blocks[0], dict)
                and blocks[0].get("type") == "flow" and not derived
                and 0 in beats[0].get("reveal", [])):
            cues = _align_flow_actions(blocks[0], beats)
            if cues:
                starts = measured_frames_from_marks(cues, getattr(clip, "marks", None), frames)
                if starts is None:
                    # Only use existing beat boundaries when there are no word timings.
                    offsets = {}
                    cursor = 0
                    for beat in beats:
                        offsets[cursor] = beat["atFrames"] - LEAD_FRAMES
                        cursor += len(beat["say"])
                    cursor = 0
                    starts = []
                    for cue in cues:
                        if cursor not in offsets:
                            starts = None
                            break
                        starts.append(offsets[cursor])
                        cursor += len(cue["say"])
                if (starts and starts[-1] + 10 <= frames
                        and all(b - a >= 10 for a, b in zip(starts, starts[1:]))):
                    actions = cues
                    for cue, at in zip(cues, starts):
                        cue["atFrames"] = LEAD_FRAMES + at
                    for beat in beats:
                        active = [c for c in cues if c["atFrames"] <= beat["atFrames"]]
                        if active:
                            beat["focusElement"] = active[-1]["focusElement"]
                    _diag(diagnostics, "info", "flow-focus-realigned", path,
                          "Flow pointers aligned to ordered spoken step titles.")
                else:
                    _diag(diagnostics, "warn", "flow-focus-uncertain", path,
                          "Missing or crowded action timestamps. Retained original cues.")

        first_seen: dict[int, int] = {}
        for beat in beats:
            if not isinstance(beat, dict):
                continue
            reveal = beat.get("reveal")
            if not isinstance(reveal, list):
                continue
            for value in reveal:
                if isinstance(value, bool) or not isinstance(value, int):
                    continue
                first_seen.setdefault(value, int(beat["atFrames"]))
            # 自己推出来的拍合并尾部块是正常的，不算"一次掏好几块"。
            if derived:
                continue
            if len([v for v in reveal if isinstance(v, int) and not isinstance(v, bool)]) >= BATCH_REVEAL_MIN:
                _diag(
                    diagnostics,
                    "warn",
                    "beat-batch-reveal",
                    f"{path}.beats",
                    "One beat reveals several blocks, so the scene still appears all at once; "
                    "split them across beats.",
                )

        for block_index, block in enumerate(blocks):
            if isinstance(block, dict):
                block["revealAtFrames"] = first_seen.get(block_index, LEAD_FRAMES)
                block.pop("spokenFrames", None)
                matched = _match_items(block, beats, block_index)
                if matched and block.get("type") != "labeled":
                    cues = [b["atFrames"] for b in matched]
                    if (cues[0] >= block["revealAtFrames"]
                            and cues[-1] + 10 <= LEAD_FRAMES + frames
                            and all(b - a >= 12 for a, b in zip(cues, cues[1:]))):
                        block["spokenFrames"] = cues
                if block.get("type") == "flow":
                    block.pop("rainTimeline", None)
                    block.pop("stepFrames", None)
                    starts = _flow_starts(block, block_index, actions)
                    if starts:
                        block["stepFrames"] = starts
                        if len(blocks) == 1 and not scene.get("process") and not scene.get("physicsDemo"):
                            rain = _rain_timeline(block, beats, getattr(clip, "marks", None), frames)
                            if rain:
                                block["rainTimeline"] = rain

        # 末拍之后的留白（校验层已保证只有末拍能有 think）。
        hold_frames = 0
        tail_beat = beats[-1] if beats else None
        if isinstance(tail_beat, dict):
            think = tail_beat.get("think")
            if isinstance(think, int) and not isinstance(think, bool) and think > 0:
                hold_frames = think

        scene.pop("prediction", None)
        checkpoint = scene.get("checkpoint")
        if (isinstance(checkpoint, dict) and re.search(r"[一-龥]", str(checkpoint.get("question") or ""))
                and not scene.get("process") and not scene.get("physicsDemo")
                and not hold_frames and 0 < len(str(checkpoint.get("question") or "")) <= 38
                and len(checkpoint.get("options") or []) >= 2):
            hold_frames = 90
            scene["prediction"] = {"at": LEAD_FRAMES + frames, "text": checkpoint["question"]}

        # 停顿：末拍之后留白。幕长由 max(frames, LEAD+audio+TAIL) 决定，
        # 所以只改 frames 这一处，渲染器和时间轴会同时变长，不必各改一遍。
        planned = int(scene.get("frames") or 0)
        scene_end = max(planned, LEAD_FRAMES + frames + TAIL_FRAMES)
        if hold_frames:
            scene_end = max(scene_end, LEAD_FRAMES + frames + TAIL_FRAMES + hold_frames)
            if scene_end > planned:
                scene["frames"] = scene_end

        # 指向：这一拍打光哪一块，其余已在屏上的块从这一拍压暗到下一拍。
        # 写区间而不是写"当前拍"，渲染器依旧是只读数字的笨蛋消费者。
        spans: dict[int, list[list[int]]] = {i: [] for i in range(len(blocks))}
        # 元素级指向：整块是焦点所以不压暗，块内部谁亮谁暗交给 spotSpans。
        spots: dict[int, list[list[Any]]] = {i: [] for i in range(len(blocks))}
        for position, beat in enumerate(actions):
            if not isinstance(beat, dict):
                continue
            focus = beat.get("focus")
            if isinstance(focus, bool) or not isinstance(focus, int):
                continue
            start = int(beat["atFrames"])
            following = actions[position + 1] if position + 1 < len(actions) else None
            # 末拍没有下一拍：一直压到这一幕结束（含尾部留白），否则最后 20 帧会突然回亮。
            end = int(following["atFrames"]) if isinstance(following, dict) else scene_end
            for block_index, revealed_at in first_seen.items():
                if block_index == focus or not (0 <= block_index < len(blocks)):
                    continue
                if revealed_at <= start:
                    spans[block_index].append([start, end])
            element = beat.get("focusElement")
            if isinstance(element, str) and 0 <= focus < len(blocks):
                spots[focus] = _merge_spot(spots[focus], start, end, element)
        for block_index, block in enumerate(blocks):
            if isinstance(block, dict):
                block["dimSpans"] = spans[block_index]
                if spots[block_index]:
                    block["spotSpans"] = spots[block_index]

        if (len(blocks) == 1 and isinstance(blocks[0], dict) and not spots[0]
                and blocks[0].get("type") in ("chinaMap", "particle", "geometry", "force", "tree", "timeline", "chemEq")):
            block = blocks[0]
            block.pop("spotSpans", None)
            auto = []
            for i, beat in enumerate(beats):
                start = beat["atFrames"]
                stop = beats[i + 1]["atFrames"] if i + 1 < len(beats) else scene_end
                target = _subject_target(block, str(beat.get("say") or ""))
                if target and start >= block["revealAtFrames"] and stop - start >= 12:
                    _merge_spot(auto, start, stop, target)
            if auto:
                block["spotSpans"] = auto

        if len(blocks) == 1 and isinstance(blocks[0], dict) and blocks[0].get("type") == "labeled":
            block = blocks[0]
            block.pop("partFrames", None)
            if not spots[0]:
                block.pop("spotSpans", None)
                _direct_labels(block, beats, scene_end)
        for block in blocks:
            if not isinstance(block, dict) or block.get("type") not in ("geometry", "force"):
                continue
            block.pop("spokenStarts", None)
            starts = {}
            for start, _, target in block.get("spotSpans", []):
                if target.startswith("pair:"):
                    for key in target[5:].split("|"):
                        starts.setdefault(key, start)
                else:
                    starts.setdefault(target, start)
            if block["type"] == "force":
                # Never hide a force indefinitely when only some arrows are named.
                keys = ["force:" + str(f.get("id", "")) for f in block.get("forces", [])]
                if keys and all(key in starts for key in keys):
                    block["spokenStarts"] = {key: starts[key] for key in keys}
            else:
                aux = {f"segment:{e.get('from')}-{e.get('to')}" for e in block.get("segments", [])
                       if e.get("style") == "aux"}
                if aux.intersection(starts):
                    block["spokenStarts"] = {k: v for k, v in starts.items() if k in aux}
        marks = [int(beat["atFrames"]) for beat in beats if isinstance(beat, dict)]

        # 逐笔绘制（2026-12-11）：分拍只决定"整块什么时候上屏"，几何/光学/流程这类
        # 块的内部还是一口气铺满——讲到第二条光线时，三条早画完了。这里把块内部
        # 摊进它自己这一拍：[本拍起点, 下一拍起点-6]，末拍则到音频结束（不含
        # think 留白，停顿期间画面必须真的停住）。渲染器只拿到两个帧号，
        # 每个图元落在哪一帧由它自己均分——仍然是"渲染器只读数字"。
        audio_end = LEAD_FRAMES + frames
        for block in blocks:
            if not isinstance(block, dict):
                continue
            if str(block.get("type")) in ITEM_WINDOW_TYPES:
                start = int(block.get("revealAtFrames") or LEAD_FRAMES)
                end = min(scene_end, audio_end)
                if end - start >= DRAW_MIN_WINDOW:
                    block["itemWindow"] = [start, end]
            if str(block.get("type")) not in DRAWABLE_TYPES:
                continue
            start = int(block.get("revealAtFrames") or LEAD_FRAMES)
            # When narration opens on a specific edge, show its context
            # immediately. Auxiliary lines and arrows retain their own cue times.
            if (block.get("type") == "geometry" and block.get("spotSpans")
                    and block["spotSpans"][0][0] <= start):
                block.pop("drawWindow", None)
                continue
            following = next((mark for mark in marks if mark > start), None)
            end = following - DRAW_SETTLE if following is not None else min(scene_end, audio_end)
            if end - start < DRAW_MIN_WINDOW:
                continue  # 这一拍太短：一次出现，别让图元闪一下
            block["drawWindow"] = [start, end]

        # 静止时长：画面只在帧号上动，帧号之间就是"不动"。
        # 只有一块的幕没有分拍空间，不报——那是布局问题，不是演出问题。
        # 末拍之后的 think 留白不算：那是刻意停的，报出来等于把设计好的停顿当缺陷。
        # 若 drawWindow/itemWindow 正在推进（flow/table/plot 等逐项显现），
        # 这段画面其实在动，不应误报为静止。
        if len(marks) >= 2 and len(blocks) >= 2:
            end = LEAD_FRAMES + frames
            gaps = list(zip(marks, marks[1:])) + [(marks[-1], end)]
            active: list[tuple[int, int]] = []
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                if str(block.get("type") or "").lower() not in ANIMATED_WINDOW_TYPES:
                    continue
                for key in ("drawWindow", "itemWindow"):
                    window = block.get(key)
                    if (
                        isinstance(window, list)
                        and len(window) >= 2
                        and all(
                            isinstance(v, (int, float)) and not isinstance(v, bool)
                            for v in window[:2]
                        )
                    ):
                        lo, hi = sorted((int(window[0]), int(window[1])))
                        if hi > lo:
                            active.append((lo, hi))
            active.sort()
            merged: list[tuple[int, int]] = []
            for lo, hi in active:
                if merged and lo <= merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
                else:
                    merged.append((lo, hi))

            def _static_gap(a: int, b: int) -> int:
                cursor = a
                longest = 0
                for lo, hi in merged:
                    if hi <= cursor:
                        continue
                    if lo >= b:
                        break
                    if lo > cursor:
                        longest = max(longest, lo - cursor)
                    cursor = max(cursor, min(hi, b))
                    if cursor >= b:
                        break
                if cursor < b:
                    longest = max(longest, b - cursor)
                return longest

            longest = max((_static_gap(a, b) for a, b in gaps), default=0)
            if longest > STATIC_GAP_FRAMES:
                _diag(
                    diagnostics,
                    "warn",
                    "beat-static-gap",
                    f"{path}.beats",
                    f"The picture holds still for {round(longest / FPS, 1)}s; "
                    "split the scene or add a beat so every line moves something.",
                )

    return diagnostics


__all__ = [
    "ANIMATED_WINDOW_TYPES",
    "BATCH_REVEAL_MIN",
    "DRAWABLE_TYPES",
    "DRAW_MIN_WINDOW",
    "DRAW_SETTLE",
    "ITEM_WINDOW_TYPES",
    "MAX_BEATS",
    "STATIC_GAP_FRAMES",
    "derive_beats",
    "measured_frames",
    "measured_frames_from_marks",
    "stamp_beats",
]

def add_balance_check(spec, language):
    if not str(language).startswith("zh"):
        return
    scenes = spec.get("scenes") or []
    if any(scene.get("checkpoint") for scene in scenes):
        return
    from deeptutor.services.subject_activities import balance_demo
    for scene in scenes:
        for block in scene.get("blocks") or []:
            lab = balance_demo(block)
            if not lab:
                continue
            for term, atoms in zip(lab["terms"], lab["atoms"]):
                key = next((k for k,n in atoms.items() if n>1), None)
                if key is None:
                    continue
                n = atoms[key]
                scene["checkpoint"] = {
                    "question": f"假如把 {term} 的系数改成 2，这一项共计多少个 {key} 原子？",
                    "options":[str(n),str(2*n),str(2*n+1)],"answer":1,
                    "hint":"先数一份中的原子，再看有几份。",
                    "explain":f"下标 {n} 表示每份的数量，系数 2 表示两份，共 {2*n} 个。",
                    "option_feedback":["只算了一份，别漏掉前面的系数。","","系数乘下标，不需要再加一。"]}
                return
