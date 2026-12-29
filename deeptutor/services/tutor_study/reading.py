"""Child-scoped immersive reading adapter over LinKey's Reading Engine.

Reuses ``ReadingStore`` (ingestion/extraction, units, outline, progress,
bookmarks, annotations) and ``ReadingCatalogStore`` against a per-child
workspace root.  No upstream reading page is involved.
"""

from __future__ import annotations

import re
import tempfile
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.reading.models import Annotation, ReadingError, ReadingPosition
from deeptutor.reading.store import ReadingStore
from deeptutor.services.path_service import PathService
from deeptutor.services.tutor_study.store import child_dir_name, resolve_child


def _reading_root(child_id: str, home: str | Any | None = None) -> Path:
    from deeptutor.runtime.home import get_runtime_home

    base = Path(home or get_runtime_home())
    safe = child_dir_name(child_id)
    root = base / "data" / "user" / "tutor_children" / safe
    ps = PathService(workspace_root=root)
    path = ps.get_workspace_feature_dir("reading")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _stores(child_id: str, home: str | Any | None = None) -> tuple[ReadingStore, ReadingCatalogStore]:
    root = _reading_root(child_id, home)
    return ReadingStore(root), ReadingCatalogStore(root)


def _manifest_dict(manifest: Any) -> dict[str, Any]:
    data = manifest.to_dict()
    data["annotation_count"] = 0
    data["source_type"] = "upload"
    return data


def _hidden(child: str) -> bool:
    from deeptutor.services import profiles

    from deeptutor.services.student_privacy import state
    return state(child)[0] or (profiles.get(child) or {}).get("family_mode") == "hidden"


def _family_mark(anchor: str, note: str) -> bool:
    return anchor.startswith("family:") or (
        not anchor and (note == "问家长" or note.startswith("问家长 · "))
    )


def list_materials(
    child_id: str,
    *,
    home: str | Any | None = None,
) -> list[dict[str, Any]]:
    child = resolve_child(child_id)
    store, _catalog = _stores(child, home)
    rows: list[dict[str, Any]] = []
    hidden = _hidden(child)
    for manifest in store.list_materials():
        data = _manifest_dict(manifest)
        try:
            position = store.position(manifest.material_id)
            data["position"] = position.to_dict()
            data["annotation_count"] = sum(
                not a.source_anchor.startswith("family:event:")
                and not (hidden and _family_mark(a.source_anchor, a.note))
                for a in store.annotations(manifest.material_id)
            )
            data["bookmark_count"] = len(store.bookmarks(manifest.material_id))
        except Exception:  # noqa: BLE001
            data["position"] = {"locator": 1, "percentage": 0.0}
            data["annotation_count"] = 0
            data["bookmark_count"] = 0
        rows.append(data)
    return rows


def family_inbox(child_id: str, *, home: str | Any | None = None) -> dict[str, Any]:
    """Read the selected child's questions without fetching outlines or rendering pages."""
    child = resolve_child(child_id)
    if _hidden(child):
        return {"ok": True, "books": [], "incomplete": False}
    store, _ = _stores(child, home)
    books = []
    incomplete = False
    for manifest in store.list_materials():
        try:
            rows = store.annotations(manifest.material_id)
            questions = [
                a for a in rows if not a.source_anchor.startswith("family:event:")
                and (a.source_anchor.startswith(("family:ask", "family:box:"))
                     or (not a.source_anchor and (a.note == "问家长" or a.note.startswith("问家长 · "))))
            ]
            if not questions:
                continue
            ids = {a.annotation_id for a in questions}
            marks = [
                {k: getattr(a, k) for k in ("annotation_id", "locator", "kind", "quote",
                                            "note", "created_at", "source_anchor")}
                for a in rows if a.annotation_id in ids or (
                    a.source_anchor.startswith("family:event:")
                    and a.source_anchor.split(":")[2] in ids
                )
            ]
            books.append({"material_id": manifest.material_id, "filename": manifest.filename,
                          "unit": manifest.unit, "annotations": marks})
        except (ReadingError, OSError, ValueError):
            incomplete = True
    return {"ok": True, "books": books, "incomplete": incomplete}


