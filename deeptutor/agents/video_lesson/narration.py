"""Voice-over for video lessons: speak each scene's narration and time its captions.

Speech comes from the text-to-speech provider chosen in Settings when it is not Edge
(any provider ``synthesize_speech`` supports, e.g. OpenAI, a local OpenAI-compatible
Kokoro or Piper server, MiniMax), and otherwise from edge-tts (the free read-aloud
voices behind Microsoft Edge; no API key). When both fail, a scene keeps its captions,
timed from an estimated speaking rate, and plays silently.
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, field
import importlib.util
import hashlib
import json
import logging
import math
import re
import shutil

logger = logging.getLogger(__name__)

FPS = 30
VOICES = {"zh": "zh-CN-XiaoxiaoNeural", "en": "en-US-AvaNeural"}
SPEAK_TIMEOUT_S = 60
_CHARS_PER_SECOND = {"zh": 4.2, "en": 15.0}
_MP3_BYTES_PER_SECOND = 48_000 / 8  # edge-tts streams 24 kHz, 48 kbit/s mono mp3
_TICKS_PER_SECOND = 10_000_000  # edge-tts boundary offsets are in 100 ns units
_PARALLEL = 2  # Two scenes × two sentences = four requests per lesson.
_PCM_RATE = 24_000
_PCM_BYTES_PER_SECOND = _PCM_RATE * 2  # 16-bit mono
_TEMPO = {"primary_low": 0.91, "primary_high": 0.96, "junior": 1.0, "senior_high": 1.03}


def spoken_math(sentence: str) -> str:
    """Chinese speech-only substitutions. Preserve original captions and source."""
    if not re.search(r"[\u4e00-\u9fff]", sentence):
        return sentence
    def read(match):
        expr = match.group(1)
        # Restrict rewriting to basic, complete expressions, not dates or units.
        expr = re.sub(r"\\(?:d?frac)\{(\d+)\}\{([1-9]\d*)\}",r"\2分之\1",expr)
        expr = re.sub(r"\\sqrt\{(\d+|[a-zA-Z])\}",r"根号\1",expr)
        expr = re.sub(r"(?<![0-9./])(\d+)/([1-9]\d*)(?![0-9./])",r"\2分之\1",expr)
        expr = re.sub(r"([a-zA-Z]|\d+)(?:\^\{?2\}?|²)",r"\1的平方",expr)
        if not re.fullmatch(r"[0-9a-zA-Z分之根号的平方+\-−×÷=≤≥. ]+",expr):
            return match.group(0)
        expr = re.sub(r"(^|[=+×÷≤≥])\s*[-−]",r"\1负",expr)
        return re.sub(r"(?<!\d)(\d+)([xyz])",r"\1乘\2",expr).translate(
            str.maketrans({"+":"加","−":"减","-":"减","×":"乘以","÷":"除以","=":"等于","≤":"小于等于","≥":"大于等于"}))
    if re.search(r"\^(\d{2,}|\{\d{2,}\})",sentence):
        return sentence
    return re.sub(r"(?<!\$)\$([^$\n]{1,80})\$(?!\$)",read,sentence)


def _pause(sentence: str, band: str, last: bool) -> bytes:
    # Keep trailing padding short. Thinking time belongs before the answer.
    seconds = 0.15
    if not last:
        seconds = {"primary_low": 0.32, "primary_high": 0.25,
                   "junior": 0.2, "senior_high": 0.15}.get(band, 0.15)
        if sentence.endswith(("？", "?")) or re.search("想一想|猜一猜|先预测|先暂停", sentence):
            seconds += 0.65 if band.startswith("primary") else 0.45
        elif re.search("别着急|容易混淆|再检查|常见错误|关键是|注意符号|两边同时|请观察", sentence):
            seconds += 0.25
        elif re.search("答对了|做得好|很棒", sentence):
            seconds += 0.1
        elif sentence.endswith(("；", ";")):
            seconds *= 0.7
        elif re.search("注意|关键是|因此|所以|总结", sentence):
            seconds += 0.12
    return bytes(round(_PCM_RATE * seconds) * 2)

_SENTENCE_END = re.compile(r"(?<=[。！？；!?])|(?<=[.;])\s+")

#: Readability budget per caption cue, in "CJK-equivalent" units (wide glyph = 1,
#: Latin/ASCII ≈ 0.5). ~40 units is about two lines at the Narration component's
#: 38px font; longer sentences are split so they do not cover the lower half.
CUE_MAX_UNITS = 40
#: A cue shorter than this is merged into a neighbour so it does not flash.
CUE_MIN_FRAMES = 36
#: Clause punctuation kept with the preceding clause when splitting.
_CLAUSE_SPLIT = re.compile(r"(?<=[，、,;；:：—])\s*")


@dataclass
class NarrationLine:
    id: str
    text: str


@dataclass
class Clip:
    text: str
    frames: int
    captions: list[tuple[int, str]]
    audio: bytes | None = None
    #: Word/phrase speech marks relative to the clip start, in frames:
    #: ``{"at": int, "end": int, "text": str}``. When the TTS can report real
    #: word boundaries they are used; otherwise marks are estimated from captions.
    marks: list[dict[str, object]] = field(default_factory=list)
    source: str = ""


def narration_profile():
    """Use an opaque settings revision, never credentials or endpoint URLs."""
    try:
        from deeptutor.services.config.provider_runtime import resolve_tts_runtime_config
        config = resolve_tts_runtime_config()
    except Exception:
        return "default", ""
    fields = ("provider_name", "model", "voice", "speed", "resource_id", "language",
              "instructions", "response_format", "sample_rate", "base_url")
    values = [str(getattr(config, k, "") or "") for k in fields]
    from deeptutor.services.voice import _math_speak_from_settings
    values.extend(["speech-v4", str(_math_speak_from_settings())])
    revision = hashlib.sha256(json.dumps(values).encode()).hexdigest()
    return revision, values[0]


def narration_status(clips, provider):
    sources = sorted({(c.source or "unknown") if c.audio else "silent" for c in clips.values()})
    degraded = not sources or "silent" in sources or bool(provider and sources != [provider])
    return {"sources": sources, "degraded": degraded}



def _lang(language: str) -> str:
    return "zh" if language.startswith("zh") else "en"


#: Word/chunk tokeniser for estimated speech marks: CJK characters one by one,
#: Latin/number runs as words, every other visible character on its own.
_MARK_TOKEN = re.compile(r"[A-Za-z0-9]+(?:[.,'][A-Za-z0-9]+)*|[\u4e00-\u9fff]|[^\s]")


def _mark_tokens(text: str) -> list[str]:
    return [m.group(0) for m in _MARK_TOKEN.finditer(str(text or ""))]


def _normalize_marks(raw: object, total_frames: int) -> list[dict[str, object]]:
    """Clamp raw marks to the clip window, keeping them ordered and non-empty."""
    if not isinstance(raw, list):
        return []
    limit = max(1, int(total_frames or 1))
    out: list[dict[str, object]] = []
    last_at = -1
    for item in raw:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        try:
            at = int(item.get("at"))
            end = int(item.get("end"))
        except (TypeError, ValueError):
            continue
        if not text:
            continue
        at = max(0, min(limit - 1, at))
        end = max(at + 1, min(limit, end))
        if at < last_at:
            at = last_at
            end = max(at + 1, end)
            end = min(limit, end)
        if at >= limit:
            break
        out.append({"at": at, "end": max(at + 1, min(limit, end)), "text": text})
        last_at = at
    return out


def marks_from_captions(
    captions: list[tuple[int, str]], total_frames: int
) -> list[dict[str, object]]:
    """Estimate per-token speech marks inside each caption window.

    Used by providers that only return audio (and by the silent estimate path).
    The timing is proportional to CJK-equivalent character weight, mirroring
    ``split_captions`` so subtitles and word highlights agree.
    """
    if not captions:
        return []
    total = max(1, int(total_frames or 1))
    out: list[dict[str, object]] = []
    for index, (start, text) in enumerate(captions):
        end_bound = captions[index + 1][0] if index + 1 < len(captions) else total
        start = max(0, min(total - 1, int(start)))
        end_bound = max(start + 1, min(total, int(end_bound)))
        tokens = _mark_tokens(text)
        if not tokens:
            continue
        weights = [max(0.5, _cue_units(tok)) for tok in tokens]
        total_weight = sum(weights) or 1.0
        window = max(1, end_bound - start)
        cursor = float(start)
        for token_index, (token, weight) in enumerate(zip(tokens, weights)):
            at = int(round(cursor))
            cursor += window * weight / total_weight
            if token_index >= len(tokens) - 1:
                end = end_bound
            else:
                end = max(at + 1, int(round(cursor)))
            out.append({"at": max(0, min(total - 1, at)), "end": max(at + 1, min(total, end)), "text": token})
    return _normalize_marks(out, total)


def estimate(text: str, language: str) -> Clip:
    """Silent clip: captions spaced by an average speaking rate."""
    rate = _CHARS_PER_SECOND[_lang(language)]
    at, captions = 0.0, []
    for sentence in (s.strip() for s in _SENTENCE_END.split(text)):
        if sentence:
            captions.append((round(at * FPS), sentence))
            at += len(sentence) / rate
    captions = captions or [(0, text)]
    frames = max(1, math.ceil(at * FPS))
    return Clip(text, frames, captions, marks=marks_from_captions(captions, frames))


async def speak(text: str, voice: str) -> Clip:
    import edge_tts

    audio = bytearray()
    captions: list[tuple[int, str]] = []
    word_marks: list[dict[str, object]] = []
    spoken = spoken_math(text)
    async for chunk in edge_tts.Communicate(spoken, voice).stream():
        if chunk["type"] == "audio":
            audio += chunk["data"]
        elif chunk["type"] == "SentenceBoundary":
            captions.append((round(chunk["offset"] / _TICKS_PER_SECOND * FPS), chunk["text"]))
        elif chunk["type"] == "WordBoundary":
            text_piece = str(chunk.get("text") or "").strip()
            if text_piece:
                at = round(float(chunk.get("offset") or 0) / _TICKS_PER_SECOND * FPS)
                dur = round(float(chunk.get("duration") or 0) / _TICKS_PER_SECOND * FPS)
                word_marks.append({"at": at, "end": at + max(1, dur), "text": text_piece})
    if not audio:
        raise RuntimeError("edge-tts returned no audio")
    frames = math.ceil(len(audio) / _MP3_BYTES_PER_SECOND * FPS)
    if spoken != text:
        captions = split_captions([(0, text)], frames)
        word_marks = []
    captions = captions or [(0, text)]
    marks = _normalize_marks(word_marks, frames) or marks_from_captions(captions, frames)
    return Clip(text, frames, captions, bytes(audio), marks=marks)


def _configured_voice(language: str) -> str | None:
    """The Edge voice chosen in Settings > Text-to-Speech, when it speaks this language."""
    try:
        from deeptutor.services.config.provider_runtime import resolve_tts_runtime_config

        config = resolve_tts_runtime_config()
    except Exception:
        return None
    voice = getattr(config, "voice", "") or ""
    if getattr(config, "provider_name", "") != "edge" or not voice:
        return None
    # Compare against the lesson's own language, not ``_lang``: that collapses
    # every non-Chinese language to "en", so a French lesson would reject a
    # configured ``fr-FR`` voice and accept an ``en-US`` one instead.
    base = (language or "").strip().lower().replace("_", "-").split("-", 1)[0]
    return voice if base and voice.lower().startswith(f"{base}-") else None


def _settings_provider() -> str | None:
    """The Settings TTS provider when it is configured and is not Edge (``speak`` covers Edge)."""
    if not shutil.which("ffmpeg"):
        return None
    try:
        from deeptutor.services.config.provider_runtime import resolve_tts_runtime_config

        provider = getattr(resolve_tts_runtime_config(), "provider_name", "") or ""
    except Exception:
        return None
    return provider if provider and provider != "edge" else None


async def _ffmpeg(args: list[str], data: bytes) -> bytes:
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-v",
        "error",
        *args,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )  # nosec B603 - fixed argv
    try:
        out, err = await asyncio.wait_for(proc.communicate(data), timeout=60)
    except (TimeoutError, asyncio.CancelledError):
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
        raise
    if proc.returncode != 0 or not out:
        raise RuntimeError(f"ffmpeg failed: {err.decode(errors='ignore')[:200]}")
    return out


async def speak_with_settings(text: str, grade_band: str = "") -> Clip:
    """Speak ``text`` with the Settings TTS provider, one request per sentence.

    Providers return different containers (mp3, wav, opus, pcm...) and few report word or
    sentence timings, so each sentence is decoded to PCM: its length is the exact
    caption offset, and the joined clip is re-encoded as the mp3 the player expects.
    """
    from deeptutor.services.voice import synthesize_speech
    from deeptutor.services.voice.audio import _parse_pcm_content_type

    sentences = [s.strip() for s in _SENTENCE_END.split(text) if s.strip()]
    if not sentences:
        raise RuntimeError("the TTS provider returned no audio")
    gate = asyncio.Semaphore(2)

    async def synth(sentence: str) -> bytes:
        async with gate:
            audio, content_type = await synthesize_speech(spoken_math(sentence), strip_markdown=True)
            pcm_format = _parse_pcm_content_type(content_type)
            input_args = []
            if pcm_format is not None:
                rate, channels = pcm_format
                input_args = ["-f", "s16le", "-ar", str(rate), "-ac", str(channels)]
            return await _ffmpeg(
                [
                    *input_args,
                    "-i",
                    "pipe:0",
                    *(["-af", f"atempo={_TEMPO[grade_band]}"]
                      if _TEMPO.get(grade_band, 1) != 1 else []),
                    "-f",
                    "s16le",
                    "-ar",
                    str(_PCM_RATE),
                    "-ac",
                    "1",
                    "pipe:1",
                ],
                audio,
            )

    # Stop queued work before fallback. gather alone lets siblings keep spending quota.
    tasks = {s: asyncio.create_task(synth(s)) for s in dict.fromkeys(sentences)}
    try:
        await asyncio.gather(*tasks.values())
    finally:
        for task in tasks.values():
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks.values(), return_exceptions=True)
    decoded_clips = [tasks[s].result() for s in sentences]
    pcm = bytearray()
    captions: list[tuple[int, str]] = []
    ends = []
    for sentence, decoded in zip(sentences, decoded_clips):
        if not decoded or len(decoded) % 2:
            raise RuntimeError("missing or incomplete decoded speech")
        captions.append((round(len(pcm) / _PCM_BYTES_PER_SECOND * FPS), sentence))
        pcm += decoded
        ends.append(round(len(pcm) / _PCM_BYTES_PER_SECOND * FPS))
        pcm += _pause(sentence, grade_band, len(ends) == len(sentences))
    if not captions:
        raise RuntimeError("the TTS provider returned no audio")
    mp3 = await _ffmpeg(
        [
            "-f",
            "s16le",
            "-ar",
            str(_PCM_RATE),
            "-ac",
            "1",
            "-i",
            "pipe:0",
            "-b:a",
            "64k",
            "-f",
            "mp3",
            "pipe:1",
        ],
        bytes(pcm),
    )
    frames = math.ceil(len(pcm) / _PCM_BYTES_PER_SECOND * FPS)
    # Keep pauses in the audio and caption clock, but never stretch a word into them.
    marks = []
    for (start, sentence), end in zip(captions, ends):
        for mark in marks_from_captions([(0, sentence)], max(1, end - start)):
            marks.append({**mark, "at": start + mark["at"], "end": start + mark["end"]})
    return Clip(text, frames, captions, mp3, marks=marks)


async def narrate(
    lines: list[NarrationLine], language: str, cache: dict[str, Clip] | None = None,
    *, grade_band: str = "", first_id: str = "", on_first=None,
) -> dict[str, Clip]:
    """Record every line; ``cache`` keeps clips across retries of the same lesson."""
    cache = {} if cache is None else cache
    voiced = importlib.util.find_spec("edge_tts") is not None
    voice = _configured_voice(language) or VOICES[_lang(language)]
    provider = _settings_provider()
    gate = asyncio.Semaphore(_PARALLEL)
    # Circuit breaker for a misconfigured/unentitled settings TTS provider:
    # fail once, log once, then use the Edge fallback for the rest of this
    # lesson instead of retrying the same doomed request on every scene.
    settings_provider_ok = True

    async def one(text: str) -> Clip:
        nonlocal settings_provider_ok
        if text not in cache:
            clip = None
            if provider and settings_provider_ok:
                async with gate:
                    if settings_provider_ok:
                        try:
                            clip = await asyncio.wait_for(
                                (speak_with_settings(text, grade_band) if grade_band else speak_with_settings(text)),
                                SPEAK_TIMEOUT_S * 2,
                            )
                            clip.source = provider
                        except Exception as exc:  # fall back to Edge for this line
                            if settings_provider_ok:
                                settings_provider_ok = False
                                logger.warning(
                                    "video lesson narration via %s failed; "
                                    "using Edge TTS fallback for this lesson: %s",
                                    provider,
                                    type(exc).__name__,
                                )
            if clip is None and voiced:
                async with gate:
                    try:
                        clip = await asyncio.wait_for(speak(text, voice), SPEAK_TIMEOUT_S)
                        clip.source = "edge"
                    except Exception as exc:  # the service is best effort; captions remain
                        logger.warning("video lesson narration failed: %s", type(exc).__name__)
            # 只缓存真正带音频的 clip：TTS 瞬时失败时回退的是“估算时长”的
            # 无声 clip，若把它写进 cache，后续修复轮会一直复用静音版本。
            if clip is not None and clip.audio:
                cache[text] = clip
                return clip
            return estimate(text, language)
        return cache[text]

    first = next((line.text for line in lines if first_id and line.id == first_id), None)
    texts = dict.fromkeys(([first] if first else []) + [line.text for line in lines])

    async def deliver(text):
        clip = await one(text)
        if text == first and clip.audio and on_first:
            try:
                await on_first(clip)
            except Exception:
                logger.debug("Opening preview unavailable")
        return clip

    tasks = [asyncio.create_task(deliver(text)) for text in texts]
    try:
        clips = dict(zip(texts, await asyncio.gather(*tasks)))
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return {line.id: clips[line.text] for line in lines}


def _is_wide(ch: str) -> bool:
    c = ord(ch)
    return (
        0x1100 <= c <= 0x115F
        or 0x2E80 <= c <= 0x9FFF
        or 0xAC00 <= c <= 0xD7A3
        or 0xF900 <= c <= 0xFAFF
        or 0xFE30 <= c <= 0xFE4F
        or 0xFF00 <= c <= 0xFFEF
    )


def _cue_units(text: str) -> float:
    return sum(1.0 if _is_wide(ch) else 0.5 for ch in text)


def _join_clauses(left: str, right: str) -> str:
    if not left:
        return right
    if not right:
        return left
    if _is_wide(left[-1]) or _is_wide(right[0]):
        return left + right
    return f"{left} {right}"


def _clauses(text: str) -> list[str]:
    return [part for part in (p.strip() for p in _CLAUSE_SPLIT.split(text)) if part]


def _split_piece(piece: str, max_units: float) -> list[str]:
    out: list[str] = []
    while _cue_units(piece) > max_units:
        used = 0.0
        cut = 0
        for index, ch in enumerate(piece):
            weight = 1.0 if _is_wide(ch) else 0.5
            if used + weight > max_units:
                break
            used += weight
            cut = index + 1
        cut = max(1, cut)
        head = piece[:cut]
        space = head.rfind(" ")
        if space >= max(1, cut // 2):
            cut = space
        out.append(piece[:cut].strip())
        piece = piece[cut:].lstrip()
    if piece:
        out.append(piece)
    return [part for part in out if part]


def _pack_clauses(text: str, max_units: float) -> list[str]:
    pieces: list[str] = []
    buffer = ""
    for clause in _clauses(text) or [text]:
        if not buffer:
            buffer = clause
        elif _cue_units(buffer) + _cue_units(clause) <= max_units:
            buffer = _join_clauses(buffer, clause)
        else:
            pieces.append(buffer)
            buffer = clause
    if buffer:
        pieces.append(buffer)
    packed: list[str] = []
    for piece in pieces:
        packed.extend(_split_piece(piece, max_units))
    return packed


def _merge_to_budget(pieces: list[str], max_pieces: int) -> list[str]:
    while len(pieces) > max_pieces and len(pieces) > 1:
        costs = [_cue_units(a) + _cue_units(b) for a, b in zip(pieces, pieces[1:])]
        index = min(range(len(costs)), key=costs.__getitem__)
        pieces[index:index + 2] = [_join_clauses(pieces[index], pieces[index + 1])]
    return pieces


def split_captions(
    captions: list[tuple[int, str]], total_frames: int
) -> list[tuple[int, str]]:
    """Split sentence-level captions into short, readable cues.

    The TTS layer stores one duration per whole line, so each cue's share of the
    parent window is distributed by character weight. This mirrors the narration
    pace closely enough (± a few hundred ms) and keeps the burned-in caption to
    1–2 lines instead of a 4–6 line block over the lower half of the slide.

    Pure and deterministic: no TTS, no IO.
    """
    if not captions:
        return []
    result: list[tuple[int, str]] = []
    for index, (start, text) in enumerate(captions):
        end = (
            captions[index + 1][0]
            if index + 1 < len(captions)
            else max(total_frames, start + 1)
        )
        window = max(1, end - start)
        pieces = _pack_clauses(text, CUE_MAX_UNITS)
        pieces = _merge_to_budget(pieces, max(1, window // CUE_MIN_FRAMES))
        if len(pieces) <= 1:
            result.append((start, text))
            continue
        weights = [max(0.5, _cue_units(piece)) for piece in pieces]
        total_weight = sum(weights)
        cursor = start
        for piece_index, piece in enumerate(pieces):
            result.append((cursor, piece))
            if piece_index >= len(pieces) - 1:
                continue
            remaining = end - cursor
            minimum_rest = CUE_MIN_FRAMES * (len(pieces) - piece_index - 1)
            duration = round(window * weights[piece_index] / total_weight)
            duration = max(
                CUE_MIN_FRAMES,
                min(duration, max(CUE_MIN_FRAMES, remaining - minimum_rest)),
            )
            cursor += max(1, duration)
    # Keep starts strictly increasing: the renderer picks the last cue whose `at`
    # is <= the current frame, so equal starts would hide the earlier piece.
    normalized: list[tuple[int, str]] = []
    last = -1
    for at, text in result:
        if total_frames > 0 and last >= total_frames - 1:
            # More cues than available frames: retain the words on the last cue.
            normalized[-1] = (last, normalized[-1][1] + " " + text)
            continue
        if total_frames > 0:
            remaining = len(result) - len(normalized)
            at = min(at, total_frames - remaining)
        at = max(at, last + 1)
        normalized.append((at, text))
        last = at
    return normalized


def voice_module(clips: dict[str, Clip]) -> str:
    """The ``voice.ts`` the kit imports: text, length, captions and inline audio per scene."""
    data = {}
    for key, clip in clips.items():
        captions = split_captions(clip.captions, clip.frames)
        entry: dict = {
            "text": clip.text,
            "frames": clip.frames,
            "captions": [{"at": at, "text": text} for at, text in captions],
        }
        if clip.marks:
            entry["marks"] = [
                {"at": int(mark["at"]), "end": int(mark["end"]), "text": str(mark["text"])}
                for mark in clip.marks
                if isinstance(mark, dict)
            ]
        if clip.audio:
            entry["src"] = "data:audio/mpeg;base64," + base64.b64encode(clip.audio).decode()
        data[key] = entry
    return "export const VOICE = " + json.dumps(data, ensure_ascii=False) + ";\n"


def clips_from_voice_module(source: str) -> dict[str, Clip]:
    """Parse a ``voice.ts`` module back into ``Clip`` objects (for partial rebuilds).

    Reuses the already recorded audio of unchanged scenes so a single-scene edit
    only pays for the changed line's TTS. Malformed input returns an empty map.
    """
    text = str(source or "").strip()
    marker = "export const VOICE ="
    if not text.startswith(marker):
        return {}
    payload = text[len(marker):].strip().rstrip(";").strip()
    try:
        data = json.loads(payload)
    except (json.JSONDecodeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    clips: dict[str, Clip] = {}
    for key, entry in data.items():
        if not isinstance(entry, dict):
            continue
        audio: bytes | None = None
        src = str(entry.get("src") or "")
        if src.startswith("data:audio/") and ";base64," in src:
            try:
                audio = base64.b64decode(src.split(";base64,", 1)[1])
            except Exception:  # noqa: BLE001 — bad audio means regenerate this line later
                audio = None
        captions: list[tuple[int, str]] = []
        for cue in entry.get("captions") or []:
            if not isinstance(cue, dict):
                continue
            try:
                at = int(cue.get("at") or 0)
            except (TypeError, ValueError):
                at = 0
            captions.append((at, str(cue.get("text") or "")))
        marks: list[dict[str, object]] = []
        raw_marks = entry.get("marks")
        if isinstance(raw_marks, list):
            for mark in raw_marks:
                if not isinstance(mark, dict):
                    continue
                try:
                    at = int(mark.get("at"))
                    end = int(mark.get("end"))
                except (TypeError, ValueError):
                    continue
                text_piece = str(mark.get("text") or "").strip()
                if not text_piece or at < 0 or end <= at:
                    continue
                marks.append({"at": at, "end": end, "text": text_piece})
        try:
            frames = int(entry.get("frames") or 0)
        except (TypeError, ValueError):
            frames = 0
        text_val = str(entry.get("text") or "")
        clips[str(key)] = Clip(
            text=text_val,
            frames=frames,
            captions=captions or [(0, text_val)],
            audio=audio,
            marks=marks,
        )
    return clips


__all__ = [
    "CUE_MAX_UNITS",
    "CUE_MIN_FRAMES",
    "Clip",
    "NarrationLine",
    "VOICES",
    "clips_from_voice_module",
    "estimate",
    "marks_from_captions",
    "narrate",
    "speak",
    "speak_with_settings",
    "split_captions",
    "voice_module",
]
