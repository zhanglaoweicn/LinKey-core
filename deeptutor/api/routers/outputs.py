"""Request-scoped delivery of generated output artifacts."""

from __future__ import annotations

import asyncio
import re
import tempfile
import threading
from pathlib import Path

from starlette.background import BackgroundTask
from fastapi import Request

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse

from deeptutor.api.routers.auth import require_auth
from deeptutor.multi_user.context import get_current_user_or_none
from deeptutor.multi_user.partner_access import visible_partners
from deeptutor.multi_user.paths import get_current_path_service, get_path_service_for_scope
from deeptutor.services.auth import TokenPayload
from deeptutor.services.path_service import PathService

router = APIRouter()

# Video lessons are pages of model-written script. Served under this CSP they
# run in an opaque origin even when opened directly, never with the API's
# cookies or same-origin access.
_SANDBOXED_PAGE_CSP = "sandbox allow-scripts allow-popups"


def _request_path_service() -> PathService:
    """Resolve the workspace installed by ``require_auth`` without fallback.

    The general-purpose ``get_path_service()`` retains a compatibility fallback
    to the local admin workspace for non-request callers.  A download endpoint
    must fail closed instead: otherwise an authentication/context regression
    could expose an administrator artifact to an ordinary request.
    """
    user = get_current_user_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Output not found")
    return get_current_path_service()


def _resolve_output(path_service: PathService, relative_path: str) -> Path:
    output_path = path_service.resolve_public_output_path(relative_path)
    if output_path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Output not found")
    return output_path


def _resolve_partner_output(relative_path: str) -> Path | None:
    """Resolve *relative_path* against partner scopes the caller may use.

    Partner web chats run inside a synthetic workspace under
    ``data/partners/<id>/workspace``, so generated files are not beneath the
    human caller's own ``data/users/<uid>`` tree. The public artifact URL shape
    is still ``/files/outputs/<relative path>``, which means the download surface
    has to search the caller's visible partner workspaces when their own
    workspace misses (#1012).

    The first-party chat flow already scopes the request to one conversation, so
    the same relative path colliding across multiple partners is vanishingly
    unlikely. Fail closed anyway: only a unique partner match is served.
    """
    from deeptutor.modules.catalog import module_enabled
    from deeptutor.services.workspace.context import current_workspace_id

    if current_workspace_id() or not module_enabled("partners"):
        return None
    from deeptutor.services.partners.scope import partner_scope

    matches: list[Path] = []
    for partner in visible_partners():
        partner_id = str(partner.get("partner_id") or "").strip()
        if not partner_id:
            continue
        candidate = get_path_service_for_scope(
            partner_scope(partner_id)
        ).resolve_public_output_path(relative_path)
        if candidate is not None:
            matches.append(candidate)
            if len(matches) > 1:
                return None
    return matches[0] if matches else None


_export_busy = threading.Lock()


def _lesson_source(turn_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", turn_id):
        raise HTTPException(404, "无效的课件编号。")
    page = _resolve_output(_request_path_service(),
                           f"workspace/chat/video_lesson/{turn_id}/artifacts/lesson.html")
    folder = page.parent.parent / "source"
    if folder.resolve() != folder or not folder.is_dir():
        raise HTTPException(409, "缺少本地分镜源文件。")
    return folder


@router.get("/lesson-repair/{turn_id}", operation_id="lesson_repair_report")
async def lesson_repair_report(turn_id: str, version: str = "", html: bool = False, _auth: TokenPayload | None = Depends(require_auth)):
    import json
    from fastapi.responses import JSONResponse
    from deeptutor.agents.video_lesson.repair import load, summary, read_source
    from deeptutor.agents.video_lesson import versions
    root = _lesson_source(turn_id)
    try:
        folder = versions.resolve(root,version)
        if html and version:
            return FileResponse(folder/"lesson.html",media_type="text/html",
                                headers={"Cache-Control":"no-store","Content-Security-Policy":_SANDBOXED_PAGE_CSP})
        report = json.loads(read_source(folder, "lesson-delivery.json")) if (folder/"lesson-delivery.json").is_file() else {}
        return JSONResponse(dict(summary(load(folder), report), versions=versions.history(root)), headers={"Cache-Control":"no-store"})
    except Exception as exc:
        raise HTTPException(409, "无法读取分镜。") from exc


@router.delete("/lesson-repair/{turn_id}", operation_id="delete_lesson_version")
async def delete_lesson_version(turn_id: str, version: str, request: Request,
                                _auth: TokenPayload | None = Depends(require_auth)):
    from deeptutor.agents.video_lesson import versions
    source = _lesson_source(turn_id)
    if request.headers.get("content-type","").split(";")[0] != "application/json":
        raise HTTPException(415, "需要 JSON 请求。")
    if not _export_busy.acquire(blocking=False):
        raise HTTPException(429, "课件正在处理中，请稍后再试。")
    try:
        versions.remove(source, version)
        return {"removed":True}
    except (versions.RepairError, OSError) as exc:
        raise HTTPException(409, "未能删除指定修订版。") from exc
    finally:
        _export_busy.release()


async def _connected_rebuild(request, work):
    """Cancel outstanding model calls on disconnect and never publish a partial result."""
    job = asyncio.create_task(work)
    try:
        while not job.done():
            await asyncio.wait([job], timeout=0.35)
            if await request.is_disconnected():
                raise HTTPException(499, "修订已取消。")
        return job.result()
    finally:
        if not job.done():
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)


