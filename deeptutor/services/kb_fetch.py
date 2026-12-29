"""URL → 知识库 抓取入库的服务层（plan 任务 B3）。

学生把老师发的网页讲解/题库页收进「教材库」。端点
（api/routers/knowledge.py 的 fetch-url）是薄适配：校验 → 抓取 →
包成 UploadFile 复用现有 upload 管线（校验/索引/任务追踪全现成）。

边界：只收 text/html（含 xhtml），其余类型明确拒绝——PDF 等有
更合适的入口（资料架本地文件收进），网页抓取不做内容嗅探降级。
"""

from __future__ import annotations

import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

MAX_FETCH_BYTES = 20 * 1024 * 1024
FETCH_TIMEOUT = 30.0
_HTML_EXTENSIONS = (".html", ".xhtml")


def validate_fetch_url(url: str) -> str:
    """Accept only absolute http(s) URLs; raise ValueError otherwise.

    ``file://`` 与其它协议在服务端抓取语境下是读取本地资源/注入的通道，
    一律拒绝。
    """
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("URL is empty")
    scheme = urlparse(cleaned).scheme.lower()
    if scheme not in {"http", "https"}:
        raise ValueError(f"Only http(s) URLs are supported, got: {scheme or '(none)'}")
    return cleaned


def decide_fetch_storage(content_type: str) -> str | None:
    """Map a response Content-Type to a storage extension, or None.

    ``None`` means "not a webpage" — the caller answers 415.
    """
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime in {"text/html", "application/xhtml+xml"}:
        # xhtml 也落 .html 扩展名——下游解析按内容分流，不看扩展名细节。
        return ".html"
    return None


def fetch_url_to_file(
    url: str,
    *,
    client: httpx.Client | None = None,
    dest_dir: Path | str | None = None,
) -> tuple[Path, str]:
    """Fetch a webpage and write it to a temporary ``.html`` file.

    Returns ``(path, filename)``. Raises ``ValueError`` on non-HTML
    content, HTTP error status, or oversized responses — messages are
    phrased for a student-facing toast.
    """
    cleaned = validate_fetch_url(url)
    own_client = client is None
    if own_client:
        client = httpx.Client(follow_redirects=True, timeout=FETCH_TIMEOUT)
    try:
        response = client.get(cleaned)
    finally:
        if own_client:
            client.close()

    if response.status_code >= 400:
        raise ValueError(f"网页抓取失败（HTTP {response.status_code}），请确认链接可以打开")
    extension = decide_fetch_storage(response.headers.get("Content-Type", ""))
    if extension is None:
        raise ValueError("链接指向的不是网页（仅支持 HTML），PDF 等文件请从资料架收进")
    body = response.content or b""
    if len(body) > MAX_FETCH_BYTES:
        raise ValueError("网页太大（超过 20MB），换一个页面试试")

    parsed = urlparse(cleaned)
    stem = Path(parsed.path or "page").name or "page"
    stem = stem[:80] if stem.endswith(_HTML_EXTENSIONS) else f"{stem[:80]}"
    filename = f"{int(time.time())}-{stem}{extension}"

    dest = Path(dest_dir) if dest_dir is not None else Path(tempfile.gettempdir())
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / filename
    path.write_bytes(body)
    return path, filename
