"""URL 抓取入库（plan-2026-12-11-kb-ask-linlaoshi.md 任务 B3）。

服务层纯逻辑：URL 校验、Content-Type 裁决、抓取落盘（大小上限/超时）。
端点本体是薄适配（fastapi 不在本测试 venv，端点冒烟在阶段 D 手工做）。
"""

import httpx
import pytest

from deeptutor.services.kb_fetch import (
    decide_fetch_storage,
    fetch_url_to_file,
    validate_fetch_url,
)


def test_validate_fetch_url_accepts_http_https():
    assert validate_fetch_url("https://example.com/lesson") == "https://example.com/lesson"
    assert validate_fetch_url("http://example.com/a?b=1").startswith("http://")


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/x",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "not-a-url",
        "",
    ],
)
def test_validate_fetch_url_rejects_non_http_schemes(url):
    with pytest.raises(ValueError):
        validate_fetch_url(url)


def test_decide_fetch_storage_routes_html_and_rejects_other_types():
    assert decide_fetch_storage("text/html; charset=utf-8") == ".html"
    assert decide_fetch_storage("application/xhtml+xml") == ".html"
    assert decide_fetch_storage("application/pdf") is None
    assert decide_fetch_storage("image/png") is None
    assert decide_fetch_storage("") is None


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_url_to_file_writes_html(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html><body>浮力单元</body></html>",
                              headers={"Content-Type": "text/html; charset=utf-8"})

    with _client(handler) as client:
        path, filename = fetch_url_to_file(
            "https://example.com/lesson", client=client, dest_dir=tmp_path
        )
    assert filename.endswith(".html")
    assert path.read_text(encoding="utf-8").find("浮力单元") != -1


def test_fetch_url_to_file_rejects_non_html(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"%PDF-1.4",
                              headers={"Content-Type": "application/pdf"})

    with _client(handler) as client:
        with pytest.raises(ValueError, match="网页"):
            fetch_url_to_file("https://example.com/a.pdf", client=client, dest_dir=tmp_path)


def test_fetch_url_to_file_enforces_size_cap(tmp_path):
    big = b"<html>" + b"x" * (21 * 1024 * 1024)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=big, headers={"Content-Type": "text/html"})

    with _client(handler) as client:
        with pytest.raises(ValueError, match="太大"):
            fetch_url_to_file("https://example.com/big", client=client, dest_dir=tmp_path)


def test_fetch_url_to_file_rejects_http_error_status(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="nope", headers={"Content-Type": "text/html"})

    with _client(handler) as client:
        with pytest.raises(ValueError, match="404"):
            fetch_url_to_file("https://example.com/gone", client=client, dest_dir=tmp_path)
