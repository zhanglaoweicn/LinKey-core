"""Interactive teaching figures (Teachable Figures pilot integration).

A small, deterministic catalog of offline "predict → try → explain" figures
shipped with LinKey.  The catalog lives in ``knowledge/interactive_figures/``;
each entry points at a self-contained HTML file (no network requests) adapted
from Teachable Figures (MIT code / CC BY 4.0 content, attribution preserved in
``NOTICE.md``).

The service is deliberately fail-open: if the catalog or a file is missing or
invalid, lesson generation and playback continue without a figure.
"""

from __future__ import annotations

from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any
import uuid

_ENV_DIR = "LINKEY_INTERACTIVE_FIGURES_DIR"
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_MANIFEST_CACHE: dict[str, Any] = {"key": None, "data": None}
_SUBJECTS = ("math", "physics", "chemistry", "biology", "geography")

_FORBIDDEN_SCRIPT_PATTERNS = (
    re.compile(r"\bfetch\s*\("),
    re.compile(r"\bXMLHttpRequest\b"),
    re.compile(r"\bWebSocket\b"),
    re.compile(r"\bEventSource\b"),
    re.compile(r"\bsendBeacon\b"),
    re.compile(r"\bimportScripts\b"),
    re.compile(r"<script[^>]+\bsrc\s*=", re.IGNORECASE),
)


def figures_root(home: str | os.PathLike | None = None) -> Path | None:
    """Resolve ``knowledge/interactive_figures`` in dev or packaged layouts."""
    env = os.environ.get(_ENV_DIR, "").strip()
    if env:
        candidate = Path(env)
        if (candidate / "manifest.json").is_file():
            return candidate
    here = Path(__file__).resolve()
    # 开发模式的模块位于 <repo>/src-tauri/runtime/python/Lib/site-packages，
    # 比打包态多一级 src-tauri；多走两级才能在 data-home 工作目录下找到仓库
    # 根目录的 knowledge/interactive_figures。
    for _ in range(9):
        here = here.parent
        candidate = here / "knowledge" / "interactive_figures"
        if (candidate / "manifest.json").is_file():
            return candidate
    cwd_candidate = Path.cwd() / "knowledge" / "interactive_figures"
    if (cwd_candidate / "manifest.json").is_file():
        return cwd_candidate
    base = Path(home or os.environ.get("DEEPTUTOR_HOME") or ".")
    candidate = base / "knowledge" / "interactive_figures"
    if (candidate / "manifest.json").is_file():
        return candidate
    return None


def user_figures_root(home: str | os.PathLike | None = None) -> Path:
    """User-authored experiments live under ``<runtime-home>/data/experiments``.

    They are kept separate from the shipped catalog so upgrades never overwrite
    them and a broken user file cannot take down the bundled experiments.
    """
    try:
        from deeptutor.runtime.home import get_runtime_data_root

        base = get_runtime_data_root(home)
    except Exception:  # noqa: BLE001 — keep the service importable in isolation
        raw = home or os.environ.get("DEEPTUTOR_HOME") or "."
        base = Path(raw).expanduser().resolve() / "data"
    return Path(base) / "experiments"


def _read_manifest_file(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict) or not isinstance(data.get("figures"), list):
        return []
    return [
        item for item in data["figures"]
        if isinstance(item, dict) and _ID_RE.match(str(item.get("id") or ""))
    ]


def _manifest_stamp(path: Path | None) -> tuple[str, int, int] | None:
    if path is None:
        return None
    try:
        stat = path.stat()
    except OSError:
        return None
    return (str(path), int(stat.st_mtime_ns), int(stat.st_size))


def invalidate_manifest_cache() -> None:
    _MANIFEST_CACHE.update(key=None, data=None)


BUILTIN_CARDS = {
    "lever-balance": ("physics-044",),
    "lens-imaging": ("physics-020",),
    "ohm-circuit": ("physics-063", "physics-065"),
    "buoyancy": ("physics-037",),
    "quadratic-graph": ("math-064",),
    "acid-base-ph": ("chemistry-029",),
    "photosynthesis": ("biology-016", "biology-s016"),
}