def get_material(
    child_id: str,
    material_id: str,
    *,
    home: str | Any | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    store, _catalog = _stores(child, home)
    manifest = store.manifest(material_id)
    data = _manifest_dict(manifest)
    position = store.position(material_id)
    data["position"] = position.to_dict()
    data["outline"] = [entry.to_dict() for entry in store.outline(material_id)]
    data["bookmarks"] = [row.to_dict() for row in store.bookmarks(material_id)]
    hidden = _hidden(child)
    data["annotations"] = [
        {
            "annotation_id": row.annotation_id,
            "source_anchor": row.source_anchor,
            "locator": row.locator,
            "kind": row.kind,
            "color": row.color,
            "quote": row.quote,
            "note": row.note,
            "rects": [rect.to_list() for rect in row.rects],
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
        for row in store.annotations(material_id)
        if not hidden or not _family_mark(row.source_anchor, row.note)
    ]
    return data


def upload_material(
    child_id: str,
    *,
    filename: str,
    data: bytes,
    home: str | Any | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    name = str(filename or "").strip() or "material.txt"
    if not data:
        raise ValueError("file is empty")
    store, catalog = _stores(child, home)
    tmp_dir = Path(tempfile.mkdtemp(prefix="linktutor-reading-"))
    tmp_path = tmp_dir / Path(name).name
    try:
        tmp_path.write_bytes(data)
        manifest = store.ingest(tmp_path, filename=name)
        catalog.register_manifest(manifest)
        return get_material(child, manifest.material_id, home=home)
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
            tmp_dir.rmdir()
        except OSError:
            pass


def delete_material(
    child_id: str,
    material_id: str,
    *,
    home: str | Any | None = None,
) -> bool:
    child = resolve_child(child_id)
    store, catalog = _stores(child, home)
    try:
        store.manifest(material_id)
    except ReadingError:
        return False
    record = catalog.get_material(material_id)
    try:
        count = catalog.count_materials_for_content(record.content_id) if record else 0
    except Exception:  # noqa: BLE001
        count = 0
    if record is not None and count > 1:
        store.delete_material_state(material_id, content_id=record.content_id)
        return bool(catalog.delete_material(material_id))
    try:
        with store.staged_delete(material_id) as staged:
            if staged:
                catalog.delete_material(material_id)
            removed = bool(staged)
    except Exception:  # noqa: BLE001
        removed = False
    if record is not None:
        try:
            removed = bool(catalog.delete_material(material_id)) or removed
        except Exception:  # noqa: BLE001
            pass
    return removed


def _page_preview(store: ReadingStore, material_id: str, locator: int) -> str:
    """Render only the requested page, bounded even for oversized scanned sheets."""
    import base64

    try:
        path = store.raw_path(material_id)
        if path is None or path.suffix.lower() != ".pdf":
            return ""
        import pymupdf

        with pymupdf.open(path) as doc:
            page = doc[locator - 1]
            scale = min(2.5, 2200 / max(page.rect.width, page.rect.height, 1))
            pixels = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            return "data:image/jpeg;base64," + base64.b64encode(pixels.tobytes("jpeg")).decode("ascii")
    except (OSError, ValueError, RuntimeError, IndexError, ImportError):
        # Keep extracted text usable if an older library has no original PDF.
        return ""


def read_unit(
    child_id: str,
    material_id: str,
    locator: int,
    *,
    home: str | Any | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    store, _catalog = _stores(child, home)
    manifest = store.manifest(material_id)
    loc = max(1, min(int(locator or 1), max(1, manifest.unit_count)))
    rows, truncated = store.read_units(material_id, [loc], max_chars=20000)
    text = rows[0][1] if rows else ""
    return {
        "material_id": material_id,
        "locator": loc,
        "page_image": _page_preview(store, material_id, loc) if manifest.unit == "page" else "",
        "unit": manifest.unit,
        "unit_count": manifest.unit_count,
        "title": manifest.title,
        "text": text,
        "truncated": truncated,
    }


def save_position(
    child_id: str,
    material_id: str,
    *,
    locator: int,
    percentage: float | None = None,
    source_anchor: str = "",
    home: str | Any | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    store, _catalog = _stores(child, home)
    current = store.position(material_id)
    saved = store.save_position(
        material_id,
        ReadingPosition(
            locator=max(1, int(locator or 1)),
            source_anchor=str(source_anchor or ""),
            percentage=float(percentage) if percentage is not None else current.percentage,
        ),
    )
    return saved.to_dict()


def add_bookmark(
    child_id: str,
    material_id: str,
    *,
    locator: int,
    label: str = "",
    home: str | Any | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    store, _catalog = _stores(child, home)
    return store.add_bookmark(material_id, int(locator), str(label or "")).to_dict()


def delete_bookmark(
    child_id: str,
    material_id: str,
    bookmark_id: str,
    *,
    home: str | Any | None = None,
) -> bool:
    child = resolve_child(child_id)
    store, _catalog = _stores(child, home)
    return store.delete_bookmark(material_id, bookmark_id)


def save_annotation(
    child_id: str,
    material_id: str,
    *,
    locator: int,
    quote: str = "",
    note: str = "",
    kind: str = "note",
    color: str = "yellow",
    source_anchor: str = "",
    home: str | Any | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    store, _catalog = _stores(child, home)
    if not source_anchor.startswith(("family:", "personal:")):
        source_anchor = ""
    if _family_mark(source_anchor, note) and _hidden(child):
        raise ValueError("当前档案已隐藏阅读求助。")
    annotation = Annotation.from_dict(
        {
            "annotation_id": f"an_{uuid4().hex[:12]}",
            "locator": max(1, int(locator or 1)),
            "kind": kind if kind in {"highlight", "underline", "note", "citation"} else "note",
            "color": color,
            "quote": str(quote or "")[:2000],
            "note": str(note or "")[:2000],
            "source_anchor": source_anchor if source_anchor.startswith(("family:", "personal:")) else "",
            "rects": [],
            "author": "user",
        }
    )
    saved = store.save_annotation(material_id, annotation)
    return {
        "annotation_id": saved.annotation_id,
        "source_anchor": saved.source_anchor,
        "locator": saved.locator,
        "kind": saved.kind,
        "color": saved.color,
        "quote": saved.quote,
        "note": saved.note,
        "created_at": saved.created_at,
        "updated_at": saved.updated_at,
    }


def delete_annotation(
    child_id: str,
    material_id: str,
    annotation_id: str,
    *,
    home: str | Any | None = None,
) -> bool:
    child = resolve_child(child_id)
    store, _catalog = _stores(child, home)
    if _hidden(child) and any(
        a.annotation_id == annotation_id and _family_mark(a.source_anchor, a.note)
        for a in store.annotations(material_id)
    ):
        return False
    if not store.delete_annotation(material_id, annotation_id):
        return False
    # A family conversation belongs only to its original question.
    prefix = f"family:event:{annotation_id}:"
    for row in store.annotations(material_id):
        if row.source_anchor.startswith(prefix):
            store.delete_annotation(material_id, row.annotation_id)
    return True


def mark_complete(
    child_id: str,
    material_id: str,
    *,
    locator: int,
    node_id: str = "",
    subject: str = "",
    home: str | Any | None = None,
) -> dict[str, Any]:
    """Record finishing/reading a section as learning evidence (activity)."""
    child = resolve_child(child_id)
    store, _catalog = _stores(child, home)
    manifest = store.manifest(material_id)
    current = store.position(material_id)
    percentage = min(1.0, max(float(current.percentage), max(1, int(locator or 1)) / max(1, manifest.unit_count)))
    store.save_position(
        material_id,
        ReadingPosition(locator=max(1, int(locator or 1)), percentage=percentage),
    )
    evidence_recorded = False
    if str(node_id or "").strip():
        try:
            from deeptutor.services.k12_study.evidence import record_evidence

            record_evidence(
                {
                    "child_id": child,
                    "node_id": str(node_id).strip(),
                    "subject": str(subject or ""),
                    "title": str(manifest.title or manifest.filename or node_id),
                    "evidence_type": "activity",
                    "result": "completed",
                    "source": "tutor_reading",
                    "source_id": f"{material_id}:{locator}",
                    "metadata": {"material_id": material_id, "title": manifest.title},
                },
                home=str(home) if home else None,
            )
            evidence_recorded = True
        except Exception:  # noqa: BLE001
            pass
    return {
        "material_id": material_id,
        "percentage": percentage,
        "evidence_recorded": evidence_recorded,
        "finished": percentage >= 0.999,
        "recorded_at": time.time(),
    }


__all__ = [
    "add_bookmark",
    "delete_annotation",
    "delete_bookmark",
    "delete_material",
    "get_material",
    "list_materials",
    "mark_complete",
    "read_unit",
    "save_annotation",
    "save_position",
    "upload_material",
]
