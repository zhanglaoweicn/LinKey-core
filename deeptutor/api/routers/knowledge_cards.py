"""知识卡只读接口 —— 前端消费内置知识点库（2026-12-03 Phase 3）。

- ``GET /api/knowledge-cards``                ：全量卡索引（轻量视图，不含例题）；
- ``GET /api/knowledge-cards/{card_id}``     ：单卡全文；
- ``GET /api/knowledge-cards/match?q=…``     ：题干 → 知识点归类（确定性匹配）。

只读、纯本地、零 token。写路径（批量生成）在仓库根 scripts/build_knowledge_cards.py，
不在运行时暴露——内置库在打包时落位，用户端没有"上传入库"这个动作。
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body

from deeptutor.services.knowledge_cards.digest import card_digest
from deeptutor.services.knowledge_cards.match import match_question
from deeptutor.services.knowledge_cards.match import match_question_detailed
from deeptutor.services.knowledge_cards.store import get_card, list_cards
from deeptutor.services.question_text import extract_question_text

logger = logging.getLogger(__name__)

router = APIRouter()


def _card_view(card: dict[str, Any], *, full: bool) -> dict[str, Any]:
    """索引视图剥离重字段；full=True 才带例题全文。"""
    view = {
        k: card.get(k)
        for k in (
            "id", "subject", "grade", "chapter", "title", "definition",
            "key_points", "prerequisites", "visual_needs", "review",
        )
    }
    if full:
        view.update(
            schema_version=card.get("schema_version"),
            knowledge_type=card.get("knowledge_type"),
            aliases=card.get("aliases") or [],
            mastery_evidence=card.get("mastery_evidence") or [],
            diagnostic=card.get("diagnostic"),
            prerequisite_edges=card.get("prerequisite_edges") or [],
            evidence=card.get("evidence") or [],
            sources=card.get("sources") or [],
            review_meta=card.get("review_meta"),
            teaching_steps=card.get("teaching_steps") or [],
            common_mistakes=card.get("common_mistakes") or [],
            hints_ladder=card.get("hints_ladder") or [],
            example_problems=card.get("example_problems") or [],
            digest=card_digest(card),
        )
    return view


@router.get("/knowledge-cards")
async def list_knowledge_cards(subject: str = "", grade: str = "", coverage: bool = False, books: bool = False, band: str = "", discipline: str = "") -> dict[str, Any]:
    cards = list_cards()
    if books:
        from deeptutor.services.knowledge_cards.books import current
        return current(cards,band,discipline)
    if coverage:
        from deeptutor.services.knowledge_cards.inventory import current
        return current(cards)
    if subject:
        cards = [c for c in cards if c.get("subject") == subject]
    if grade:
        cards = [c for c in cards if c.get("grade") == grade]
    return {"total": len(cards), "cards": [_card_view(c, full=False) for c in cards]}


@router.get("/knowledge-cards/match")
async def match_knowledge_card(q: str = "", top_k: int = 1) -> dict[str, Any]:
    # 交接提示词（“请用图示…不要擅自改成余角…题目：…”）不是题面：
    # 只拿“题目：”之后的真题面做归类，否则提示词里的学科词会串到别科。
    q = extract_question_text(q)
    if not q.strip():
        return {"query": q, "matches": []}
    detail = match_question_detailed(q, top_k=max(1, min(5, top_k)))
    hits = detail.get("matches") or []
    if hits:
        payload: dict[str, Any] = {
            "query": q,
            "matches": [
                {"score": score, "card": _card_view(card, full=True)}
                for card, score in hits
            ],
        }
        opt_matches = detail.get("option_matches") or {}
        if opt_matches:
            payload["option_matches"] = {
                str(opt): [
                    {"score": score, "card": _card_view(card, full=True)}
                    for card, score in rows[:3]
                ]
                for opt, rows in opt_matches.items()
            }
        related = detail.get("related") or []
        if related:
            payload["related_cards"] = [_card_view(card, full=True) for card in related[:8]]
        return payload
    cloud = await _cloud_get(
        "/v1/cards/match", params={"q": q[:400], "top_k": max(1, min(10, top_k))}
    )
    if isinstance(cloud, dict) and isinstance(cloud.get("matches"), list):
        return {"query": q, "matches": cloud["matches"], "cloud": True}
    return {"query": q, "matches": []}


#: 与 homework.py 的合成 turn_id 前缀保持一致；player 页用 turn id 透传。
BUILTIN_TURN_PREFIX = "builtin_"


@router.get("/knowledge-cards/builtin-lessons")
async def list_builtin_lessons() -> dict[str, Any]:
    """内置微课清单（来自 manifest.json，打包时落位）。"""
    from deeptutor.services.feature_flags import feature_enabled
    from deeptutor.services.knowledge_cards.store import load_manifest

    if not feature_enabled("knowledge_micro_lessons"):
        return {
            "ok": False,
            "disabled": True,
            "error": "knowledge-micro-lessons-disabled",
            "total": 0,
            "lessons": [],
        }

    out = []
    for cid, entry in load_manifest().get("lessons", {}).items():
        out.append(
            {
                "card_id": cid,
                "turn_id": f"{BUILTIN_TURN_PREFIX}{cid}",
                "title": entry.get("title") or cid,
                "subject": entry.get("subject") or "",
                "grade": entry.get("grade") or "",
                "duration_s": int(entry.get("duration_s") or 0),
                "bytes": int(entry.get("bytes") or 0),
                "built_at": entry.get("built_at") or "",
            }
        )
    return {"ok": True, "total": len(out), "lessons": out}


def cloud_lessons_base() -> str:
    """云端课件服务地址（统一走 feature flag + 配置解析 helper）。"""
    from deeptutor.services.cloud_access import cloud_lessons_base as resolve

    return resolve()


async def _cloud_get(
    path: str, *, params: dict[str, Any] | None = None, timeout: float = 2.5
) -> Any | None:
    """Best-effort GET to the cloud knowledge service; None on any failure."""
    base = cloud_lessons_base()
    if not base:
        return None
    try:
        import httpx

        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(f"{base}{path}", params=params)
        if resp.status_code != 200:
            return None
        return resp.json()
    except Exception as exc:  # noqa: BLE001 — local knowledge must remain usable
        logger.warning("cloud knowledge fallback failed (%s): %s", path, exc)
        return None


@router.get("/knowledge-cards/builtin-lessons/match")
async def match_builtin_lesson(q: str = "") -> dict[str, Any]:
    """题干 → 内置课命中：归类到知识点后查清单里有没有这节课。

    云端优先（CLOUD_LESSONS_API 设置时）：题干 → 云端知识点/课件；
    未命中或未配置时回退本地内置课。
    """
    from deeptutor.services.feature_flags import feature_enabled

    if not feature_enabled("knowledge_micro_lessons"):
        return {"hit": False, "disabled": True, "error": "knowledge-micro-lessons-disabled"}
    q = extract_question_text(q)
    if not q.strip():
        return {"hit": False}

    cloud_base = cloud_lessons_base()
    if cloud_base:
        try:
            import httpx

            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(
                    f"{cloud_base}/v1/resolve", params={"q": q[:400]}
                )
            if resp.status_code == 200:
                data = resp.json()
                if data.get("hit") and data.get("lesson"):
                    lid = str(data["lesson"]["lesson_id"])
                    safe = lid.replace(":", "_").replace("/", "_")
                    return {
                        "hit": True,
                        "cloud": True,
                        "card_id": (data.get("card") or {}).get("id"),
                        "title": data["lesson"].get("title") or "",
                        "subject": data["lesson"].get("subject") or "",
                        "grade": data["lesson"].get("grade") or "",
                        "score": data.get("score") or 0,
                        "turn_id": f"cloud_{safe}",
                        "url": f"{cloud_base}/v1/lessons/{lid}/player",
                    }
        except Exception as exc:  # noqa: BLE001 — 云端不可用必须回退本地
            logger.warning("cloud lesson resolve failed: %s", exc)

    hits = match_question(q, top_k=1)
    if not hits:
        return {"hit": False}
    card, score = hits[0]
    from deeptutor.services.knowledge_cards.store import (
        builtin_lesson_file,
        load_manifest,
    )

    entry = load_manifest().get("lessons", {}).get(card["id"])
    if entry is None or builtin_lesson_file(card["id"]) is None:
        return {"hit": False, "card_id": card["id"], "title": card["title"]}
    return {
        "hit": True,
        "card_id": card["id"],
        "title": entry.get("title") or card["title"],
        "subject": entry.get("subject") or card["subject"],
        "grade": entry.get("grade") or card["grade"],
        "score": score,
        "turn_id": f"{BUILTIN_TURN_PREFIX}{card['id']}",
        "url": f"/api/knowledge-cards/builtin-lessons/{card['id']}/lesson.html",
    }


@router.get("/knowledge-cards/player/engine.js")
async def serve_player_engine():
    """外置播放器共享引擎（Phase 4b）。全库一份，由打包管线预编译。"""
    from fastapi.responses import Response

    from deeptutor.services.feature_flags import feature_enabled
    from deeptutor.services.knowledge_cards.store import player_engine_file

    if not feature_enabled("knowledge_micro_lessons"):
        return Response("// 知识点微课已关闭", status_code=404, media_type="application/javascript")
    path = player_engine_file()
    if path is None:
        return Response("// 播放器引擎未打包", status_code=404, media_type="application/javascript")
    return Response(
        path.read_bytes(),
        media_type="application/javascript",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.get("/knowledge-cards/builtin-lessons/{card_id}/scene.js")
async def serve_builtin_lesson_scene(card_id: str):
    """内置课外置场景（编译后的 Lesson.tsx + 旁白音频）。"""
    from fastapi.responses import Response

    from deeptutor.services.feature_flags import feature_enabled
    from deeptutor.services.knowledge_cards.store import builtin_scene_file

    if not feature_enabled("knowledge_micro_lessons"):
        return Response("// 知识点微课已关闭", status_code=404, media_type="application/javascript")
    path = builtin_scene_file(card_id)
    if path is None:
        return Response(
            "// 该内置课没有外置场景", status_code=404, media_type="application/javascript"
        )
    return Response(
        path.read_bytes(),
        media_type="application/javascript",
        headers={"Cache-Control": "public, max-age=86400"},
    )


#: 外置壳页（Phase 4b）：与 runtime.PAGE 同款样式/片头卡，但脚本换成
#: 共享引擎 + 逐课场景两个绝对 URL，讲解边界/插图从 shell.json 注入。
_SHELL_PAGE = """<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600&family=Geist+Mono:wght@400;500&family=Lora:ital,wght@0,400;0,500;0,600;1,500&display=swap" rel="stylesheet">
<style>
* {{ box-sizing: border-box }}
html, body {{ margin: 0; background: #fdfcf9 }}
#player {{ width: 100%; max-width: 1280px; margin: 0 auto }}
#lk-intro {{
  position: absolute; top: 0; left: 50%; transform: translateX(-50%);
  width: 100%; max-width: 1280px; aspect-ratio: 16 / 9; z-index: 10;
  display: flex; flex-direction: column; justify-content: center; align-items: center;
  padding: 0 72px; text-align: center; background: #fdfcf9; pointer-events: none;
  transition: opacity .45s ease; border-bottom: 1px solid #e6decc;
}}
#lk-intro.is-hidden {{ opacity: 0; visibility: hidden }}
#lk-intro .lk-kicker {{
  position: absolute; top: 30%; left: 50%; transform: translateX(-50%);
  font: 500 16px/1.4 Geist, system-ui, sans-serif; letter-spacing: .18em;
  color: #b0501e; text-transform: uppercase; white-space: nowrap;
}}
#lk-intro h1 {{
  margin: 0; font: 600 clamp(40px, 5.2vw, 84px)/1.22 Lora, "Songti SC", serif;
  color: #2b2622; max-width: 100%; text-wrap: balance;
}}
#lk-intro .lk-hint {{
  position: absolute; top: 64%; left: 50%; transform: translateX(-50%);
  font: 400 16px/1.5 Geist, system-ui, sans-serif; color: #8a857e;
  display: inline-flex; align-items: center; gap: 9px; white-space: nowrap;
}}
#lk-intro .lk-play {{
  width: 38px; height: 38px; border-radius: 50%;
  border: 1.5px solid #b0501e; color: #b0501e; display: inline-grid; place-items: center;
}}
#lk-limits {{
  max-width: 1280px; margin: 10px auto 28px; padding: 0 10px;
  font: 400 13px/1.7 Geist, system-ui, sans-serif; color: #8a857e;
  display: flex; flex-wrap: wrap; gap: 4px 10px; align-items: baseline;
}}
#lk-limits b {{ font-weight: 600; color: #6f6a63 }}
#lk-limits ul {{ margin: 0; padding: 0; list-style: none; display: flex; flex-wrap: wrap; gap: 4px 10px }}
#lk-limits li::before {{ content: "·"; margin-right: 6px; color: #b0501e }}
</style>
</head>
<body>
<div id="player"></div>
<div id="lk-intro" role="note" aria-label="{title}">
  <div class="lk-kicker">{kicker}</div>
  <h1>{title}</h1>
  <div class="lk-hint"><span class="lk-play">▶</span>{hint}</div>