def load_manifest(home: str | os.PathLike | None = None) -> dict[str, Any]:
    """Load the shipped catalog merged with user-authored experiments.

    mtime-cached; fail-open to the shipped catalog (or empty) on bad files.
    """
    bundled_root = figures_root(home)
    user_root = user_figures_root(home)
    bundled_path = bundled_root / "manifest.json" if bundled_root else None
    user_path = user_root / "manifest.json"
    cache_key = (_manifest_stamp(bundled_path), _manifest_stamp(user_path))
    if (
        _MANIFEST_CACHE.get("key") == cache_key
        and isinstance(_MANIFEST_CACHE.get("data"), dict)
    ):
        return _MANIFEST_CACHE["data"]

    bundled = _read_manifest_file(bundled_path) if bundled_path else []
    for item in bundled:
        item["_origin"] = "bundled"
        if not item.get("card_ids") and item["id"] in BUILTIN_CARDS:
            item["card_ids"] = list(BUILTIN_CARDS[item["id"]])
    bundled_ids = {str(item.get("id") or "") for item in bundled}

    user_items: list[dict[str, Any]] = []
    for item in _read_manifest_file(user_path):
        fid = str(item.get("id") or "")
        if not fid or fid in bundled_ids:
            continue
        item["_origin"] = "user"
        user_items.append(item)

    data = {
        "version": 1,
        "figures": bundled + user_items,
        "bundled_root": str(bundled_root) if bundled_root else "",
        "user_root": str(user_root),
    }
    _MANIFEST_CACHE.update(key=cache_key, data=data)
    return data


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _match_keywords(figure: dict[str, Any]) -> list[str]:
    return _string_list(figure.get("keywords"))


def _public_meta(figure: dict[str, Any], *, html_prefix: str = "") -> dict[str, Any]:
    payload = {
        "id": str(figure.get("id") or ""),
        "kind": str(figure.get("kind") or "experiment"),
        "title": str(figure.get("title") or ""),
        "subject": str(figure.get("subject") or ""),
        "grade": str(figure.get("grade") or ""),
        "description": str(figure.get("description") or ""),
        "model": str(figure.get("model") or ""),
        "controls": _string_list(figure.get("controls")),
        "card_ids": _string_list(figure.get("card_ids")),
        "objectives": _string_list(figure.get("objectives")),
        "misconceptions": _string_list(figure.get("misconceptions")),
        "textbook_refs": _string_list(figure.get("textbook_refs")),
        "readouts": _string_list(figure.get("readouts")),
        "keywords": _match_keywords(figure),
        "license": str(figure.get("license") or ""),
        "source_url": str(figure["source_url"])
        if "source_url" in figure
        else "https://github.com/ywEdAi/teachable-figures",
        "attribution": str(figure["attribution"])
        if "attribution" in figure
        else "Teachable Figures by ywEdAi",
        "custom": bool(figure.get("_origin") == "user" or figure.get("custom")),
    }
    if html_prefix:
        payload["html_url"] = f"{html_prefix.rstrip('/')}/{payload['id']}/html"
    return payload


def list_figures(
    *,
    subject: str = "",
    grade: str = "",
    card_id: str = "",
    query: str = "",
    home: str | os.PathLike | None = None,
    html_prefix: str = "",
) -> list[dict[str, Any]]:
    subject = str(subject or "").strip().lower()
    grade = str(grade or "").strip()
    card_id = str(card_id or "").strip()
    needle = str(query or "").strip().lower()
    out: list[dict[str, Any]] = []
    for figure in load_manifest(home).get("figures", []):
        if subject and str(figure.get("subject") or "").lower() != subject:
            continue
        if grade and grade not in str(figure.get("grade") or ""):
            continue
        if card_id and card_id not in (figure.get("card_ids") or []):
            continue
        if needle:
            haystack = " ".join(
                [
                    str(figure.get("title") or ""),
                    str(figure.get("description") or ""),
                    " ".join(_match_keywords(figure)),
                ]
            ).lower()
            if needle not in haystack:
                continue
        out.append(_public_meta(figure, html_prefix=html_prefix))
    return out


