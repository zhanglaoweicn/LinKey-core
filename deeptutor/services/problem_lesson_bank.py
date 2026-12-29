"""题目视频课件公共题库：生成前查询、生成后贡献。

题目课件（``content_type=problem``）和知识点微课不同：它讲的是**某一道具体
题目**，所以云端题库不能用 ``card_id/kp_id`` 匹配，而要用题目指纹：

* ``question_hash``：规范化题干的精确 hash（``canonical_question_hash``）；
* ``figure_hash``：原题配图 hash；有图题必须一致，防止同题干不同图误用；
* ``template_key``：数字归一化签名，只作为元数据/候选，不直接复用视频。

本模块的所有网络调用都是 best-effort：
* 生成前查询失败 → 返回 ``None``，继续正常生成；
* 生成后贡献失败 → 吞掉异常/日志，不影响本地课件播放。

注意（防漂移）：本模块是**客户端 SDK**；服务端校验规则的唯一事实源是
``scripts/problem_lesson_bank.py``（被 serve_cloud_lessons.py /
cloud_factory_worker.py 共用）。两版共享的规则——题干 digest、
template_key、MAX_QUESTION_CHARS、MAX_LESSON_HTML_BYTES、meta 字段
白名单——由 ``scripts/test_problem_lesson_bank_consistency.py`` 锁定，
改动任一侧前请先运行该测试。
"""

from __future__ import annotations

import asyncio
import base64
import logging
import os
from pathlib import Path
from typing import Any

from deeptutor.runtime.home import get_runtime_home
from deeptutor.services.question_text import (
    canonical_question_hash,
    extract_question_text,
    question_template_key,
)

logger = logging.getLogger(__name__)

#: 云端接受的单节课件 HTML 上限（自包含播放器通常 1–3 MB）。
MAX_LESSON_HTML_BYTES = 12 * 1024 * 1024


def cloud_base(base_url: str | None = None) -> str:
    from deeptutor.services.cloud_access import cloud_lessons_base

    return cloud_lessons_base(base_url)


#: 客户端默认上传令牌：云端开启 CLOUDFACTORY_ALLOW_UPLOAD_TOKEN=1 且配置
#: 同名 FACTORY_UPLOAD_TOKEN 时，桌面端题目课件才能自动同步到公共题库。
#: 它是公开客户端凭证（非管理员令牌，只允许提交经校验/自动审核的题目课件），
#: 可在部署侧轮换环境变量；客户端优先读 env / 运行时 home 覆盖文件。
_DEFAULT_PROBLEM_UPLOAD_TOKEN = "linkey-problem-upload-20261218"


def upload_token(explicit: str | None = None) -> str:
    """可选上传令牌：服务端配置后客户端需带同一 token。"""
    if explicit is not None and str(explicit).strip():
        return str(explicit).strip()
    env = (
        os.environ.get("CLOUD_PROBLEM_UPLOAD_TOKEN", "").strip()
        or os.environ.get("FACTORY_UPLOAD_TOKEN", "").strip()
    )
    if env:
        return env
    try:
        path = get_runtime_home() / "cloud_problem_upload_token.txt"
        if path.is_file():
            token = path.read_text(encoding="utf-8").strip()
            if token:
                return token
    except OSError:
        pass
    return _DEFAULT_PROBLEM_UPLOAD_TOKEN


#: Must match video_lesson/meta.py's question field cap so both sides hash
#: exactly the same text for very long (reading-comprehension) questions.
MAX_QUESTION_CHARS = 3000


def question_digest(question: str) -> str:
    text = extract_question_text(str(question or ""))[:MAX_QUESTION_CHARS]
    return canonical_question_hash(text) if text.strip() else ""


def template_key(question: str) -> str:
    text = extract_question_text(str(question or ""))[:MAX_QUESTION_CHARS]
    return question_template_key(text) if text.strip() else ""


def _safe_lesson_id(lesson_id: str) -> str:
    return str(lesson_id or "").replace(":", "_").replace("/", "_")


