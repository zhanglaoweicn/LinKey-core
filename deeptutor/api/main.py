import asyncio
from contextlib import asynccontextmanager
import logging
import os
import sys
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from deeptutor.api.security_guard import install_security_guard
from deeptutor.logging import configure_logging
from deeptutor.modules.catalog import module_enabled
from deeptutor.services.config import (
    ensure_runtime_settings_files,
    export_runtime_settings_to_env,
    load_auth_settings,
    load_system_settings,
)
from deeptutor.services.config.origins import normalize_origins
from deeptutor.services.path_service import get_path_service

ensure_runtime_settings_files()
export_runtime_settings_to_env(overwrite=True)
configure_logging()
logger = logging.getLogger(__name__)


class _SuppressWsNoise(logging.Filter):
    """Suppress noisy uvicorn logs for WebSocket connection churn."""

    _SUPPRESSED = ("connection open", "connection closed")

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        return not any(f in msg for f in self._SUPPRESSED)


logging.getLogger("uvicorn.error").addFilter(_SuppressWsNoise())

CONFIG_DRIFT_ERROR_TEMPLATE = (
    "Configuration Drift Detected: Capability tool references {drift} are not "
    "registered in the runtime tool registry. Register the missing tools or "
    "remove the stale tool names from the capability manifests."
)


def validate_tool_consistency():
    """
    Validate that capability manifests only reference tools that are actually
    registered in the runtime ``ToolRegistry``.
    """
    try:
        from deeptutor.runtime.registry.capability_registry import get_capability_registry
        from deeptutor.runtime.registry.tool_registry import get_tool_registry

        capability_registry = get_capability_registry()
        tool_registry = get_tool_registry()
        from deeptutor.tools.builtin_specs import BUILTIN_TOOL_NAMES

        available_tools = set(tool_registry.list_tools()) | set(BUILTIN_TOOL_NAMES)

        referenced_tools = set()
        for manifest in capability_registry.get_manifests():
            referenced_tools.update(manifest.get("tools_used", []) or [])

        drift = referenced_tools - available_tools
        if drift:
            raise RuntimeError(CONFIG_DRIFT_ERROR_TEMPLATE.format(drift=drift))
    except RuntimeError:
        logger.exception("Configuration validation failed")
        raise
    except Exception:
        logger.exception("Failed to load configuration for validation")
        raise