def figure_by_id(
    figure_id: str,
    *,
    home: str | os.PathLike | None = None,
    html_prefix: str = "",
) -> dict[str, Any] | None:
    fid = str(figure_id or "").strip()
    if not _ID_RE.match(fid):
        return None
    for figure in load_manifest(home).get("figures", []):
        if figure.get("id") == fid:
            return _public_meta(figure, html_prefix=html_prefix)
    return None


def match_figure(
    card: dict[str, Any] | None = None,
    *,
    card_id: str = "",
    title: str = "",
    definition: str = "",
    subject: str = "",
    home: str | os.PathLike | None = None,
    html_prefix: str = "",
) -> dict[str, Any] | None:
    """Pick the best figure for a knowledge card.

    Exact ``card_ids`` always win; otherwise a subject-scoped keyword match on
    the title/definition is required (no subject-wide fallback).
    """
    card = card if isinstance(card, dict) else {}
    card_id = str(card_id or card.get("id") or "").strip()
    title = str(title or card.get("title") or "").strip()
    definition = str(definition or card.get("definition") or "").strip()
    subject = str(subject or card.get("subject") or "").strip().lower()
    text = f"{title} {definition}".lower()
    figures = load_manifest(home).get("figures", [])
    if card_id:
        for figure in figures:
            if card_id in (figure.get("card_ids") or []):
                return _public_meta(figure, html_prefix=html_prefix)
    if not text.strip():
        return None
    best: tuple[int, dict[str, Any]] | None = None
    for figure in figures:
        fig_subject = str(figure.get("subject") or "").strip().lower()
        if subject and fig_subject and subject != fig_subject:
            continue
        keywords = _match_keywords(figure)
        hits = sum(1 for keyword in keywords if keyword.lower() in text)
        if hits <= 0:
            continue
        score = hits
        if title and any(keyword.lower() in title.lower() for keyword in keywords):
            score += 2
        if best is None or score > best[0]:
            best = (score, figure)
    return _public_meta(best[1], html_prefix=html_prefix) if best else None


def figure_file(
    figure_id: str,
    *,
    home: str | os.PathLike | None = None,
) -> Path | None:
    fid = str(figure_id or "").strip()
    if not _ID_RE.match(fid):
        return None
    manifest = load_manifest(home)
    for figure in manifest.get("figures", []):
        if figure.get("id") != fid:
            continue
        if figure.get("_origin") == "user":
            root = Path(manifest.get("user_root") or user_figures_root(home))
        else:
            root = figures_root(home)
            if root is None:
                return None
        name = str(figure.get("file") or "").strip()
        if not name or "/" in name or "\\" in name or name.startswith("."):
            return None
        candidate = (root / name).resolve()
        if root.resolve() not in candidate.parents:
            return None
        return candidate if candidate.is_file() else None
    return None


def figure_meta_for_lesson(
    lesson_meta: dict[str, Any] | None,
    *,
    card: dict[str, Any] | None = None,
    home: str | os.PathLike | None = None,
    html_prefix: str = "/api/knowledge-cards/interactive-figures",
) -> dict[str, Any] | None:
    """Resolve the interactive figure attached to a lesson (meta or card)."""
    meta = lesson_meta if isinstance(lesson_meta, dict) else {}
    attached = meta.get("interactive_figure")
    figure_id = ""
    if isinstance(attached, dict):
        figure_id = str(attached.get("id") or "")
    elif isinstance(attached, str):
        figure_id = attached
    if figure_id:
        found = figure_by_id(figure_id, home=home, html_prefix=html_prefix)
        if found is not None:
            return found
    card_view = dict(card or {})
    if not card_view:
        card_view = {
            "id": meta.get("card_id") or "",
            "title": meta.get("title") or "",
            "subject": meta.get("subject") or "",
        }
    return match_figure(card_view, home=home, html_prefix=html_prefix)