def validate_remote_problem_lesson(
    question: str,
    figure_hash: str,
    payload: Any,
) -> tuple[dict[str, Any] | None, str]:
    """本地复核云端返回的题目课件，避免坏索引/篡改响应直接播放。"""
    if not isinstance(payload, dict) or not payload.get("hit"):
        return None, "not-hit"
    lesson = payload.get("lesson")
    if not isinstance(lesson, dict):
        return None, "missing-lesson"
    if str(lesson.get("content_type") or "problem") != "problem":
        return None, "not-problem-lesson"
    local_hash = question_digest(question)
    if not local_hash:
        return None, "empty-question"
    remote_hash = str(payload.get("question_hash") or lesson.get("question_hash") or "").strip()
    if remote_hash and remote_hash != local_hash:
        return None, "hash-mismatch"
    stored_figure = str(lesson.get("figure_hash") or payload.get("figure_hash") or "").strip()
    query_figure = str(figure_hash or "").strip()
    # 有图题必须图一致；两边任一有图而另一边没有也拒绝，避免播放缺图/错图讲解。
    if stored_figure or query_figure:
        if stored_figure != query_figure:
            return None, "figure-hash-mismatch"
    lesson_id = str(lesson.get("lesson_id") or "").strip()
    if not lesson_id:
        return None, "missing-lesson-id"
    # Derive the player path from the validated lesson id instead of trusting
    # server-supplied paths (prevents cross-lesson/query redirection).
    player_path = f"/v1/lessons/{_safe_lesson_id(lesson_id)}/player"
    base = str(payload.get("_base_url") or "").strip().rstrip("/")

    def _int(value: Any, default: int = 0) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    return {
        "hit": True,
        "match": "exact",
        "source": "question_bank",
        "no_generation": True,
        "lesson_id": lesson_id,
        "title": str(lesson.get("title") or ""),
        "subject": str(lesson.get("subject") or ""),
        "grade": str(lesson.get("grade") or ""),
        "duration_s": _int(lesson.get("duration_s")),
        "content_type": "problem",
        "question_hash": local_hash,
        "figure_hash": stored_figure,
        "player_path": player_path,
        "player_url": (base + player_path) if base else player_path,
        "lesson": lesson,
        "meta": payload.get("meta") if isinstance(payload.get("meta"), dict) else {},
    }, "ok"


async def lookup_problem_lesson(
    question: str,
    *,
    figure_hash: str = "",
    base_url: str | None = None,
    timeout_s: float = 1.5,
    client: Any = None,
) -> dict[str, Any] | None:
    """Query the cloud problem lesson bank by exact canonical question hash."""
    text = extract_question_text(str(question or ""))
    digest = question_digest(text)
    base = cloud_base(base_url)
    if not digest or not base:
        return None
    payload: dict[str, str] = {
        "question_text": text[:MAX_QUESTION_CHARS],
        "question_hash": digest,
    }
    if str(figure_hash or "").strip():
        payload["figure_hash"] = str(figure_hash).strip()[:64]
    own_client = False
    try:
        if client is None:
            import httpx

            client = httpx.AsyncClient(timeout=timeout_s)
            own_client = True
        try:
            # POST 避免长中文题干 percent-encode 后超过网关 URL 长度上限。
            response = await asyncio.wait_for(
                client.post(f"{base}/v1/problem-lessons/resolve", json=payload),
                timeout=timeout_s + 0.2,
            )
        except Exception as exc:  # noqa: BLE001 — cloud miss must not block generation
            logger.info("cloud problem lesson lookup unavailable: %s", str(exc)[:120])
            return None
        if getattr(response, "status_code", 0) != 200:
            return None
        try:
            data = response.json()
        except Exception:  # noqa: BLE001
            return None
        if not isinstance(data, dict):
            return None
        data = dict(data)
        data["_base_url"] = base
        result, reason = validate_remote_problem_lesson(text, figure_hash, data)
        if result is None:
            if reason not in ("not-hit",):
                logger.warning("cloud problem lesson rejected locally: %s", reason)
            return None
        return result
    finally:
        if own_client and client is not None:
            try:
                await client.aclose()
            except Exception:  # noqa: BLE001
                pass