@router.post("/lesson-repair/{turn_id}", operation_id="repair_lesson_scene")
async def repair_lesson_scene(turn_id: str, request: Request,
                              _auth: TokenPayload | None = Depends(require_auth)):
    from deeptutor.agents.video_lesson.repair import rebuild, RepairError
    source = _lesson_source(turn_id)
    if request.headers.get("content-type","").split(";")[0] != "application/json":
        raise HTTPException(415, "需要 JSON 请求。")
    if len(await request.body()) > 4100000:
        raise HTTPException(413, "图片过大。")
    try:
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        raise HTTPException(400, "请求格式错误。")
    if not _export_busy.acquire(blocking=False):
        raise HTTPException(429, "已有课件在处理中，请稍后重试。")
    folder = None
    try:
        folder = tempfile.TemporaryDirectory(prefix="linkey-repair-",ignore_cleanup_errors=True)
        from deeptutor.agents.video_lesson import versions
        base = versions.resolve(source,data.get("version",""))
        page, layout = await _connected_rebuild(request, rebuild(base, Path(folder.name), data))
        saved = versions.save(source, Path(folder.name), data)
        response = FileResponse(page, media_type="text/html",filename="LinKey-revision.html",
                                headers={"Cache-Control":"no-store","X-Lesson-Layout":layout, "X-Lesson-Version":saved,
                                         "Access-Control-Expose-Headers":"X-Lesson-Version, X-Lesson-Layout",
                                         "Content-Security-Policy":_SANDBOXED_PAGE_CSP},
                                background=BackgroundTask(folder.cleanup))
        folder = None
        return response
    except HTTPException:
        raise
    except RepairError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(500, "重建失败，原课件已保留。") from exc
    finally:
        if folder:
            folder.cleanup()
        _export_busy.release()


@router.post("/export-mp4/{turn_id}", operation_id="export_lesson_mp4")
async def export_lesson_mp4(turn_id: str, request: Request,
                            _auth: TokenPayload | None = Depends(require_auth)) -> FileResponse:
    """Only rebuild an owned local lesson, never a caller-supplied file or URL."""
    from deeptutor.agents.video_lesson.mp4_export import ExportError, render
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", turn_id):
        raise HTTPException(404, "无效的课件编号。")
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "需要 JSON 请求。")
    page = _resolve_output(_request_path_service(),
                           f"workspace/chat/video_lesson/{turn_id}/artifacts/lesson.html")
    source = page.parent.parent / "source"
    if source.resolve() != source or not source.is_dir():
        raise HTTPException(409, "该课件未保留分镜源文件，请重新生成后导出。")
    if not _export_busy.acquire(blocking=False):
        raise HTTPException(429, "有课件正在导出，请稍后再试。")
    stop = threading.Event()
    folder = None
    try:
        folder = tempfile.TemporaryDirectory(prefix="linkey-video-", ignore_cleanup_errors=True)
        from deeptutor.agents.video_lesson import versions
        try:
            source = versions.resolve(source,request.query_params.get("version",""))
        except versions.RepairError as error:
            raise ExportError(str(error)) from error
        reviewed = request.query_params.get("review") == "ark"
        options = {"review_ark": True} if reviewed else {}
        job = asyncio.create_task(render(source, Path(folder.name), stop, **options))
        while not job.done():
            await asyncio.wait([job], timeout=0.5)
            if await request.is_disconnected():
                stop.set()
        path = job.result()
        headers = {"Cache-Control":"no-store"}
        if reviewed:
            import json
            report = json.loads((Path(folder.name)/"quality.json").read_text(encoding="utf8"))
            headers["X-LinKey-Quality"] = report["status"]
            headers["X-LinKey-Rounds"] = str(len(report["rounds"]))
            selected = next((r for r in reversed(report["rounds"]) if r.get("accepted")), {})
            scores = selected.get("teaching")
            if scores:
                from deeptutor.agents.video_lesson.film_review import DIMENSIONS
                headers["X-LinKey-Teaching"] = ",".join(str(scores[k]["score"]) for k in DIMENSIONS)
            headers["Access-Control-Expose-Headers"] = "X-LinKey-Quality, X-LinKey-Rounds, X-LinKey-Teaching"
        result = FileResponse(path, media_type="video/mp4", filename="LinKey.mp4",
                              background=BackgroundTask(folder.cleanup),
                              headers=headers)
        folder = None
        return result
    except ExportError as error:
        raise HTTPException(422, str(error)) from error
    except Exception as error:
        raise HTTPException(500, "导出失败，请检查浏览器、编码器及磁盘空间。") from error
    finally:
        stop.set()
        if folder:
            folder.cleanup()
        _export_busy.release()


@router.get("/{output_path:path}", operation_id="read_output_get")
@router.head("/{output_path:path}", operation_id="read_output_head")
async def read_output(
    output_path: str,
    _auth: TokenPayload | None = Depends(require_auth),
) -> FileResponse:
    """Serve one allowlisted artifact from the authenticated user's reach."""
    try:
        path = _resolve_output(_request_path_service(), output_path)
    except HTTPException:
        path = _resolve_partner_output(output_path)
        if path is None:
            raise
    if path.suffix.lower() == ".html" and "video_lesson" in path.parts:
        return FileResponse(path, headers={"Content-Security-Policy": _SANDBOXED_PAGE_CSP})
    return FileResponse(path)