class _ResourceScanner(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.external: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name.lower() not in {"src", "href", "poster", "action", "data"}:
                continue
            url = str(value or "").strip()
            if not url:
                continue
            lower = url.lower()
            if lower.startswith(("http://", "https://", "//")):
                # SVG namespace declarations are not network fetches.
                if lower == "http://www.w3.org/2000/svg":
                    continue
                self.external.append(f"{tag}[{name}]={url[:120]}")


def validate_figure_html(raw: bytes, fid: str = "?") -> list[str]:
    """Validate raw offline experiment HTML bytes (empty list = valid)."""
    errors: list[str] = []
    if not (4_000 <= len(raw) <= 2_500_000):
        errors.append(f"{fid}: unexpected size {len(raw)}")
    try:
        html = raw.decode("utf-8")
    except UnicodeDecodeError:
        return [f"{fid}: not UTF-8"]
    lower = html.lower()
    if "<!doctype html" not in lower and "<html" not in lower:
        errors.append(f"{fid}: missing html document")
    if 'name="viewport"' not in lower and "name='viewport'" not in lower:
        errors.append(f"{fid}: missing viewport meta")
    for marker in ("data-part=", "data-zh=", "<button"):
        if marker not in lower:
            errors.append(f"{fid}: missing interactive marker {marker}")
    for label, pattern in (
        ("fetch", r"\bfetch\s*\("),
        ("XMLHttpRequest", r"\bXMLHttpRequest\b"),
        ("WebSocket", r"\bWebSocket\b"),
        ("EventSource", r"\bEventSource\b"),
        ("sendBeacon", r"\bsendBeacon\b"),
        ("importScripts", r"\bimportScripts\b"),
    ):
        if re.search(pattern, html):
            errors.append(f"{fid}: unexpected network-capable API {label}")
    if re.search(r"<script[^>]+\bsrc\s*=", html, re.IGNORECASE):
        errors.append(f"{fid}: external script src is not allowed")
    scanner = _ResourceScanner()
    try:
        scanner.feed(html)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"{fid}: html parse failed ({exc})")
    if scanner.external:
        errors.append(f"{fid}: external resource(s): {', '.join(scanner.external[:3])}")
    return errors


def validate_figure(
    figure: dict[str, Any],
    *,
    home: str | os.PathLike | None = None,
) -> list[str]:
    """Return a list of validation errors for one figure (empty = valid)."""
    fid = str(figure.get("id") or "?")
    path = figure_file(fid, home=home)
    if path is None:
        return [f"{fid}: html file missing"]
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return [f"{fid}: unreadable ({exc})"]
    return validate_figure_html(raw, fid)


def validate_catalog(home: str | os.PathLike | None = None) -> list[str]:
    errors: list[str] = []
    for figure in load_manifest(home).get("figures", []):
        errors.extend(validate_figure(figure, home=home))
    return errors