def prepare_problem_contribution(
    artifacts_dir: Path,
    *,
    question: str = "",
    figure_hash: str = "",
) -> dict[str, Any] | None:
    """Build the upload payload from local lesson artifacts; None if not eligible."""
    artifacts = Path(artifacts_dir)
    meta_path = artifacts / "meta.json"
    html_path = artifacts / "lesson.html"
    if not (meta_path.is_file() and html_path.is_file()):
        return None
    try:
        import json as _json

        meta = _json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(meta, dict):
        return None
    # 只贡献题目课件；知识点微课由云端工厂统一维护，避免两类索引混在一起。
    if str(meta.get("content_type") or "").strip().lower() != "problem":
        return None
    question_text = str(question or meta.get("question") or "").strip()[:MAX_QUESTION_CHARS]
    if not question_text:
        return None
    digest = question_digest(question_text)
    if not digest:
        return None
    try:
        html_bytes = html_path.read_bytes()
    except OSError:
        return None
    if not html_bytes or len(html_bytes) > MAX_LESSON_HTML_BYTES:
        return None
    fig = str(figure_hash or meta.get("figure_hash") or "").strip()[:64]
    enriched_meta = dict(meta)
    enriched_meta["question"] = question_text[:3000]
    enriched_meta["content_type"] = "problem"
    enriched_meta["question_hash"] = digest
    enriched_meta["template_key"] = template_key(question_text)[:400]
    if fig:
        enriched_meta["figure_hash"] = fig
    else:
        enriched_meta.pop("figure_hash", None)
    return {
        "question_text": question_text,
        "question_hash": digest,
        "figure_hash": fig,
        "template_key": enriched_meta["template_key"],
        "meta": enriched_meta,
        "lesson_html": base64.b64encode(html_bytes).decode("ascii"),
    }


async def contribute_problem_lesson(
    artifacts_dir: Path,
    *,
    question: str = "",
    figure_hash: str = "",
    base_url: str | None = None,
    timeout_s: float = 12.0,
    client: Any = None,
    token: str | None = None,
) -> dict[str, Any] | None:
    """Upload a generated problem lesson to the cloud bank (best-effort)."""
    base = cloud_base(base_url)
    if not base:
        return None
    payload = prepare_problem_contribution(
        artifacts_dir, question=question, figure_hash=figure_hash
    )
    if payload is None:
        return None
    headers = {"Content-Type": "application/json"}
    upload_tok = upload_token(token)
    if upload_tok:
        headers["X-Upload-Token"] = upload_tok
    own_client = False
    try:
        if client is None:
            import httpx

            client = httpx.AsyncClient(timeout=timeout_s)
            own_client = True
        try:
            response = await asyncio.wait_for(
                client.post(
                    f"{base}/v1/problem-lessons/contribute",
                    json=payload,
                    headers=headers,
                ),
                timeout=timeout_s + 0.5,
            )
        except Exception as exc:  # noqa: BLE001 — upload is background/best-effort
            logger.info("cloud problem lesson upload unavailable: %s", str(exc)[:120])
            return None
        if getattr(response, "status_code", 0) != 200:
            detail = ""
            try:
                detail = str(response.text or "")[:200]
            except Exception:  # noqa: BLE001
                detail = ""
            logger.warning(
                "cloud problem lesson upload rejected (%s): %s",
                getattr(response, "status_code", "?"),
                detail,
            )
            return None
        try:
            data = response.json()
        except Exception:  # noqa: BLE001
            return {}
        return data if isinstance(data, dict) else {}
    finally:
        if own_client and client is not None:
            try:
                await client.aclose()
            except Exception:  # noqa: BLE001
                pass