</div>
{limits_html}
<script>
(function () {{
  var intro = document.getElementById('lk-intro');
  if (!intro) return;
  if (location.search.indexOf('frame=') >= 0 || location.search.indexOf('intro=0') >= 0) {{
    intro.remove();
    return;
  }}
  var hide = function () {{
    intro.classList.add('is-hidden');
    window.removeEventListener('pointerdown', hide);
    window.removeEventListener('keydown', hide);
  }};
  window.addEventListener('pointerdown', hide);
  window.addEventListener('keydown', hide);
}})();
</script>
<script>window.__LK_ILLUSTRATION__ = {illustration_src};</script>
<script src="{engine_url}"></script>
<script src="{scene_url}"></script>
</body>
</html>
"""


@router.get("/knowledge-cards/builtin-lessons/{card_id}/lesson.html")
async def serve_builtin_lesson(card_id: str):
    """内置课 HTML 本体。

    已外置（Phase 4b）→ 返回轻量壳页（共享引擎 + 逐课场景）；
    未外置 → 回退自包含 lesson.html（原产物，逐课带引擎）。
    """
    from fastapi.responses import HTMLResponse

    from deeptutor.services.feature_flags import feature_enabled
    from deeptutor.services.knowledge_cards.store import (
        builtin_scene_file,
        builtin_shell_data,
        builtin_lesson_file,
    )

    if not feature_enabled("knowledge_micro_lessons"):
        return HTMLResponse("<h1>知识点微课已关闭</h1>", status_code=404)
    path = builtin_lesson_file(card_id)
    if path is None:
        return HTMLResponse("<h1>内置课不存在</h1>", status_code=404)
    if builtin_scene_file(card_id) is not None:
        shell = builtin_shell_data(card_id) or {}
        is_zh = str(shell.get("language") or "zh").startswith("zh")
        cleaned = [str(x).strip() for x in (shell.get("limits") or []) if str(x).strip()][:3]
        limits_html = ""
        if cleaned:
            label = "本片简化了" if is_zh else "Simplified here"
            items = "".join(f"<li>{x}</li>" for x in cleaned)
            limits_html = f'<div id="lk-limits"><b>{label}</b><ul>{items}</ul></div>'
        title = str(shell.get("title") or ("视频讲解" if is_zh else "Video lesson"))
        html = _SHELL_PAGE.format(
            lang="zh-CN" if is_zh else "en",
            title=title,
            kicker="知识微课 · LinKey" if is_zh else "Knowledge micro-lesson · LinKey",
            hint="点击画面开始播放" if is_zh else "Click to start",
            limits_html=limits_html,
            illustration_src=json.dumps(shell.get("illustration") or None),
            engine_url="/api/knowledge-cards/player/engine.js",
            scene_url=f"/api/knowledge-cards/builtin-lessons/{card_id}/scene.js",
        )
        return HTMLResponse(html)
    return HTMLResponse(path.read_bytes())


def _subject_sort_key(subject: str) -> tuple[int, str]:
    order = {"math": 0, "physics": 1, "chemistry": 2, "biology": 3}
    key = str(subject or "").strip()
    return (order.get(key, 9), key)


def _grade_sort_key(grade: str) -> tuple[int, float, str]:
    """Human order for 七年级上 / 八年级下 / 必修第一册 / 选择性必修1.

    Plain lexicographic order puts 九年级 before 八年级 and mixes 必修 with
    junior volumes, which made the micro-lesson grade filter look scrambled.
    """
    text = str(grade or "").strip()
    junior = re.match(r"^([一二三四五六七八九])年级\s*(上|下|全)?$", text)
    if junior:
        digits = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
        semesters = {"上": 0.0, "下": 1.0, "全": 0.5}
        return (0, digits[junior.group(1)] * 2 + semesters.get(junior.group(2) or "上", 0.0), text)
    book = re.match(r"^(选择性必修|必修)\s*第?\s*([0-9一二三四五六七八九十]+)\s*(.*)$", text)
    if book:
        prefix = 200 if book.group(1) == "选择性必修" else 100
        token = book.group(2)
        try:
            number = int(token)
        except ValueError:
            cn = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
            number = cn.get(token, 99)
        return (1, float(prefix + number), text)
    return (2, 0.0, text)


@router.get("/knowledge-cards/sync/status")
async def knowledge_sync_status() -> dict[str, Any]:
    from deeptutor.services.knowledge_sync import sync_status

    return sync_status()


@router.post("/knowledge-cards/sync")
async def knowledge_sync_now(force: bool = False) -> dict[str, Any]:
    from deeptutor.services.knowledge_sync import sync_from_cloud

    return await sync_from_cloud(force=force)


_LESSON_MAP_CACHE: dict[str, Any] = {"key": None, "at": 0.0, "data": None}


async def lesson_map() -> dict[str, dict[str, Any]]:
    """card_id -> available micro-lesson (local built-in fills, cloud overrides).

    Shared by the knowledge library and lesson-context endpoints so both show
    the same availability/source/duration for a knowledge point.
    Cloud catalog is cached briefly so library polling does not hit the network
    (and serialize multi-MB JSON) on every request.
    """
    import time
    from deeptutor.services.knowledge_cards.store import (
        builtin_lesson_file,
        lessons_root,
        load_manifest,
    )

    cloud_base = cloud_lessons_base()
    manifest_path = (lessons_root() or Path(".")) / "manifest.json"
    local_stamp = manifest_path.stat().st_mtime_ns if manifest_path.is_file() else 0
    cache_key = (cloud_base, local_stamp)
    now = time.time()
    cached = _LESSON_MAP_CACHE.get("data")
    if (
        isinstance(cached, dict)
        and _LESSON_MAP_CACHE.get("key") == cache_key
        and now - float(_LESSON_MAP_CACHE.get("at") or 0) < 30.0
    ):
        return dict(cached)

    lesson_by_card: dict[str, dict[str, Any]] = {}
    for cid, entry in (load_manifest().get("lessons") or {}).items():
        # A manifest row whose local file was removed must not shadow a valid
        # cloud lesson; otherwise the card advertises a lesson that cannot open.
        if builtin_lesson_file(str(cid)) is None:
            continue
        lesson_by_card[str(cid)] = {
            "lesson_id": f"{cid}:standard",
            "turn_id": f"{BUILTIN_TURN_PREFIX}{cid}",
            "duration_s": int(entry.get("duration_s") or 0),
            "source": "local",
        }

    cloud_failed = False
    if cloud_base:
        try:
            import httpx

            # 异步请求：同步 httpx 会卡住单进程 uvicorn 的事件循环最长 2 秒。
            async with httpx.AsyncClient(timeout=2) as client:
                resp = await client.get(f"{cloud_base}/v1/lessons")
            if resp.status_code == 200:
                for row in resp.json().get("lessons") or []:
                    if row.get("published") is False:
                        continue
                    cid = row.get("card_id")
                    lid = row.get("lesson_id")
                    if not cid or not lid:
                        continue
                    cid = str(cid)
                    safe = str(lid).replace(":", "_").replace("/", "_")
                    # 云端自动发布的最新课件优先于本地内置旧种子课，保证云端迭代能同步到应用端。
                    lesson_by_card[cid] = {
                        "lesson_id": lid,
                        "turn_id": "cloud_" + safe,
                        "duration_s": row.get("duration_s") or 0,
                        "source": "cloud",
                    }
            else:
                cloud_failed = True
        except Exception as exc:  # noqa: BLE001
            cloud_failed = True
            logger.warning("cloud lesson list failed: %s", exc)
    if not cloud_failed:
        _LESSON_MAP_CACHE.update(key=cache_key, at=time.time(), data=dict(lesson_by_card))
    return lesson_by_card


@router.get("/knowledge-cards/library")
async def knowledge_library(
    subject: str = "",
    grade: str = "",
    q: str = "",
    only_with_lessons: bool = False,
) -> dict[str, Any]:
    """知识点微课库：本地知识点 + 课件可用性，按学科/年级/章节分组。"""
    from deeptutor.services.feature_flags import feature_enabled

    if not feature_enabled("knowledge_micro_lessons"):
        return {
            "total": 0,
            "covered": 0,
            "returned": 0,
            "groups": [],
            "disabled": True,
            "error": "knowledge-micro-lessons-disabled",
        }
    from deeptutor.services.knowledge_cards.store import (
        _resolve_knowledge_subdir,
        list_cards,
        load_manifest,
    )

    points: list[dict[str, Any]] = []
    k12_root = _resolve_knowledge_subdir("k12")
    index_path = (k12_root / "index.json") if k12_root is not None else None
    if index_path is not None and index_path.is_file():
        try:
            data = json.loads(index_path.read_text(encoding="utf-8"))
            points = data.get("points") or []
        except (OSError, ValueError):
            logger.warning("knowledge k12 index unreadable: %s", index_path)
    if not points:
        points = [
            {
                "id": c.get("id"), "subject": c.get("subject"), "grade": c.get("grade"),
                "chapter": c.get("chapter"), "title": c.get("title"),
                "stage": "", "prerequisites": c.get("prerequisites") or [],
                "visual_needs": c.get("visual_needs") or [],
            }
            for c in list_cards()
        ]
    # Cloud knowledge points are additive, but once the versioned snapshot has
    # caught up the local index already contains them; avoid downloading the
    # (multi-MB) full cloud point list on every library refresh/poll.
    try:
        from deeptutor.services.knowledge_sync import sync_status

        synced_total = int(
            (sync_status().get("counts") or {}).get("knowledge_points") or 0
        )
    except Exception:  # noqa: BLE001
        synced_total = 0
    if synced_total == 0 or len(points) < synced_total:
        cloud_points = await _cloud_get("/v1/knowledge-points", timeout=5.0)
        if isinstance(cloud_points, dict) and isinstance(cloud_points.get("points"), list):
            known_ids = {str(p.get("id") or "") for p in points if isinstance(p, dict)}
            for item in cloud_points["points"]:
                if not isinstance(item, dict):
                    continue
                pid = str(item.get("id") or "").strip()
                if pid and pid not in known_ids:
                    points.append(item)
                    known_ids.add(pid)

    # 本地内置课先占位：本地文件随安装包一起存在，打开零等待；云端只在
    # 本地没有这节课时补位，避免云端某个对象缺失把本来能看的课顶掉。
    lesson_by_card = await lesson_map()

    query = q.strip().lower()
    rows: list[dict[str, Any]] = []
    for p in points:
        pid = str(p.get("id") or "")
        if subject and p.get("subject") != subject:
            continue
        if grade and p.get("grade") != grade:
            continue
        if query and query not in str(p.get("title") or "").lower():
            continue
        lesson = lesson_by_card.get(pid)
        if only_with_lessons and not lesson:
            continue
        rows.append({**p, "lesson": lesson})

    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for p in points:
        pid = str(p.get("id") or "")
        key = (str(p.get("subject") or ""), str(p.get("grade") or ""))
        g = groups.setdefault(key, {
            "subject": key[0], "grade": key[1], "total": 0, "covered": 0, "items": [],
        })
        g["total"] += 1
        if pid in lesson_by_card:
            g["covered"] += 1
    for p in rows:
        key = (str(p.get("subject") or ""), str(p.get("grade") or ""))
        groups[key]["items"].append(p)

    ordered = [g for g in groups.values() if g["items"]]
    ordered.sort(key=lambda g: (_subject_sort_key(g["subject"]), _grade_sort_key(g["grade"])))
    covered = sum(1 for p in points if str(p.get("id") or "") in lesson_by_card)
    return {
        "total": len(points),
        "covered": covered,
        "returned": len(rows),
        "groups": ordered,
    }


@router.get("/knowledge-cards/kg-diagnosis")
async def kg_diagnosis_get(
    kp_id: str = "",
    kp: str = "",
    q: str = "",
    subject: str = "",
    child_id: str = "",
) -> dict[str, Any]:
    return _kg_diagnosis_response(
        kp_id=kp_id, kp=kp, question_text=q, subject=subject, child_id=child_id
    )


@router.post("/knowledge-cards/kg-diagnosis")
async def kg_diagnosis_post(payload: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    tags = body.get("error_tags")
    ids = body.get("mistake_ids")
    return _kg_diagnosis_response(
        kp_id=str(body.get("kp_id") or ""),
        kp=str(body.get("kp") or ""),
        question_text=str(body.get("question_text") or body.get("q") or ""),
        error_tags=[str(x) for x in tags] if isinstance(tags, list) else [],
        mistake_ids=[str(x) for x in ids] if isinstance(ids, list) else [],
        subject=str(body.get("subject") or ""),
        child_id=str(body.get("child_id") or ""),
    )


def _kg_diagnosis_response(
    *,
    kp_id: str = "",
    kp: str = "",
    question_text: str = "",
    error_tags: list[str] | None = None,
    mistake_ids: list[str] | None = None,
    subject: str = "",
    child_id: str = "",
) -> dict[str, Any]:
    """本地确定性学习诊断（先修缺口 / 错因 / 教材证据 / 练习建议）。失败开放。"""
    try:
        from deeptutor.services import profiles
        from deeptutor.services.kg_diagnosis import diagnose

        resolved_child = profiles.resolve(child_id)
        return diagnose(
            kp_id=kp_id,
            kp=kp,
            question_text=question_text,
            error_tags=error_tags or [],
            mistake_ids=mistake_ids or [],
            subject=subject,
            child_id=resolved_child,
        )
    except Exception as exc:  # noqa: BLE001 — 诊断只是增强，不影响薄弱点页面
        logger.warning("kg-diagnosis endpoint failed: %s", exc)
        return {
            "ok": False,
            "matched": False,
            "target": None,
            "probable_causes": [],
            "prerequisites": [],
            "gaps": [],
            "evidence": [],
            "actions": [],
            "notes": ["诊断暂不可用，已跳过。"],
            "visibility": "local-only",
        }


def _interactive_figure_html_response(figure_id: str, *, embed: bool = False):
    """离线交互 HTML 响应（沙箱 iframe 用，禁止任何网络请求）。"""
    from fastapi.responses import HTMLResponse

    from deeptutor.services.interactive_figures import load_figure_html

    html = load_figure_html(figure_id, embed=embed)
    if html is None:
        return HTMLResponse(
            "<!doctype html><meta charset='utf-8'><title>Not found</title>",
            status_code=404,
        )
    return HTMLResponse(
        html,
        headers={
            "Cache-Control": "public, max-age=86400",
            "X-Content-Type-Options": "nosniff",
            # 图解只允许内联脚本/样式、data/blob 资源，禁止任何网络请求。
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'unsafe-inline'; "
                "style-src 'unsafe-inline'; img-src data: blob:; "
                "font-src data:; connect-src 'none'; form-action 'none'; "
                "base-uri 'none'; frame-ancestors 'self'"
            ),
        },
    )


@router.get("/knowledge-cards/interactive-figures")
async def list_interactive_figures(
    subject: str = "", grade: str = "", card_id: str = "", q: str = ""
) -> dict[str, Any]:
    """交互教学图解目录（Teachable Figures 试点：离线 HTML，不触网）。"""
    from deeptutor.services.interactive_figures import list_figures

    figures = list_figures(
        subject=subject,
        grade=grade,
        card_id=card_id,
        query=q,
        html_prefix="/api/knowledge-cards/interactive-figures",
    )
    return {"ok": True, "total": len(figures), "figures": figures}


@router.get("/knowledge-cards/interactive-figures/match")
async def match_interactive_figure(
    card_id: str = "",
    title: str = "",
    definition: str = "",
    subject: str = "",
) -> dict[str, Any]:
    """知识点 → 匹配的交互图解；未命中返回 null。"""
    from deeptutor.services.interactive_figures import match_figure

    card = get_card(card_id) if card_id else None
    figure = match_figure(
        card,
        card_id=card_id,
        title=title,
        definition=definition,
        subject=subject,
        html_prefix="/api/knowledge-cards/interactive-figures",
    )
    return {"ok": True, "figure": figure}


@router.get("/knowledge-cards/interactive-figures/{figure_id}/html")
async def serve_interactive_figure_html(figure_id: str):
    """返回可嵌入沙箱 iframe 的离线交互图解 HTML。"""
    return _interactive_figure_html_response(figure_id)


@router.get("/experiments")
async def list_experiments(
    subject: str = "", grade: str = "", q: str = ""
) -> dict[str, Any]:
    """「做实验」栏目目录：离线交互实验 HTML，不触网。"""
    from deeptutor.services.interactive_figures import list_figures

    figures = list_figures(
        subject=subject,
        grade=grade,
        query=q,
        html_prefix="/api/experiments",
    )
    return {"ok": True, "total": len(figures), "figures": figures}


@router.get("/experiments/match")
async def match_experiment(
    card_id: str = "",
    title: str = "",
    definition: str = "",
    subject: str = "",
) -> dict[str, Any]:
    """知识点 → 匹配实验；未命中返回 null。"""
    from deeptutor.services.interactive_figures import match_figure

    card = get_card(card_id) if card_id else None
    figure = match_figure(
        card,
        card_id=card_id,
        title=title,
        definition=definition,
        subject=subject,
        html_prefix="/api/experiments",
    )
    return {"ok": True, "figure": figure}


@router.get("/experiments/{experiment_id}/html")
async def serve_experiment_html(experiment_id: str):
    """返回实验栏目用的离线 HTML。"""
    return _interactive_figure_html_response(experiment_id, embed=True)


@router.get("/experiments/{experiment_id}")
async def get_experiment(experiment_id: str) -> dict[str, Any]:
    """单个实验元数据。"""
    from deeptutor.services.interactive_figures import figure_by_id

    figure = figure_by_id(experiment_id, html_prefix="/api/experiments")
    if figure is None:
        return {"ok": False, "found": False, "experiment": None}
    return {"ok": True, "found": True, "experiment": figure}


@router.post("/experiments/custom")
async def create_custom_experiment(payload: dict[str, Any] | None = Body(default=None)):
    """新增一个本地实验（离线 HTML + 元数据，写入用户数据目录）。"""
    from fastapi.responses import JSONResponse

    from deeptutor.services.interactive_figures import save_user_figure

    figure, errors = save_user_figure(payload or {})
    if figure is None:
        return JSONResponse(
            status_code=400,
            content={"ok": False, "errors": errors or ["保存失败"]},
        )
    figure["html_url"] = f"/api/experiments/{figure['id']}/html"
    return {"ok": True, "experiment": figure}


@router.delete("/experiments/custom/{experiment_id}")
async def delete_custom_experiment(experiment_id: str):
    """删除一个用户新增的实验（内置实验不可删除）。"""
    from fastapi.responses import JSONResponse

    from deeptutor.services.interactive_figures import delete_user_figure

    if not delete_user_figure(experiment_id):
        return JSONResponse(
            status_code=404,
            content={"ok": False, "errors": ["没有找到这个本地实验"]},
        )
    return {"ok": True}


# ⚠️ 通配路由必须最后声明：/knowledge-cards/{card_id} 会吞掉
# /knowledge-cards/builtin-lessons 等具名路径（FastAPI 按声明顺序匹配）。
def _learning_panel(card: dict[str, Any]) -> dict[str, Any]:
    from deeptutor.services import curriculum_context as cc
    from deeptutor.services.teaching_plan import _review_card

    cid = card["id"]

    def links(getter):
        return [{"id": row["id"], "name": row["name"], "strength": row["strength"], "review": row["review"]}
                for row in getter(cid, depth=1, include_unreviewed=False)
                if row.get("review") in ("human_reviewed", "ai_reviewed")
                and row.get("strength") in ("hard", "soft")
                and row["id"] != cid and get_card(row["id"]) is not None]

    from deeptutor.services.knowledge_cards.connections import connections
    before = links(cc.prerequisites_of)
    related = [dict(item, relation="prerequisite") for item in before]
    return {"title": card.get("title") or cid, "review": _review_card(card, related, None),
            "before": before, "after": links(cc.successors_of),
            "connections": connections(card, get_card)}


@router.get("/knowledge-cards/review/{card_id}")
def review_local_card(card_id: str) -> dict[str, Any]:
    """Never fall back to a remote lookup for personal review activity."""
    card = get_card(card_id)
    if not card:
        return {"review": None}
    panel = _learning_panel(card)
    # Preserve the compact review-queue contract. Full cards carry edge metadata.
    for side in ("before", "after"):
        panel[side] = [{"id": link["id"], "name": link["name"]} for link in panel[side]]
    return panel


@router.post("/knowledge-cards/review-labels")
def local_review_labels(payload: dict) -> dict[str, Any]:
    ids = payload.get("ids")
    labels = {}
    for cid in ids[:100] if isinstance(ids, list) else []:
        if isinstance(cid, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,150}", cid):
            c = get_card(cid)
            if c:
                labels[cid] = c.get("title") or cid
    return {"labels": labels}


@router.get("/knowledge-cards/{card_id}")
async def get_knowledge_card(card_id: str) -> dict[str, Any]:
    card = get_card(card_id)
    if card is not None:
        payload: dict[str, Any] = {"found": True, "card": _card_view(card, full=True)}
        try:
            payload["card"]["learning"] = _learning_panel(card)
        except (KeyError, ValueError, TypeError, AttributeError):
            logger.warning("Skipping malformed review metadata")
        try:
            from deeptutor.services.knowledge_cards.crosswalk import crosswalk_for

            group = crosswalk_for(card_id)
            if group:
                payload["crosswalk"] = group
        except Exception:  # noqa: BLE001 — mapping is additive metadata
            pass
        return payload
    cloud = await _cloud_get(f"/v1/cards/{card_id}")
    if isinstance(cloud, dict) and cloud.get("found") and isinstance(cloud.get("card"), dict):
        payload = {"found": True, "card": cloud["card"], "cloud": True}
        try:
            from deeptutor.services.knowledge_cards.crosswalk import crosswalk_for

            group = crosswalk_for(card_id)
            if group:
                payload["crosswalk"] = group
        except Exception:  # noqa: BLE001
            pass
        return payload
    return {"found": False, "card": None}


__all__ = ["router", "BUILTIN_TURN_PREFIX"]


@router.get("/offline-pilot")
async def offline_pilot_catalog():
    from deeptutor.services.offline_pilot import catalog
    from deeptutor.services.offline_cache import status
    return {"items": list(catalog()), "cache": status()}


@router.get("/offline-pilot/{card_id}")
async def offline_pilot_lesson(card_id: str):
    from fastapi import HTTPException
    from deeptutor.services.offline_pilot import LESSONS, verified
    if card_id not in LESSONS:
        raise HTTPException(status_code=404, detail="Unknown pilot")
    try:
        from deeptutor.services.offline_cache import playback
        item, html = playback(card_id)
    except (KeyError, ValueError, OSError):
        raise HTTPException(status_code=503, detail="Local resource unavailable") from None
    return {"html": html, "sha256":item["sha256"]}

from fastapi import Request, Response, HTTPException


@router.get("/offline-pilot/package/{card_id}")
def export_bundle(card_id: str):
    from deeptutor.services.offline_cache import bundle, LESSONS
    if card_id not in LESSONS:
        raise HTTPException(404)
    return Response(bundle(card_id), media_type="application/zip")


@router.post("/offline-pilot/cache/{card_id}")
async def import_bundle(card_id: str, request: Request):
    from deeptutor.services.offline_cache import install, LIMIT, status, LESSONS
    if card_id not in LESSONS:
        raise HTTPException(404)
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > LIMIT:
            raise HTTPException(413)
        raw.extend(chunk)
    try:
        install(card_id, raw)
    except ValueError:
        raise HTTPException(422, "Invalid local bundle") from None
    return {"cache": status()}


@router.delete("/offline-pilot/cache/{card_id}")
def clear_bundle(card_id: str):
    from deeptutor.services.offline_cache import target, status, LESSONS
    if card_id not in LESSONS:
        raise HTTPException(404)
    target(card_id).unlink(missing_ok=True)
    return {"cache": status()}