def _clean_list(value: Any, *, limit: int = 12, item_limit: int = 120) -> list[str]:
    out: list[str] = []
    for item in _string_list(value):
        text = item[:item_limit]
        if text and text not in out:
            out.append(text)
        if len(out) >= limit:
            break
    return out


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def save_user_figure(
    payload: dict[str, Any],
    *,
    home: str | os.PathLike | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """Validate and persist a locally authored experiment.

    Returns ``(public_meta, errors)``; ``public_meta`` is ``None`` on failure.
    The HTML is stored under ``<runtime-home>/data/experiments`` and merged
    into the catalog on the next listing without touching the shipped files.
    """
    if not isinstance(payload, dict):
        return None, ["请求内容格式不正确"]
    errors: list[str] = []
    fid = str(payload.get("id") or "").strip().lower()
    if fid and not _ID_RE.match(fid):
        return None, ["实验编号只能使用小写字母、数字、- 和 _，且以字母或数字开头"]
    manifest = load_manifest(home)
    existing_ids = {str(item.get("id") or "") for item in manifest.get("figures", [])}
    if not fid:
        fid = "custom-" + uuid.uuid4().hex[:8]
        while fid in existing_ids:
            fid = "custom-" + uuid.uuid4().hex[:8]
    bundled_ids = {
        str(item.get("id") or "")
        for item in manifest.get("figures", [])
        if item.get("_origin") != "user"
    }
    if fid in bundled_ids:
        return None, [f"实验编号 {fid} 与内置实验冲突，请换一个编号"]

    title = str(payload.get("title") or "").strip()
    if not title:
        errors.append("请填写实验名称")
    elif len(title) > 120:
        errors.append("实验名称不能超过 120 个字符")
    subject = str(payload.get("subject") or "").strip().lower()
    if subject not in _SUBJECTS:
        errors.append("请选择学科（数学/物理/化学/生物/地理）")
    raw_html = payload.get("html")
    if not isinstance(raw_html, str) or not raw_html.strip():
        errors.append("请上传或粘贴实验 HTML")
    else:
        encoded = raw_html.encode("utf-8")
        if len(encoded) > 2_500_000:
            errors.append("HTML 文件不能超过 2.5 MB")
        else:
            errors.extend(validate_figure_html(encoded, fid))
    if errors:
        return None, errors

    assert isinstance(raw_html, str)
    entry = {
        "id": fid,
        "kind": "experiment",
        "title": title,
        "subject": subject,
        "grade": str(payload.get("grade") or "").strip()[:40] or "跨学段",
        "description": str(payload.get("description") or "").strip()[:600],
        "file": f"{fid}.html",
        "card_ids": [],
        "keywords": _clean_list(payload.get("keywords")),
        "model": str(payload.get("model") or "").strip()[:80] or "custom_interactive_model",
        "controls": _clean_list(payload.get("controls")),
        "objectives": _clean_list(payload.get("objectives")),
        "misconceptions": _clean_list(payload.get("misconceptions")),
        "textbook_refs": _clean_list(payload.get("textbook_refs")),
        "readouts": _clean_list(payload.get("readouts")),
        "license": "用户自制 · 本地",
        "source_url": "",
        "attribution": "本地新增",
        "custom": True,
    }
    root = user_figures_root(home)
    try:
        root.mkdir(parents=True, exist_ok=True)
        (root / entry["file"]).write_text(raw_html, encoding="utf-8")
        existing = _read_manifest_file(root / "manifest.json")
        merged: list[dict[str, Any]] = []
        replaced = False
        for item in existing:
            if item.get("id") == fid:
                merged.append(entry)
                replaced = True
            else:
                merged.append(item)
        if not replaced:
            merged.append(entry)
        _write_json_atomic(root / "manifest.json", {"version": 1, "figures": merged})
    except OSError as exc:
        return None, [f"保存失败：{exc}"]
    invalidate_manifest_cache()
    return _public_meta(entry), []


def delete_user_figure(
    figure_id: str,
    *,
    home: str | os.PathLike | None = None,
) -> bool:
    """Delete one locally authored experiment (bundled entries are read-only)."""
    fid = str(figure_id or "").strip()
    if not _ID_RE.match(fid):
        return False
    root = user_figures_root(home)
    path = root / "manifest.json"
    existing = _read_manifest_file(path)
    kept: list[dict[str, Any]] = []
    removed: dict[str, Any] | None = None
    for item in existing:
        if item.get("id") == fid:
            removed = item
        else:
            kept.append(item)
    if removed is None:
        return False
    try:
        _write_json_atomic(path, {"version": 1, "figures": kept})
        target = root / str(removed.get("file") or f"{fid}.html")
        if target.resolve().parent == root.resolve() and target.is_file():
            target.unlink()
    except OSError:
        return False
    invalidate_manifest_cache()
    return True


def _storage_shim() -> str:
    """Memory localStorage shim for sandboxed iframes (no same-origin access)."""
    return (
        "<script data-lk-storage-shim>"
        "(function(){"
        "try{void window.localStorage;return;}catch(e){}"
        "try{var m={};"
        "Object.defineProperty(window,'localStorage',{configurable:true,value:{"
        "getItem:function(k){k=String(k);return Object.prototype.hasOwnProperty.call(m,k)?m[k]:null;},"
        "setItem:function(k,v){m[String(k)]=String(v);},"
        "removeItem:function(k){delete m[String(k)];},"
        "clear:function(){m={};},"
        "key:function(i){var ks=Object.keys(m);return i>=0&&i<ks.length?ks[i]:null;},"
        "get length(){return Object.keys(m).length;}"
        "}});"
        "}catch(e){}"
        "})();</script>"
    )


def _embed_style() -> str:
    """Make an embedded experiment operable in the app iframe.

    The standalone pages repeat the title/description already shown by the
    outer experiment page, and their own two-column breakpoint (960px for the
    Teachable Figures shell, 980px for the LinkTutor experiments) is wider than
    the iframe, which pushes every slider/button below the fold. Inside the
    app we hide the duplicated header, bring the controls column back at a
    narrower breakpoint, and let the iframe own the vertical space.
    """
    return (
        "<style data-lk-experiment-embed>"
        ".bar,.skip,.intro,.wrap>header,.pane-more{display:none!important}"
        ".wrap{max-width:none!important;padding:10px 14px 18px!important}"
        "@media(min-width:700px) and (min-height:480px){"
        ".lesson{display:grid!important;grid-template-columns:minmax(0,1fr) minmax(300px,380px)!important;height:100dvh!important}"
        ".lesson>.panel{display:block!important;grid-column:2!important;grid-row:1!important;"
        "overflow-y:auto!important;overscroll-behavior:contain;background:var(--surface);border-left:1px solid var(--line)}"
        ".lesson>.figure-pane{grid-column:1!important;grid-row:1!important;margin:0!important;"
        "border-radius:0!important;padding:16px 18px!important;min-height:0!important;overflow-y:auto!important}"
        ".steps{padding:0 20px 32px!important}"
        ".layout{grid-template-columns:minmax(0,1fr) minmax(250px,310px)!important;"
        "gap:12px!important;margin-top:0!important;align-items:start}"
        ".stage-card{padding:12px!important}"
        ".panel{gap:10px!important}"
        ".panel section{padding:12px 13px!important}"
        "}"
        "</style>"
    )


def _insert_into_head(html: str, snippet: str) -> str:
    lower = html.lower()
    idx = lower.find("</head>")
    if idx >= 0:
        return html[:idx] + snippet + html[idx:]
    idx = lower.find("<script")
    if idx >= 0:
        return html[:idx] + snippet + html[idx:]
    return snippet + html


def load_figure_html(
    figure_id: str,
    *,
    home: str | os.PathLike | None = None,
    embed: bool = False,
) -> str | None:
    """Return figure HTML prepared for a sandboxed iframe."""
    path = figure_file(figure_id, home=home)
    if path is None:
        return None
    try:
        html = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    if "data-lk-storage-shim" not in html:
        shim = _storage_shim()
        lower = html.lower()
        idx = lower.find("<head")
        if idx >= 0:
            end = lower.find(">", idx)
            if end >= 0:
                html = html[: end + 1] + shim + html[end + 1 :]
            else:
                html = _insert_into_head(html, shim)
        else:
            html = _insert_into_head(html, shim)
    if embed and "data-lk-experiment-embed" not in html:
        html = _insert_into_head(html, _embed_style())
    return html


def attach_to_lesson_dir(
    card: dict[str, Any] | None,
    lesson_dir: str | os.PathLike,
    *,
    home: str | os.PathLike | None = None,
) -> dict[str, Any] | None:
    """Copy the matched figure into a lesson directory and return metadata."""
    figure = match_figure(card, home=home)
    if figure is None:
        return None
    src = figure_file(figure["id"], home=home)
    if src is None:
        return None
    target_dir = Path(lesson_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(src, target_dir / "interactive-figure.html")
    except OSError:
        return None
    return {
        "id": figure["id"],
        "title": figure["title"],
        "subject": figure.get("subject") or "",
        "description": figure.get("description") or "",
        "asset": "interactive-figure.html",
        "license": figure.get("license") or "",
        "source_url": figure.get("source_url") or "",
        "attribution": figure.get("attribution") or "",
    }


__all__ = [
    "attach_to_lesson_dir",
    "delete_user_figure",
    "figure_by_id",
    "figure_file",
    "figure_meta_for_lesson",
    "figures_root",
    "invalidate_manifest_cache",
    "list_figures",
    "load_figure_html",
    "load_manifest",
    "match_figure",
    "save_user_figure",
    "user_figures_root",
    "validate_catalog",
    "validate_figure",
    "validate_figure_html",
]
