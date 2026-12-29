"""Doubao Speech HTTP v3, separate from Volcengine Ark.

Wire references (checked 2026-09-17):
https://www.volcengine.com/docs/6561/1598757 (TTS SSE)
https://www.volcengine.com/docs/6561/1631584 (ASR Base64 uploads)
https://www.volcengine.com/docs/6561/2608628 (ASR languages/timestamps)

AgentPlan 套餐模式（2026-11-14，真机实测）：
连接 base_url 带 ``/plan``（如 ``https://openspeech.bytedance.com/api/v3/plan``）
即切套餐端点——同一个 Ark 密钥当 X-Api-Key 用，不吃语音资源包、只扣套餐额度。
- TTS: POST {base}/tts/unidirectional（HTTP 非流式，逐行 JSON ``{"code":..,"data":"<b64>"}``；
  资源 ID 实测开通的是 ``seed-tts-2.0``，speaker 必须是 2.0 音色，1.0 音色会回
  55000000 "resource ID is mismatched with speaker related resource"）。
- STT: wss {base}/sauc/bigmodel_async（sauc 大模型流式识别的 one-shot 用法，
  帧协议 4 字节头 + gzip 载荷、结果累积语义；资源 ID ``volc.seedasr.sauc.duration``
  实测可通，完整转写在 ``result.text``，utterances 带 definite 词级时间戳）。
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import json
import logging
import math
import struct
from collections.abc import AsyncGenerator
from typing import Any
from uuid import uuid4
from zlib import decompressobj

import httpx

from ..audio import normalize_wav, pcm_to_wav
from ..base import (
    BaseSTTAdapter,
    BaseTTSAdapter,
    PLAYBACK_SAMPLE_RATE,
    TranscriptCue,
    VoiceProviderError,
    VoiceProviderTimeout,
    join_audio_path,
)
from ..config import STTConfig, TTSConfig

logger = logging.getLogger(__name__)

# sauc 大模型识别帧协议常量（与 voice_gateway/asr.py 同协议）
_SAUC_PROTOCOL_VERSION = 0x1
_SAUC_HEADER_SIZE = 0x1
_SAUC_SERIALIZATION_NONE = 0x0
_SAUC_SERIALIZATION_JSON = 0x1
_SAUC_COMPRESSION_GZIP = 0x1
_SAUC_MSG_FULL_CLIENT_REQUEST = 0x1
_SAUC_MSG_AUDIO_ONLY_REQUEST = 0x2
_SAUC_MSG_FULL_SERVER_RESPONSE = 0x9
_SAUC_MSG_ERROR = 0xF
_SAUC_FLAG_NO_SEQUENCE = 0x0
_SAUC_FLAG_LAST_NO_SEQUENCE = 0x2


def _is_plan(config: TTSConfig | STTConfig) -> bool:
    """连接 base_url 带 /plan 即套餐模式（AgentPlan 派生时写这个后缀）。"""
    from urllib.parse import urlsplit
    return "plan" in urlsplit(config.base_url or "").path.split("/")


def _sauc_header(message_type: int, flags: int, serialization: int, compression: int) -> bytes:
    return bytes([
        (_SAUC_PROTOCOL_VERSION << 4) | _SAUC_HEADER_SIZE,
        (message_type << 4) | flags,
        (serialization << 4) | compression,
        0x00,
    ])


def _sauc_gzip(data: bytes) -> bytes:
    import gzip as _gzip

    body = _gzip.compress(data, compresslevel=6)
    return struct.pack(">I", len(body)) + body


def _sauc_parse(data: bytes) -> dict | None:
    """解析服务端帧：{body, is_last} / {error} / None。"""
    if len(data) < 8:
        return None
    message_type = (data[1] >> 4) & 0xF
    flags = data[1] & 0xF
    compression = data[2] & 0xF
    offset = (data[0] & 0xF) * 4
    if message_type == _SAUC_MSG_ERROR:
        try:
            code = struct.unpack(">I", data[offset:offset + 4])[0]
            offset += 4
            size = struct.unpack(">I", data[offset:offset + 4])[0]
            offset += 4
            return {"error": f"{code}: {data[offset:offset + size].decode('utf-8', 'replace')}"}
        except (struct.error, IndexError):
            return {"error": "malformed error frame"}
    if message_type != _SAUC_MSG_FULL_SERVER_RESPONSE:
        return None
    if flags in (0x1, 0x3):
        offset += 4
    if len(data) < offset + 4:
        return None
    size = struct.unpack(">I", data[offset:offset + 4])[0]
    offset += 4
    payload = data[offset:offset + size]
    if compression == _SAUC_COMPRESSION_GZIP and payload:
        payload = decompressobj(16 + 15).decompress(payload)
    text = payload.decode("utf-8", "replace")
    if not text:
        return None
    try:
        return {"body": json.loads(text), "is_last": flags == 0x3}
    except ValueError:
        return None


def _headers(config: TTSConfig | STTConfig, resource: str) -> dict[str, str]:
    if not config.api_key or config.api_key == "***":
        raise VoiceProviderError("Configure a Volcengine Speech API key or legacy access token.")
    headers = {
        **config.extra_headers,
        "Content-Type": "application/json",
        "X-Api-Resource-Id": resource,
        "X-Api-Request-Id": str(uuid4()),
    }
    # ASR and TTS legacy protocols deliberately spell the application header differently.
    if config.app_id:
        headers["X-Api-App-Id" if isinstance(config, TTSConfig) else "X-Api-App-Key"] = (
            config.app_id
        )
        headers["X-Api-Access-Key"] = config.api_key
    else:
        headers["X-Api-Key"] = config.api_key
    return headers


def _provider_message(event: dict[str, Any]) -> str:
    """Extract a short provider error message without echoing request secrets."""
    msg = event.get("message")
    if isinstance(msg, str) and msg.strip():
        return msg.strip()[:500]
    err = event.get("error")
    if isinstance(err, dict):
        nested = err.get("message")
        if isinstance(nested, str) and nested.strip():
            return nested.strip()[:500]
    return ""


def _failure(
    code: object, config: TTSConfig | STTConfig, *, message: str = ""
) -> VoiceProviderError:
    code = str(code) if str(code).isdigit() else "invalid status"
    hint = str(message or "")
    if (
        "AgentPlanDeductNotEnabled" in hint
        or "Agent Plan deduction is not enabled" in hint
    ):
        return VoiceProviderError(
            "Volcengine AgentPlan 语音套餐抵扣未开启（AgentPlanDeductNotEnabled）。"
            "请在火山方舟控制台主账号的 Agent Plan 计费/抵扣设置中开启套餐抵扣后再试。"
        )
    # Do not echo provider response bodies: gateways can echo credentials or input text.
    return VoiceProviderError(
        f"Volcengine Speech request failed (code {code}). "
        "Check the Speech credentials, resource entitlement, model and voice."
    )


class VolcengineTTSAdapter(BaseTTSAdapter):
    async def synthesize(self, text: str, config: TTSConfig) -> tuple[bytes, str]:
        if not config.voice:
            raise VoiceProviderError("Choose a Volcengine speaker ID for this model version.")
        fmt = config.response_format or "mp3"
        if fmt not in {"mp3", "wav", "pcm", "ogg_opus"}:
            raise VoiceProviderError("Volcengine TTS supports mp3, wav, pcm, or ogg_opus.")
        if config.sample_rate not in {8000, 16000, 22050, 24000, 32000, 44100, 48000}:
            raise VoiceProviderError("Unsupported Volcengine TTS sample rate.")
        params = {"format": "pcm" if fmt == "wav" else fmt, "sample_rate": config.sample_rate}
        if config.speed is not None:
            if not math.isfinite(config.speed) or not 0.5 <= config.speed <= 2:
                raise VoiceProviderError("Volcengine speech speed must be between 0.5 and 2.")
            params["speech_rate"] = round((config.speed - 1) * 100)
        req = {"text": text, "speaker": config.voice, "audio_params": params}
        additions: dict[str, Any] = {}
        if config.language:
            additions["explicit_language"] = config.language
        if config.instructions:
            additions["context_texts"] = [config.instructions]
        if additions:
            req["additions"] = json.dumps(additions, ensure_ascii=False)
        headers = _headers(config, config.resource_id or config.model)
        if _is_plan(config):
            return await self._synthesize_plan(text, req, config, headers, fmt)
        url = join_audio_path(config.base_url, "tts/unidirectional/sse")
        chunks: list[bytes] = []
        complete = False
        try:
            async with asyncio.timeout(config.request_timeout):
                async with httpx.AsyncClient(timeout=config.request_timeout) as client:
                    async with client.stream(
                        "POST",
                        url,
                        headers=headers,
                        json={"user": {"uid": "deeptutor"}, "req_params": req},
                    ) as response:
                        if response.status_code >= 400:
                            raise _failure(response.status_code, config)
                        async for line in response.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            event = json.loads(line[5:].strip())
                            if not isinstance(event, dict):
                                raise VoiceProviderError("Malformed Volcengine TTS event.")
                            code = event.get("code")
                            if code not in (0, 20000000):
                                raise _failure(code, config)
                            if event.get("data"):
                                chunks.append(base64.b64decode(event["data"], validate=True))
                            if code == 20000000:
                                complete = True
                                break
        except (httpx.HTTPError, TimeoutError) as exc:
            raise VoiceProviderError("Volcengine TTS connection failed or timed out.") from exc
        except (ValueError, TypeError, binascii.Error) as exc:
            raise VoiceProviderError("Malformed Volcengine TTS audio response.") from exc
        if not complete:
            raise VoiceProviderError("Volcengine TTS stream ended before synthesis completed.")
        audio = b"".join(chunks)
        if not audio:
            raise VoiceProviderError("Volcengine TTS returned empty audio.")
        if fmt == "wav":
            return pcm_to_wav(audio, config.sample_rate), "audio/wav"
        return audio, {
            "mp3": "audio/mpeg",
            "pcm": f"audio/pcm;rate={config.sample_rate};channels=1",
            "ogg_opus": "audio/ogg",
        }[fmt]

    def stream_pcm(
        self, text: str, config: TTSConfig
    ) -> AsyncGenerator[bytes, None] | None:
        """Stream mono PCM16LE at PLAYBACK_SAMPLE_RATE for streamed playback.

        AgentPlan uses a non-streaming /plan endpoint, so it returns None and
        the existing complete-audio synthesis path handles it unchanged.
        """
        if _is_plan(config):
            return None
        return self._stream_pcm_sse(text, config)

    async def _stream_pcm_sse(
        self, text: str, config: TTSConfig
    ) -> AsyncGenerator[bytes, None]:
        if not config.voice:
            raise VoiceProviderError("Choose a Volcengine speaker ID for this model version.")
        params: dict[str, Any] = {
            "format": "pcm",
            "sample_rate": PLAYBACK_SAMPLE_RATE,
        }
        if config.speed is not None:
            if not math.isfinite(config.speed) or not 0.5 <= config.speed <= 2:
                raise VoiceProviderError("Volcengine speech speed must be between 0.5 and 2.")
            params["speech_rate"] = round((config.speed - 1) * 100)
        req: dict[str, Any] = {"text": text, "speaker": config.voice, "audio_params": params}
        additions: dict[str, Any] = {}
        if config.language:
            additions["explicit_language"] = config.language
        if config.instructions:
            additions["context_texts"] = [config.instructions]
        if additions:
            req["additions"] = json.dumps(additions, ensure_ascii=False)
        headers = _headers(config, config.resource_id or config.model)
        url = join_audio_path(config.base_url, "tts/unidirectional/sse")
        deadline = asyncio.get_running_loop().time() + config.request_timeout
        pending = b""
        received_audio = False
        complete = False
        try:
            async with (
                httpx.AsyncClient(timeout=config.request_timeout) as client,
                contextlib.AsyncExitStack() as stack,
            ):
                # Keep the deadline on upstream reads, not on a slow downstream consumer.
                async with asyncio.timeout_at(deadline):
                    response = await stack.enter_async_context(
                        client.stream(
                            "POST",
                            url,
                            headers=headers,
                            json={"user": {"uid": "deeptutor"}, "req_params": req},
                        )
                    )
                if response.status_code >= 400:
                    raise _failure(response.status_code, config)
                lines = response.aiter_lines()
                while True:
                    async with asyncio.timeout_at(deadline):
                        line = await anext(lines, None)
                    if line is None:
                        break
                    if not line.startswith("data:"):
                        continue
                    event = json.loads(line[5:].strip())
                    if not isinstance(event, dict):
                        raise VoiceProviderError("Malformed Volcengine TTS event.")
                    code = event.get("code")
                    if code not in (0, 20000000):
                        raise _failure(code, config)
                    if event.get("data"):
                        chunk = base64.b64decode(event["data"], validate=True)
                        if chunk:
                            received_audio = True
                            data = pending + chunk
                            sample_end = len(data) - len(data) % 2
                            pending = data[sample_end:]
                            if sample_end:
                                yield data[:sample_end]
                    if code == 20000000:
                        complete = True
                        break
        except (httpx.TimeoutException, TimeoutError) as exc:
            raise VoiceProviderTimeout() from exc
        except httpx.HTTPError as exc:
            raise VoiceProviderError("Volcengine TTS connection failed.") from exc
        except (ValueError, TypeError, binascii.Error) as exc:
            raise VoiceProviderError("Malformed Volcengine TTS audio response.") from exc
        if not complete:
            raise VoiceProviderError("Volcengine TTS stream ended before synthesis completed.")
        if pending:
            raise VoiceProviderError("Incomplete Volcengine TTS PCM sample.")
        if not received_audio:
            raise VoiceProviderError("Volcengine TTS returned empty audio.")

    async def _synthesize_plan(
        self,
        text: str,
        req: dict[str, Any],
        config: TTSConfig,
        headers: dict[str, str],
        fmt: str,
    ) -> tuple[bytes, str]:
        """套餐 TTS：HTTP 非流式 {base}/tts/unidirectional，响应逐行 JSON
        ``{"code":..,"data":"<base64 音频>"}``（成功码 0 / 20000000）。

        资源 ID 实测开通 seed-tts-2.0（1.0 资源在套餐上未授权，45000030）；
        speaker 必须用 2.0 音色，1.0 音色回 55000000。
        """
        headers = dict(headers)
        headers["X-Api-Resource-Id"] = config.resource_id or "seed-tts-2.0"
        url = join_audio_path(config.base_url, "tts/unidirectional")
        chunks: list[bytes] = []
        try:
            async with asyncio.timeout(config.request_timeout):
                async with httpx.AsyncClient(timeout=config.request_timeout) as client:
                    response = await client.post(
                        url,
                        headers=headers,
                        json={"user": {"uid": "deeptutor"}, "req_params": req},
                    )
                    if response.status_code >= 400:
                        # 45000030=资源未授权、45000010=密钥无效——都归到连接修复提示
                        detail = response.text[:2000] if response.text else ""
                        raise _failure(response.status_code, config, message=detail)
                    # 响应可能是单对象 JSON，也可能是多行（chunked 逐对象）
                    body = response.text
                    got_code = None
                    for line in body.splitlines() or [body]:
                        line = line.strip()
                        if not line or line.startswith("event:"):
                            continue
                        if line.startswith("data:"):
                            line = line[5:].strip()
                        if not line:
                            continue
                        try:
                            event = json.loads(line)
                        except ValueError:
                            continue
                        if not isinstance(event, dict):
                            continue
                        code = event.get("code", event.get("header", {}).get("code") if isinstance(event.get("header"), dict) else None)
                        if code in (0, 20000000):
                            got_code = code
                        elif code is not None:
                            raise _failure(code, config, message=_provider_message(event))
                        if event.get("data"):
                            chunks.append(base64.b64decode(event["data"], validate=True))
                    if got_code is None and not chunks:
                        raise _failure("no audio in response", config)
        except (httpx.HTTPError, TimeoutError) as exc:
            raise VoiceProviderError("Volcengine TTS connection failed or timed out.") from exc
        except (ValueError, TypeError, binascii.Error) as exc:
            raise VoiceProviderError("Malformed Volcengine TTS audio response.") from exc
        audio = b"".join(chunks)
        if not audio:
            raise VoiceProviderError("Volcengine TTS returned empty audio.")
        if fmt == "wav":
            return pcm_to_wav(audio, config.sample_rate), "audio/wav"
        return audio, {
            "mp3": "audio/mpeg",
            "pcm": f"audio/pcm;rate={config.sample_rate};channels=1",
            "ogg_opus": "audio/ogg",
        }[fmt]


class VolcengineSTTAdapter(BaseSTTAdapter):
    async def _recognize(self, audio: bytes, config: STTConfig) -> dict:
        if not audio:
            raise VoiceProviderError("No audio data to transcribe.")
        audio = await normalize_wav(audio)
        if _is_plan(config):
            return await self._recognize_plan(audio, config)
        # 火山引擎已下线 1.0 极速版（volc.bigasr.auc_turbo），2.0 录音文件识别
        # 沿用同一 flash 接口，仅 resource_id 换为 volc.seedasr.auc。
        headers = _headers(config, config.resource_id or "volc.seedasr.auc")
        headers["X-Api-Sequence"] = "-1"
        payload: dict[str, Any] = {
            "user": {"uid": "deeptutor"},
            "audio": {
                "data": base64.b64encode(audio).decode("ascii"),
                "format": "wav",
                "rate": 16000,
                "bits": 16,
                "channel": 1,
            },
            "request": {"model_name": config.model, "show_utterances": True},
        }
        if config.language:
            payload["audio"]["language"] = config.language
        try:
            async with httpx.AsyncClient(timeout=config.request_timeout) as client:
                response = await client.post(
                    join_audio_path(config.base_url, "auc/bigmodel/recognize/flash"),
                    headers=headers,
                    json=payload,
                )
            if response.status_code >= 400:
                raise _failure(response.status_code, config)
            code = response.headers.get("X-Api-Status-Code")
            if code == "20000003":  # Valid silent audio: an empty transcript is success.
                return {"text": "", "utterances": []}
            if code != "20000000":
                raise _failure(code or "missing status", config)
            data = response.json()
        except (httpx.HTTPError, TimeoutError) as exc:
            raise VoiceProviderError("Volcengine STT connection failed or timed out.") from exc
        except ValueError as exc:
            raise VoiceProviderError("Malformed Volcengine STT response.") from exc
        result = data.get("result") if isinstance(data, dict) else None
        if not isinstance(result, dict) or not isinstance(result.get("text"), str):
            raise VoiceProviderError("Volcengine STT response has no transcript.")
        return result

    async def _recognize_plan(self, audio: bytes, config: STTConfig) -> dict:
        """套餐 STT：one-shot sauc 大模型识别，wss {base}/sauc/bigmodel_async。

        帧协议：4 字节头 + gzip 载荷；结果累积——服务端每帧回从头到现在的
        result.text，最后一帧（is_last）的 result.text 即完整转写。实测
        资源 volc.seedasr.sauc.duration 在套餐上已开通（2026-11-14，完整
        中文句子转写正确）。
        """
        import websockets

        wss_url = (config.base_url or "").replace("https://", "wss://").rstrip("/") \
            + "/sauc/bigmodel_async"
        resource = config.resource_id or "volc.seedasr.sauc.duration"
        request_id = uuid4().hex
        headers = {
            "X-Api-Resource-Id": resource,
            "X-Api-Request-Id": request_id,
            "X-Api-Connect-Id": request_id,
            "X-Api-Sequence": "-1",
            "X-Api-Key": config.api_key or "",
        }
        full_request: dict[str, Any] = {
            "user": {"uid": "deeptutor"},
            "audio": {"format": "pcm", "codec": "raw", "rate": 16000, "bits": 16,
                      "channel": 1, "language": config.language or "zh-CN"},
            "request": {
                "model_name": "bigmodel",
                "enable_itn": True,
                "enable_punc": True,
                "enable_ddc": False,
                "result_type": "full",
                "show_utterances": True,
            },
        }
        # 上游 _recognize 已 normalize_wav——输入保证是 16k s16 mono WAV 容器
        import io as _io
        import wave as _wave

        try:
            with _wave.open(_io.BytesIO(audio), "rb") as w:
                pcm = w.readframes(w.getnframes())
        except Exception as exc:  # noqa: BLE001 — 容器解析失败直接报错（不该发生）
            raise VoiceProviderError("Volcengine STT (plan): unexpected audio container.") from exc
        chunk = 6400  # 200ms @16k s16 mono

        async def _run() -> dict:
            text = ""
            utterances: list[dict] = []
            async with websockets.connect(wss_url, additional_headers=headers,
                                          max_size=None) as ws:
                await ws.send(_sauc_header(_SAUC_MSG_FULL_CLIENT_REQUEST,
                                           _SAUC_FLAG_NO_SEQUENCE,
                                           _SAUC_SERIALIZATION_JSON,
                                           _SAUC_COMPRESSION_GZIP)
                              + _sauc_gzip(json.dumps(full_request, ensure_ascii=False).encode()))
                async def _pump() -> None:
                    for i in range(0, len(pcm), chunk):
                        await ws.send(_sauc_header(_SAUC_MSG_AUDIO_ONLY_REQUEST,
                                                   _SAUC_FLAG_NO_SEQUENCE,
                                                   _SAUC_SERIALIZATION_NONE,
                                                   _SAUC_COMPRESSION_GZIP)
                                      + _sauc_gzip(pcm[i:i + chunk]))
                        await asyncio.sleep(0.02)
                    await ws.send(_sauc_header(_SAUC_MSG_AUDIO_ONLY_REQUEST,
                                               _SAUC_FLAG_LAST_NO_SEQUENCE,
                                               _SAUC_SERIALIZATION_NONE,
                                               _SAUC_COMPRESSION_GZIP)
                                  + _sauc_gzip(b""))
                pump = asyncio.create_task(_pump())
                try:
                    while True:
                        raw = await asyncio.wait_for(ws.recv(), timeout=config.request_timeout)
                        if not isinstance(raw, bytes):
                            continue
                        parsed = _sauc_parse(raw)
                        if parsed is None:
                            continue
                        if "error" in parsed:
                            raise VoiceProviderError(
                                "Volcengine STT (plan) request failed: " + parsed["error"][:120])
                        body = parsed["body"]
                        result = body.get("result") if isinstance(body, dict) else None
                        if isinstance(result, dict):
                            if isinstance(result.get("text"), str):
                                text = result["text"]
                                if not parsed["is_last"]:
                                    from ..partials import preview
                                    preview(text)
                            rows = result.get("utterances")
                            if isinstance(rows, list):
                                utterances = rows
                        if parsed["is_last"]:
                            break
                finally:
                    pump.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await pump
            return {"text": text, "utterances": utterances}

        try:
            async with asyncio.timeout(config.request_timeout * 2):
                return await _run()
        except VoiceProviderError:
            raise
        except (httpx.HTTPError, TimeoutError, OSError) as exc:
            raise VoiceProviderError("Volcengine STT connection failed or timed out.") from exc

    async def transcribe(
        self,
        audio: bytes,
        config: STTConfig,
        *,
        filename="audio.webm",
        content_type="application/octet-stream",
    ) -> str:
        return (await self._recognize(audio, config))["text"].strip()

    async def transcribe_cues(
        self,
        audio: bytes,
        config: STTConfig,
        *,
        filename="audio.webm",
        content_type="application/octet-stream",
    ) -> list[TranscriptCue]:
        result = await self._recognize(audio, config)
        cues = []
        for row in result.get("utterances") or []:
            if not isinstance(row, dict) or not isinstance(row.get("text"), str):
                continue
            try:
                start, end = float(row["start_time"]) / 1000, float(row["end_time"]) / 1000
            except (KeyError, ValueError, TypeError):
                continue
            if math.isfinite(start) and math.isfinite(end) and 0 <= start <= end:
                cues.append(TranscriptCue(start, end, row["text"]))
        return cues or (
            [TranscriptCue(0, 0, result["text"].strip(), timed=False)]
            if result["text"].strip()
            else []
        )