def _build_cors_settings() -> dict[str, object]:
    """Build CORS settings for both localhost and remote Docker deployments."""
    system_settings = load_system_settings()
    auth_settings = load_auth_settings()
    frontend_port = str(system_settings["frontend_port"])
    extra_origins = normalize_origins(
        [system_settings["cors_origin"], system_settings["cors_origins"]]
    )
    origins = [
        f"http://localhost:{frontend_port}",
        f"http://127.0.0.1:{frontend_port}",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    for origin in extra_origins:
        if origin not in origins:
            origins.append(origin)

    # Auth is disabled by default. In that local/single-user mode only loopback
    # and Tauri origins are accepted: a random public website in the user's
    # browser must not be able to read this local API cross-origin. When auth
    # is enabled, require explicit CORS_ORIGIN(S) for credentialed requests.
    allow_origin_regex = (
        None
        if auth_settings["enabled"]
        else r"https?://(?:localhost|127\.0\.0\.1|\[::1\]|tauri\.localhost)(?::\d+)?"
    )
    mode = "explicit" if auth_settings["enabled"] else "loopback-permissive"
    return {
        "allow_origins": origins,
        "allow_origin_regex": allow_origin_regex,
        "mode": mode,
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifecycle management
    Gracefully handle startup and shutdown events, avoid CancelledError
    """
    # Execute on startup
    logger.info("Application startup")
    app.state.ready = False

    # ── TinyTeX/latex 进 PATH:manim 数学公式渲染(MathTex)依赖 latex/dvisvgm,
    #    prepare_runtime 把便携 TinyTeX 装在 runtime/latex——存在即前置,
    #    缺失则静默跳过(数学动画模式自行报不可用)。
    try:
        _runtime_root = Path(__file__).resolve().parents[5]
        # TinyTeX is optional. Never walk Python, Node or the web bundle
        # looking for it during startup. Support bin/windows and nested layouts.
        _latex_root = _runtime_root / "latex"
        _latex_exe = None
        if _runtime_root.name == "runtime" and _latex_root.is_dir():
            _latex_exe = next(_latex_root.rglob("latex.exe"), None)
        if _latex_exe is not None:
            _latex_bin = _latex_exe.parent
            os.environ["PATH"] = str(_latex_bin) + os.pathsep + os.environ.get("PATH", "")
            logger.info("TinyTeX bin added to PATH: %s", _latex_bin)
    except Exception:  # noqa: BLE001 —— latex 缺失只影响 manim 公式场景
        pass
    # ─────────────────────────────────────────────────────────────────────

    # ── 单实例守卫:同一数据目录只允许一个后端进程 ──────────────────────
    # 双后端并存时各自的协调器看不见对方的租约,孤儿进程的 recovery 会把
    # 活跃进程正在执行的回合判为无主并收割(worker_lost),活跃 worker 随即
    # 以事件序号冲突真死。锁挂在 app.state 上随进程存续,退出自动释放。
    from deeptutor.services.path_service import get_path_service
    from deeptutor.services.session.migration_lock import InstanceLock

    instance_lock = InstanceLock(
        get_path_service().get_chat_history_db().with_name("backend.instance.lock")
    )
    if not instance_lock.acquire():
        raise RuntimeError(
            "另一个 LinKey 后端正在使用同一数据目录"
            "(backend.instance.lock 被占用)。请先退出旧实例,"
            "或结束残留的 python 进程后重新启动。"
        )
    app.state.instance_lock = instance_lock
    # ─────────────────────────────────────────────────────────────────────

    # Validate configuration consistency
    validate_tool_consistency()

    # Build one process-level dependency graph.  Every adapter resolves turns
    # through this container, so a WebSocket cannot accidentally construct a
    # second store/runtime for the same authenticated scope.
    from deeptutor.app.container import get_application_container

    application_container = getattr(app.state, "application_container", None)
    if application_container is None:
        application_container = get_application_container()
        app.state.application_container = application_container
    await application_container.start()
    if module_enabled("knowledge"):
        from deeptutor.api.utils.progress_broadcaster import ProgressBroadcaster
        from deeptutor.api.utils.task_log_stream import get_task_stream_manager
        from deeptutor.knowledge.progress_events import install_progress_ports

        install_progress_ports(
            broadcast=ProgressBroadcaster.get_instance().broadcast,
            emit_task_event=get_task_stream_manager().emit,
        )
    migration_reports = await application_container.run_startup_data_migrations()
    legacy_reports = migration_reports["legacy_chat"]
    migrated_reports = [report for report in legacy_reports if report.get("source_hash")]
    if migrated_reports:
        logger.info(
            "Legacy chat migration complete: imported=%s skipped=%s archived=%s",
            sum(int(report.get("imported") or 0) for report in migrated_reports),
            sum(int(report.get("skipped") or 0) for report in migrated_reports),
            [report.get("archived_to", "") for report in migrated_reports],
        )
    workspace_migrated = sum(
        int(report.get("migrated") or 0) for report in migration_reports["workspace_preferences"]
    )
    if workspace_migrated:
        logger.info(
            "Workspace session migration complete: migrated=%s scopes=%s",
            workspace_migrated,
            len(migration_reports["workspace_preferences"]),
        )

    try:
        if module_enabled("mastery"):
            from deeptutor.learning.assessment import reconcile_linked_assessments

            recovered, failed = await reconcile_linked_assessments()
            if recovered or failed:
                logger.info("Linked assessment recovery: recovered=%s failed=%s", recovered, failed)
    except Exception:
        logger.exception("Failed to reconcile linked assessments at startup")

    # 旧版 AgentPlan 目录迁移必须早于 LLM client 初始化（2026-12-05）。
    # 原先迁移挂在 GET /settings 上：便携包拷到新电脑后，用户点“开始解题”
    # 与设置页迁移可能同时发生，迁移落盘触发全局 client reset，把第一轮
    # 讲题踢进 provider 重试阶梯——表现就是“第一次解题报错，重启后又好了”。
    # 放到启动阶段后，迁移只发生一次且发生在任何用户 turn 之前。
    try:
        from deeptutor.api.routers.settings import (
            _ensure_agent_plan_models,
            _ensure_agent_plan_voice,
        )

        _ensure_agent_plan_voice()
        _ensure_agent_plan_models()
    except Exception:
        logger.warning("AgentPlan catalog migration at startup failed", exc_info=True)

    # Initialize LLM client early so OPENAI_* env vars are available before
    # any downstream provider integrations start.
    try:
        from deeptutor.services.llm import get_llm_client

        llm_client = get_llm_client()
        logger.info(f"LLM client initialized: model={llm_client.config.model}")
    except Exception as e:
        logger.warning(f"Failed to initialize LLM client at startup: {e}")

    # 首次启动/换电脑时，第一次模型请求往往要承担 DNS/TLS/代理预热；
    # 在后台先打一个 4-token 的 ping，把连接池和鉴权预热好，避免学生
    # 的第一道题撞上冷连接。没有配置 Key 时直接跳过，不产生无效请求。
    async def _warmup_llm() -> None:
        try:
            from deeptutor.services.config.provider_runtime import resolve_llm_runtime_config

            cfg = resolve_llm_runtime_config()
            if not str(getattr(cfg, "api_key", "") or "").strip():
                return
            from deeptutor.services.llm import complete

            await asyncio.wait_for(complete("ping", max_tokens=4), timeout=10)
            logger.info("LLM warmup ok")
        except Exception as exc:
            logger.warning(f"LLM warmup failed (first solve may retry): {exc}")

    asyncio.create_task(_warmup_llm())

    # 读题通道预热（2026-12-10）：实测同一天的读题，首题 8.6s、第二次同类
    # 只要 1.4s，差额 7 秒全在「读题模块还没导入 + 视觉客户端首次建连」。
    # 这里先在后台构建一次读题 agent（触发模块导入与配置解析），不发模型
    # 请求——不产生 token 成本，也不会因为没有视觉模型而报错。
    async def _warmup_reader() -> None:
        try:
            from deeptutor.api.routers.homework import _build_reader_agent

            await asyncio.to_thread(_build_reader_agent)
            logger.info("reader warmup ok")
        except Exception as exc:  # noqa: BLE001 — 预热失败只让首题慢一点
            logger.warning(f"reader warmup failed (first read may be slower): {exc}")

    asyncio.create_task(_warmup_reader())

    # 本地数据保留：启动后台清理 7 天前的临时读题/任务/调试文件，
    # 不阻塞启动，也不触碰试卷、错题、会话与生成的课件。
    async def _auto_prune_storage() -> None:
        try:
            from deeptutor.services.storage_maintenance import auto_prune_temp

            report = await asyncio.to_thread(auto_prune_temp, days=7)
            if report.get("freed_bytes") or report.get("entries"):
                logger.info(
                    "storage auto-prune: entries=%s freed_mb=%.1f",
                    report.get("entries"),
                    float(report.get("freed_bytes") or 0) / 1048576,
                )
        except Exception as exc:  # noqa: BLE001 — cleanup must never block startup
            logger.warning("storage auto-prune failed: %s", exc)

    asyncio.create_task(_auto_prune_storage())

    # 版本化知识快照后台同步：配置了云端地址时启动即检查一次，之后按间隔
    # 轮询 meta；snapshot_id 变化才下载并原子替换本地快照。任何失败静默回退
    # 上一版/内置知识，不阻塞启动与首题。
    async def _sync_knowledge_snapshot_loop() -> None:
        try:
            from deeptutor.services.feature_flags import feature_enabled
            from deeptutor.services.knowledge_sync import sync_from_cloud
            from deeptutor.services.solution_bank import cloud_service_base

            if not feature_enabled("cloud_courseware_share"):
                logger.info("knowledge snapshot cloud sync disabled (local-only mode)")
                return
            if not cloud_service_base():
                return
            try:
                interval = max(
                    10,
                    int(os.environ.get("LINKEY_KNOWLEDGE_SYNC_INTERVAL", "60") or 60),
                )
            except ValueError:
                interval = 60
            while True:
                try:
                    res = await sync_from_cloud(timeout=30)
                    if res.get("updated"):
                        logger.info(
                            "knowledge snapshot synced: %s", res.get("snapshot_id")
                        )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001 — 同步失败保留本地知识
                    logger.warning(f"knowledge snapshot sync skipped: {exc}")
                await asyncio.sleep(interval)
        except asyncio.CancelledError:
            return
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"knowledge snapshot sync task stopped: {exc}")

    # Keep a strong reference: the loop only keeps weak refs to tasks, so an
    # untracked task may be garbage-collected mid-run and cannot be cancelled
    # cleanly on shutdown.
    _sync_task = asyncio.create_task(_sync_knowledge_snapshot_loop())

    try:
        from deeptutor.events.event_bus import get_event_bus

        event_bus = get_event_bus()
        await event_bus.start()
        logger.info("EventBus started")
    except Exception as e:
        logger.warning(f"Failed to start EventBus: {e}")

    from deeptutor.runtime.coordination import BackgroundCommandKind

    async def _handle_background_command(command) -> None:
        kind = str(command.kind)
        if kind == BackgroundCommandKind.CRON_RELOAD:
            from deeptutor.modules.catalog import require_module

            require_module("calendar")
            from deeptutor.services.cron import get_cron_service

            get_cron_service().reload()
            return

        from deeptutor.modules.catalog import require_module

        require_module("partners")
        from deeptutor.services.partners import get_partner_manager

        manager = get_partner_manager()
        manager.configure_runtime_owner(application_container.worker_id)
        partner_id = str(command.payload.get("partner_id") or "").strip()
        if not partner_id:
            raise ValueError(f"Background command {kind!r} needs partner_id")
        if kind == BackgroundCommandKind.PARTNER_START:
            instance = await manager.start_partner(partner_id)
            if bool(command.payload.get("persist_auto_start", True)):
                manager.save_config(partner_id, instance.config, auto_start=True)
            return
        if kind == BackgroundCommandKind.PARTNER_STOP:
            await manager.stop_partner(
                partner_id,
                preserve_auto_start=bool(command.payload.get("preserve_auto_start", False)),
            )
            return
        if kind == BackgroundCommandKind.PARTNER_RELOAD:
            instance = manager.get_partner(partner_id)
            if instance is None or not instance.running:
                return
            config = manager.load_config(partner_id)
            if config is not None:
                instance.config = config
            await manager.reload_channels(partner_id)
            return
        raise ValueError(f"Unknown background command kind: {kind}")

    cron_service = None
    try:
        if module_enabled("calendar"):
            from deeptutor.services.cron import get_cron_service

            cron_service = get_cron_service()
            loop = asyncio.get_running_loop()

            def _notify_cron_change() -> None:
                task = loop.create_task(
                    application_container.coordinator.submit_background_command(
                        BackgroundCommandKind.CRON_RELOAD
                    )
                )
                task.add_done_callback(
                    lambda completed: completed.exception() if not completed.cancelled() else None
                )

            cron_service.change_notifier = _notify_cron_change
    except Exception:
        logger.exception("Failed to configure cron change notifications")

    from deeptutor.modules.services import module_service_callbacks
    from deeptutor.runtime.background_leader import BackgroundLeaderSupervisor

    background_supervisor = BackgroundLeaderSupervisor(
        application_container.coordinator,
        application_container.worker_id,
        start_callbacks=module_service_callbacks("start", application_container),
        stop_callbacks=module_service_callbacks("stop", application_container),
        recovery_callback=application_container.recover_once,
        control_callback=_handle_background_command,
        renew_interval_seconds=application_container.settings.renew_interval_seconds,
        recovery_interval_seconds=application_container.settings.recovery_interval_seconds,
    )
    app.state.background_supervisor = background_supervisor
    await background_supervisor.start()

    # Ping PocketBase if configured — logs a warning (not an error) if unreachable
    try:
        from deeptutor.services.pocketbase_client import ping_pocketbase

        await ping_pocketbase()
    except Exception as e:
        logger.warning(f"PocketBase startup check failed: {e}")

    # Migrate any v1 memory files (PROFILE.md / SOUL.md / SUMMARY.md) into a
    # backup folder so the v2 three-layer subsystem starts clean.
    try:
        if module_enabled("memory"):
            from deeptutor.services.memory import (
                migrate_partner_surface_if_needed,
                migrate_v1_if_needed,
            )
            from deeptutor.services.path_service import get_path_service

            get_path_service().migrate_legacy_memory_markdown()
            backup = migrate_v1_if_needed()
            if backup is not None:
                logger.info("v1 memory archived to %s", backup)
            # Rename the legacy ``tutorbot`` memory surface (footnote refs, L2
            # doc, snapshot/trace dirs, L3 meta keys) to ``partner``.
            migrate_partner_surface_if_needed()
    except Exception as e:
        logger.warning(f"v1 memory migration failed: {e}")

    app.state.ready = True
    yield

    # Execute on shutdown
    app.state.ready = False
    logger.info("Application shutdown")

    if module_enabled("knowledge"):
        install_progress_ports(broadcast=None, emit_task_event=None)

    try:
        await background_supervisor.close()
        logger.info("Leader-owned background services stopped")
    except Exception as e:
        logger.warning(f"Failed to stop background leader: {e}")

    try:
        await application_container.close()
        logger.info("Application container closed")
    except Exception as e:
        logger.warning(f"Failed to close application container: {e}")

    # Close MCP server connections. Each one owns an AsyncExitStack inside its
    # own task, so they must be torn down here rather than left to interpreter
    # exit (stdio servers would otherwise leak child processes).
    try:
        from deeptutor.services.mcp import get_mcp_manager

        await get_mcp_manager().shutdown()
        logger.info("MCP connections closed")
    except Exception as e:
        logger.warning(f"Failed to close MCP connections: {e}")

    # Close pooled LLM SDK clients so their keep-alive sockets and transports
    # are released deterministically instead of waiting for interpreter GC.
    try:
        from deeptutor.services.llm.provider_factory import close_runtime_provider_pool

        await close_runtime_provider_pool()
        logger.info("LLM provider pool closed")
    except Exception as e:
        logger.warning(f"Failed to close LLM provider pool: {e}")

    try:
        from deeptutor.runtime.agentic.client import close_agentic_client_pool

        await close_agentic_client_pool()
        logger.info("Agentic LLM client pool closed")
    except Exception as e:
        logger.warning(f"Failed to close agentic LLM client pool: {e}")

    # Cancel background knowledge-sync loop before tearing down.
    try:
        _sync_task.cancel()
        try:
            await _sync_task
        except asyncio.CancelledError:
            pass
        logger.info("Knowledge snapshot sync task stopped")
    except Exception as e:
        logger.warning(f"Failed to stop knowledge sync task: {e}")

    # Stop EventBus
    try:
        from deeptutor.events.event_bus import get_event_bus

        event_bus = get_event_bus()
        await event_bus.stop()
        logger.info("EventBus stopped")
    except Exception as e:
        logger.warning(f"Failed to stop EventBus: {e}")


from deeptutor.services.workspace.activity import WorkspaceActivityMiddleware

# Multipart 单 part 上限放宽到 20MB（2026-11-15 真机抓到）：拍题前端主路径用
# image_base64 文本 part——手机整页照片 3-8MB 全部被 400 "Part exceeded maximum
# size of 1024KB" 拒掉，学生只会看到"无法创建读题任务"。starlette 1.6 的上限
# 是 Request.form() 的方法默认参数（MultiPartParser 类属性已不生效），故包装
# 默认值。后端各端点自身的 _MAX_IMAGE_BYTES(15MB) 校验仍然生效，这里只放开
# 传输层限制。
import starlette.requests as _starlette_requests

_orig_starlette_form = _starlette_requests.Request.form


def _form_with_large_parts(
    self, *, max_files: int | float = 1000, max_fields: int | float = 1000,
    max_part_size: int = 20 * 1024 * 1024,
):
    return _orig_starlette_form(
        self, max_files=max_files, max_fields=max_fields, max_part_size=max_part_size
    )


_starlette_requests.Request.form = _form_with_large_parts

app = FastAPI(
    title="LinKey API",
    version="1.0.0",
    lifespan=lifespan,
    # Disable automatic trailing slash redirects to prevent protocol downgrade issues
    # when deployed behind HTTPS reverse proxies (e.g., nginx).
    # Without this, FastAPI's 307 redirects may change HTTPS to HTTP.
    # See: https://github.com/HKUDS/LinKey/issues/112
    redirect_slashes=False,
)

from deeptutor.core.errors import AccessError
from deeptutor.modules.catalog import ModuleUnavailable


@app.exception_handler(AccessError)
async def access_error_handler(request: Request, exc: AccessError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(ModuleUnavailable)
async def module_unavailable_handler(request: Request, exc: ModuleUnavailable):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


app.add_middleware(WorkspaceActivityMiddleware)


@app.middleware("http")
async def json_error_boundary(request: Request, call_next):
    """Catch-all so 500s always return JSON, never Starlette's plain-text body.

    Registered as a middleware rather than an ``@app.exception_handler``: a
    handler for ``Exception`` is installed on Starlette's outermost
    ``ServerErrorMiddleware``, so its response skips every middleware added
    here — the 500 would carry no CORS headers (a cross-origin caller sees an
    opaque CORS failure instead of this body) and would never reach the access
    log below. Registered *before* ``CORSMiddleware``, this boundary sits
    inside it, so the response travels back out through the normal stack.
    """
    try:
        return await call_next(request)
    except Exception as exc:
        logger.error(
            "Unhandled exception on %s %s: %s",
            request.method,
            request.url.path,
            exc,
            exc_info=True,
        )
        return JSONResponse(
            status_code=500,
            content={
                "detail": f"{type(exc).__name__}: {exc}",
                "type": type(exc).__name__,
            },
        )


# Optional fastapi-guard screening (off unless security_guard.enabled). Added
# before the access log and CORS middlewares below: Starlette makes the last-added
# middleware outermost, so CORS stays outside the guard (429/403 carry CORS
# headers) and the access log sees what the guard rejects.
install_security_guard(app)

# Access logging is funneled through this one middleware. uvicorn's own
# per-request access log is disabled on every launch path (run_server.py via
# access_log=False; the launcher and Docker via `--no-access-log`), so routine
# 200s — the chatty frontend polling of /settings, /tools, /knowledge-bases,
# etc. — never reach the logs. Only non-200s are surfaced, since those are the
# ones worth seeing.
#
# The `deeptutor.access` logger gets its own INFO stdout handler rather than
# leaning on the root handlers: the root console handler runs at the global log
# level (WARNING by default), which would swallow these INFO access lines.
# propagate=False keeps them from also printing through root if the global
# level is ever lowered to INFO/DEBUG.
_access_logger = logging.getLogger("deeptutor.access")
if not any(getattr(h, "_deeptutor_access_handler", False) for h in _access_logger.handlers):
    _access_handler = logging.StreamHandler(sys.stdout)
    _access_handler.setLevel(logging.INFO)
    _access_handler.setFormatter(logging.Formatter("%(message)s"))
    _access_handler._deeptutor_access_handler = True  # type: ignore[attr-defined]
    _access_logger.addHandler(_access_handler)
    _access_logger.setLevel(logging.INFO)
    _access_logger.propagate = False


@app.middleware("http")
async def selective_access_log(request, call_next):
    response = await call_next(request)
    # An expired app login must not strand provider credentials in a callback URL.
    # Authentication still runs normally; only its failure presentation changes.
    if (
        request.url.path == "/api/video-learning/invidious/account/callback"
        and response.status_code in {401, 403}
    ):
        response = RedirectResponse(
            "/reading?account=authorization_login_required",
            status_code=303,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
    if response.status_code != 200:
        _access_logger.info(
            '%s - "%s %s HTTP/%s" %d',
            request.client.host if request.client else "-",
            request.method,
            request.url.path,
            request.scope.get("http_version", "1.1"),
            response.status_code,
        )
    return response


_cors_settings = _build_cors_settings()
logger.info(
    "CORS configured: mode=%s allow_origins=%s allow_origin_regex=%s",
    _cors_settings["mode"],
    _cors_settings["allow_origins"],
    _cors_settings["allow_origin_regex"],
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_settings["allow_origins"],
    allow_origin_regex=_cors_settings["allow_origin_regex"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize user directories on startup
try:
    from deeptutor.services.setup import init_user_directories

    init_user_directories()
except Exception:
    # Fallback: just create the main directory if it doesn't exist
    user_dir = get_path_service().get_public_outputs_root()
    if not user_dir.exists():
        user_dir.mkdir(parents=True)

# Runtime settings must be initialized before a router module is imported.
# Defer unrelated feature routers until their first request (router_index.json
# holds only paths; a stale fingerprint falls back to eager imports). Set
# DEEPTUTOR_EAGER_ROUTERS=1 to force the old eager behavior for debugging.
import os  # noqa: E402

from deeptutor.api.router_loader import RouterLoader  # noqa: E402

_router_loader = RouterLoader(app, lazy=os.environ.get("DEEPTUTOR_EAGER_ROUTERS") != "1")

from deeptutor.api.module_routes import mount_module_routes

mount_module_routes(app, _router_loader)


@app.get("/")
async def root():
    return {"message": "Welcome to LinKey API"}


@app.get("/health/live")
async def health_live():
    return {"status": "alive"}


@app.get("/health", include_in_schema=False)
@app.get("/health/ready")
async def health_ready(request: Request):
    if not bool(getattr(request.app.state, "ready", False)):
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    container = getattr(request.app.state, "application_container", None)
    if container is None or not await container.coordinator.health():
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "reason": "coordination_unavailable"},
        )
    return {"status": "ready"}


if __name__ == "__main__":
    from deeptutor.api.run_server import main as run_server_main

    run_server_main()
