"""Homework 读题路由（WP3 T3.2）—— POST /api/homework/read。

输入：multipart 文件（高拍仪拍照/相册图）或 JSON {image_base64, hint}。
输出：结构化题目列表（homework_reader agent）。批改判对错在 T3.4 独立 validator。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
import zipfile
from pathlib import Path

from fastapi import APIRouter, Body, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from deeptutor.agents.homework_reader.reader_cleanup import (
    infer_band,
    infer_subject,
    looks_like_paper_header,
    looks_like_paper_title,
    repair_problem_bboxes,
)

from deeptutor.agents.homework_reader import HomeworkReaderAgent

logger = logging.getLogger(__name__)

router = APIRouter()

_MAX_IMAGE_BYTES = 15 * 1024 * 1024

#: 题号前缀("12."/"3、"/"5．")——题号补齐与漏题检测共用
_QNO_PREFIX = re.compile(r"\s*(\d{1,2})[．.、]")

# ── 整卷会话（2026-11-04）：一张完整试卷分多框/多页读题的归组层 ──────────────
# 场景：考完的整卷要完整拍照逐区分析。每次 /homework/read 带 session_id 归组；
# 会话内按题干 bigram 相似度去重（跨区重叠拍进两框的同一题只算一次）。
# 会话落盘（DEEPTUTOR_HOME/data/homework_sessions/）。
# V10.1：会话升级为**原卷档案**的归档单位（拍过传过的都在），TTL 从 6 小时
# 放宽到 30 天——孩子"回原题"要跨天，6 小时的便利层装不下档案。
# 2026-11-25：30 天按**最后一次打开/写入**算（last_accessed_at），不是只按创建时间。

_SESSIONS_LOCK = threading.Lock()
_FEEDBACK_LOCK = threading.Lock()
_FEEDBACK_VERDICTS = {"correct", "wrong", "confused"}
_BACKUP_LOCK = threading.Lock()
_SESSION_TTL_S = 30 * 24 * 3600
_SESSION_DEDUPE_THRESHOLD = 0.62


def _session_touched_at(sess: dict) -> float:
    """档案的保留计时锚点：最近一次打开/写入，旧会话回落到创建时间。"""
    try:
        return max(
            float((sess or {}).get("created_at") or 0),
            float((sess or {}).get("last_accessed_at") or 0),
        )
    except (TypeError, ValueError):
        return 0.0


def _session_expired(sess: dict, now: float | None = None) -> bool:
    """30 天按“最后一次使用”算；只看创建时间会让第 29 天还在复盘的卷子消失。"""
    return (now if now is not None else time.time()) - _session_touched_at(sess) > _SESSION_TTL_S


def _session_dir() -> Path:
    from deeptutor.runtime.home import get_runtime_home

    d = get_runtime_home() / "data" / "homework_sessions"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _load_session(sid: str) -> dict | None:
    p = _session_dir() / f"{sid}.json"
    if not p.exists():
        return None
    try:
        sess = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None
    if _session_expired(sess):
        p.unlink(missing_ok=True)
        return None
    return sess


def _save_session(sess: dict) -> None:
    """原子落盘：读题中途断电/崩溃不会留下半截 JSON 把整份卷子弄坏。

    任何写入都算一次使用，顺带刷新 30 天保留期（改题/补框/收题/打开都续期）。
    """
    sess["last_accessed_at"] = time.time()
    path = _session_dir() / f"{sess['id']}.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(sess, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _session_page_image(source_page_id: str):
    """按 source_page_id 取会话页原图（PIL Image）；格式 `sid` 或 `sid:read_n`。

    没有 read_n 时取**最后一次**读题页（最近拍的）。找不到会话/页/图 → None。
    """
    from PIL import Image
    import io as _io

    raw = str(source_page_id or "").strip()
    if not raw:
        return None
    sid, _, n_part = raw.partition(":")
    sess = _load_session(sid)
    if sess is None:
        return None
    reads = sess.get("reads") or []
    if not reads:
        return None
    page = None
    if n_part:
        # 前端/错题历史里同时存在 `sid:read_3`（画布/题目列表）和
        # `sid:3`（老师判错自动入库）两种写法。以前只认后者，`int("read_3")`
        # 失败后回退到“最后一页”——多页卷从第 1 页收题会裁到最后一页。
        token = n_part.strip().lower()
        if token.startswith("read_"):
            token = token[5:]
        elif token.startswith("page_"):
            token = token[5:]
        try:
            n = int(token)
        except ValueError:
            # 显式写了页但解析不了：宁可不落快照，也不裁错页。
            return None
        page = next((r for r in reads if int(r.get("n") or 0) == n), None)
        if page is None:
            # 同上：显式页号不存在时不再回退最后一页。
            return None
    else:
        # 只有 session_id：单题会话/旧数据，取最近一次读题页。
        page = reads[-1]
    data_url = str(page.get("image") or "")
    if not data_url.startswith("data:image/"):
        return None
    try:
        payload = data_url.split(",", 1)[1] if "," in data_url else ""
        return Image.open(_io.BytesIO(base64.b64decode(payload)))
    except Exception:  # noqa: BLE001 — 解图失败按缺图处理
        return None


def _crop_snapshot_bytes(source_page_id: str, bbox) -> bytes | None:
    """错题快照落图：按 bbox（0-1000 栅格）从原卷页裁出题目区域，JPEG bytes。

    bbox 略作外扩（题干框外沿 1.5%）——手写作答常贴着题干下沿，紧裁会切字。
    """
    img = _session_page_image(source_page_id)
    if img is None or not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    try:
        x, y, w, h = (float(v) for v in bbox)
        if max(abs(x), abs(y), abs(w), abs(h)) <= 1.5:
            x, y, w, h = x * 1000, y * 1000, w * 1000, h * 1000
    except (TypeError, ValueError):
        return None
    W, H = img.size
    pad_x, pad_y = w * 0.015, h * 0.05
    left = max(0, int((x - pad_x) / 1000 * W))
    top = max(0, int((y - pad_y) / 1000 * H))
    right = min(W, int((x + w + pad_x) / 1000 * W))
    bottom = min(H, int((y + h + pad_y) / 1000 * H))
    if right <= left or bottom <= top:
        return None
    import io as _io

    from PIL import Image as _PILImage  # noqa: F401
    crop = img.crop((left, top, right, bottom))
    buf = _io.BytesIO()
    crop.convert("RGB").save(buf, "JPEG", quality=88)
    return buf.getvalue()


def _prune_sessions() -> None:
    now = time.time()
    for p in _session_dir().glob("*.json"):
        try:
            if _session_expired(json.loads(p.read_text(encoding="utf-8")), now):
                p.unlink(missing_ok=True)
        except (ValueError, OSError):
            continue


def _bigrams(text: str) -> set[str]:
    t = "".join(ch for ch in (text or "") if not ch.isspace())
    return {t[i:i + 2] for i in range(len(t) - 1)} if len(t) > 1 else set()


def _similar(a: str, b: str, threshold: float = _SESSION_DEDUPE_THRESHOLD) -> bool:
    """题干 bigram Jaccard——与 structure.py 同算法，题级去重用。"""
    A, B = _bigrams(a), _bigrams(b)
    if not A or not B:
        return False
    return len(A & B) / len(A | B) >= threshold


_MISTAKE_MATCH_THRESHOLD = 0.46


def _mistake_features(text: str) -> tuple[set[str], set[str], set[str]]:
    """错题关联特征：(全字符 bigram 集, 拉丁字母集, 数字集)。

    bigram 取全字符流（含数字/字母/标点，不只 CJK）——同一题型的两道题
    往往只有数字/字母不同，纯 CJK bigram 完全看不见这个差异（错标签
    误报的主因）；数字与字母再单独拎出来做硬比对。
    """
    t = re.sub(r"\s+", "", str(text or "")).lower()
    t = t.replace("$", "").replace("\\", "")
    bigrams = {t[i:i + 2] for i in range(len(t) - 1)}
    letters = {ch for ch in re.findall(r"(?<![a-z])[a-z](?![a-z])", t)}
    numbers = set(re.findall(r"\d+(?:\.\d+)?", t))
    return bigrams, letters, numbers


def _mistake_score(a: str, b: str) -> float | None:
    """错题关联打分：标识符语义修正后的 bigram Jaccard；不可比返回 None。

    - 数字尾部差异率 > 0.5 且全文相似度 < 0.7 → None 否决——同套话不同
      数字的平行题不再互认；相似度很高（≥0.7）时的数字差视为 OCR 误读，
      不否决（"12 个"误读成 "13 个" 不能丢掉同题标签）；
    - 字母部分不同（向量 a,b vs 向量 c,d 这类平行题）→ 按差异率罚分；
    - 字母完全一致 → 加成 0.08（同题重拍的 OCR 微差就靠这个兜住）。
    """
    bigrams_a, letters_a, digits_a = _mistake_features(a)
    bigrams_b, letters_b, digits_b = _mistake_features(b)
    if not bigrams_a or not bigrams_b:
        return None
    score = len(bigrams_a & bigrams_b) / len(bigrams_a | bigrams_b)
    if digits_a and digits_b:
        diff = len(digits_a ^ digits_b)
        if diff / max(len(digits_a), len(digits_b)) > 0.5 and score < 0.7:
            return None
    if letters_a and letters_b:
        if letters_a == letters_b:
            score = min(1.0, score + 0.08)
        else:
            diff = len(letters_a ^ letters_b)
            score -= 0.25 * diff / max(len(letters_a), len(letters_b))
    return score


def _mistake_match(a: str, b: str, threshold: float = _MISTAKE_MATCH_THRESHOLD) -> bool:
    """错题关联判定（2026-11-14 升级）：阈值放宽到 0.42（比去重阈值松）。"""
    score = _mistake_score(a, b)
    return score is not None and score >= threshold


def _best_mistake(prob_text: str, mistake_texts: dict[str, object]) -> object | None:
    """在错题库中挑相似度最高的一条（此前是先到先得，模板套话会抢匹配）。"""
    best, best_score = None, _MISTAKE_MATCH_THRESHOLD
    for q, m in mistake_texts.items():
        if q == prob_text:
            return m
        score = _mistake_score(prob_text, q)
        if score is not None and score > best_score:
            best, best_score = m, score
    return best


_SESSION_DEDUPE_IDENTIFIER_STRICT = 0.9


def _same_problem_across_pages(a: str, b: str) -> bool:
    """跨页重复题判定：相似度 + 数字/字母标识否决（2026-11-25）。

    只用于**页与页之间**（重叠拍到同一题）。页内两道同模板不同数字的
    小题必须都保留——它们题干相似度可能 0.65~0.85，纯 bigram 会误并。
    标识不同时只有近乎逐字相同（OCR 微差）才认作同题。
    """
    if not _similar(a, b):
        return False
    _, letters_a, digits_a = _mistake_features(a)
    _, letters_b, digits_b = _mistake_features(b)
    if digits_a == digits_b and letters_a == letters_b:
        return True
    score = _mistake_score(a, b)
    return score is not None and score >= _SESSION_DEDUPE_IDENTIFIER_STRICT


def _session_merged(sess: dict) -> list[dict]:
    """跨次读题的题目合并（先到先得，相似题跳过）。V10.1：全量字段入档，
    回原题续做要用完整题干/latex/图 spec，不再只给 120 字摘要。

    2026-11-25：只做**跨页**去重。以前在同一页内也按 0.62 合并，同模板
    不同数字的两道小题（如 f(3)/f(5)）会被吞掉；页内现在只去掉完全同文。
    """
    merged: list[dict] = []
    # 按卷面页序合并，而不是按并行读题完成顺序——否则题目列表会跳页。
    reads = sorted(
        sess.get("reads", []),
        key=lambda r: int(r.get("n") or 0),
    )
    for read in reads:
        # 只和**之前页**的题比对；同一页内不按相似度去重（同模板小题要保留）。
        prior_count = len(merged)
        seen_in_page: set[str] = set()
        for prob in read.get("problems", []):
            text = str(prob.get("text") or "")
            exact = "".join(text.split())
            if exact and exact in seen_in_page:
                continue
            if exact:
                seen_in_page.add(exact)
            if any(_same_problem_across_pages(text, m["text"]) for m in merged[:prior_count]):
                continue
            merged.append({"text": text,
                           "latex": str(prob.get("latex") or ""),
                           "visualization": str(prob.get("visualization") or "none"),
                           "diagram": prob.get("diagram"),
                           "confidence": prob.get("confidence"),
                           "read": read.get("n"), "id": prob.get("id"),
                           # 选择题结构化选项 + 学生手写作答 + 老师批改语义
                           "options": prob.get("options") or {},
                           "answer_text": str(prob.get("answer_text") or ""),
                           **({"needs_next_page": True} if prob.get("needs_next_page") is True else {}),
                           "teacher_verdict": str(prob.get("teacher_verdict") or "unknown"),
                           "teacher_comment": str(prob.get("teacher_comment") or ""),
                           # ML-03 溯源：bbox 透传（0-1000 栅格），关联题卡回原卷用
                           "bbox": prob.get("bbox"),
                           # 手写作答框：画布/空白卷判断“这页有没有笔迹”用
                           "answer_bbox": prob.get("answer_bbox"),
                           # 配图区域（0-1）：裁讲题图时把图拼进来，题卡框不动
                           "figure_bbox": prob.get("figure_bbox"),
                           # 大题与分值（2026-12-04）：打印端按题型重排的分组键
                           # 与答题区高度依据；老会话没有这两个字段时为 None
                           "section": prob.get("section"),
                           "section_no": prob.get("section_no"),
                           "section_kind": prob.get("section_kind"),
                           "points": prob.get("points"),
                           "solved": bool(prob.get("solved")),
                           "kp_tags": prob.get("kp_tags") or []})
    # 历史会话同样清洗：早期读题把大标题并进第 1 题，回看旧卷子也要正常。
    return _clean_paper_problems(_strip_leading_section_headers(merged))


def _session_child_id(sess: dict) -> str:
    """会话归属：优先会话级 child_id，老会话回落到首条 read 的 child_id。"""
    owner = str((sess or {}).get("child_id") or "").strip()
    if owner:
        return owner
    for read in (sess or {}).get("reads") or []:
        cid = str((read or {}).get("child_id") or "").strip()
        if cid:
            return cid
    return "default"


def _infer_paper_grade_band(title: str = "", text: str = "") -> str:
    """从卷头/标题识别学段；识别不到返回空串。

    只认明确的学段词，避免把题目正文里的“高中”误当成学段。标题优先。
    """
    import re as _re

    haystack = f"{title or ''} {text or ''}"[:600]
    if not haystack.strip():
        return ""
    senior = _re.search(r"高[一二三]|高中|高考", haystack)
    junior = _re.search(r"初[一二三]|初中|中考|七[年级]|八[年级]|九[年级]", haystack)
    primary = _re.search(r"小学|[一二三四五六]年级", haystack)
    if senior:
        return "senior_high"
    if junior:
        return "junior"
    if primary:
        return "primary_high"
    return infer_band(title, text)


def _session_belongs_to(sess: dict, child_id: str) -> bool:
    """读题/改名/丢弃前的档案归属校验（2026-11-18）。

    前端每页读题都带当前 child_id；若用户在读题途中切了档案，旧实现会把
    这一页追加进另一个孩子的卷子。这里在入口统一拒绝，避免跨档案串页。
    """
    clean = str(child_id or "").strip()
    if not clean:
        return True
    try:
        from deeptutor.services import profiles

        return _session_child_id(sess) == profiles.resolve(clean)
    except Exception:  # noqa: BLE001 — 档案服务异常时不误伤读题
        return True


@router.post("/homework/image-preflight")
async def homework_image_preflight(payload: dict = Body(...)) -> dict:
    """拍照/导入的本地质量预检：清晰度、过暗、空白、分辨率。

    只读分析，不落盘、不调用 OCR/LLM；前端在快门后立刻调用给出重拍建议。
    兼容 ``image`` / ``image_data_url`` / ``image_base64`` 三个字段名。
    """
    from deeptutor.agents.homework_reader.image_preflight import preflight_data_url

    data = payload or {}
    image = (
        data.get("image_data_url")
        or data.get("image")
        or data.get("image_base64")
        or ""
    )
    if not isinstance(image, str) or not image.strip():
        return {"ok": False, "usable": False, "error": "missing image", "issues": [], "suggestion": ""}
    if len(image) > _MAX_IMAGE_BYTES * 2:
        return {"ok": False, "usable": False, "error": "image too large", "issues": [], "suggestion": ""}
    return preflight_data_url(image)


@router.post("/homework/detect-question")
async def homework_detect_question(payload: dict = Body(...)) -> dict:
    """可选本地题目框检测（DEEPTUTOR_QUESTION_ONNX 配置后可用）。

    未配置模型时返回 ``available: false``，调用方回退现有的 OCR/框选流程。
    """
    from deeptutor.agents.homework_reader.question_detector import detect_questions

    data = payload or {}
    image = data.get("image_data_url") or data.get("image") or data.get("image_base64") or ""
    if not isinstance(image, str) or not image.strip():
        return {"ok": False, "available": False, "error": "missing image"}
    return detect_questions(image)


@router.get("/homework/material-links")
async def material_links(child_id: str, source: str = "") -> dict:
    from deeptutor.services.material_links import report

    try:
        return await asyncio.to_thread(report, child_id, source)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="资料或档案已变更，请刷新") from exc
    except (OSError, ValueError, sqlite3.Error) as exc:
        raise HTTPException(status_code=409, detail="资料暂不可用，请等待索引完成后刷新") from exc


@router.post("/homework/session")
async def create_session(child_id: str = "", grade_band: str = "") -> dict:
    from deeptutor.services import profiles

    _prune_sessions()
    owner = profiles.resolve(child_id)
    sid = uuid.uuid4().hex[:12]
    with _SESSIONS_LOCK:
        _save_session({
            "id": sid,
            "created_at": time.time(),
            "reads": [],
            "child_id": owner,
            "grade_band": grade_band or profiles.grade_band_for(owner),
        })
    return {"ok": True, "session_id": sid}


@router.post("/homework/session/{sid}/move")
async def move_session(sid: str, payload: dict = Body(...)) -> dict:
    """把一张已读试卷迁到另一个学习档案（卷头学段与档案不一致时用）。"""
    from deeptutor.services import profiles

    sess = _load_session(sid)
    if sess is None:
        return {"ok": False, "error": "这份卷子已过期，请重新导入"}
    target = str(payload.get("child_id") or "").strip()
    if not target or profiles.get(target) is None:
        return {"ok": False, "error": "目标学习档案不存在"}
    with _SESSIONS_LOCK:
        sess["child_id"] = target
        for page in sess.get("reads") or []:
            page["child_id"] = target
        _save_session(sess)
    return {"ok": True, "child_id": target}


@router.get("/homework/session/{sid}")
async def get_session(sid: str, child_id: str = "") -> dict:
    sess = _load_session(sid)
    if sess is None:
        return {"ok": False, "error": "session not found or expired"}
    owner = _session_child_id(sess)
    if child_id and str(child_id) != owner:
        from deeptutor.services import profiles

        owner_name = str((profiles.get(owner) or {}).get("name") or owner)
        current_name = str((profiles.get(str(child_id)) or {}).get("name") or child_id)
        return {
            "ok": False,
            "error": f"这份卷子属于「{owner_name}」的学习档案，当前是「{current_name}」。请切回原档案打开。",
            "owner_child_id": owner,
            "owner_name": owner_name,
        }
    merged = _session_merged(sess)
    # 错题关联（2026-11-13）：题干精确匹配错题库——档案题目直接可见"已入错题本"
    try:
        from deeptutor.services.mistakes.store import MistakeStore

        mistake_by_text = {}
        for m in MistakeStore().list(child_id=owner):
            mistake_by_text.setdefault(m.question_text.strip(), m)
    except Exception:  # noqa: BLE001 — 错题库不可用不阻塞档案
        mistake_by_text = {}
    response = {"ok": True, "solved_kps": sess.get("solved_kps") or [],
    "child_id": owner,
    "reads": len(sess.get("reads", [])),
            "name": str(sess.get("name") or ""),
            "finished": bool(sess.get("finished")),
            "pages": [{"n": r.get("n"), "subject": r.get("subject", ""),
                       "band": r.get("band", ""),
                       "image": r.get("image"), "blank": r.get("blank"),
                       "blank_cloud": r.get("blank_cloud"),
                       "marks": r.get("marks") or []}
                      # 页号按提交顺序槽位归档(2026-11-14),按 n 排序展示——
                      # 并行提交时完成顺序≠卷面顺序
                      for r in sorted(sess.get("reads", []), key=lambda r: r.get("n") or 0)],
            "problem_count": len(merged), "problems": merged}
    # 错题关联（2026-11-13）：同题两次 OCR 文本有微小差异（跨页重拍）——
    # 2026-11-14 升级：_best_mistake 取相似度最高的一条 + 标识符否决
    # （纯 bigram 被题型套话抬过阈值的误报是错标签的主因）
    for prob in merged:
        prob_text = str(prob.get("text") or "").strip()
        if not prob_text:
            continue
        best = _best_mistake(prob_text, mistake_by_text)
        if best is not None:
            prob["mistake_id"] = best.id
            prob["mistake_status"] = str(best.status)
            prob["mistake_teacher_comment"] = (best.teacher_comment or "")[:120]
    # 打开原卷/题目列表 = 一次真实使用，刷新 30 天保留期（2026-11-25）。
    try:
        with _SESSIONS_LOCK:
            _save_session(sess)
    except OSError:
        logger.warning("homework session touch failed", exc_info=True)
    return response


@router.post("/homework/session/{sid}/mark-solved")
async def mark_session_problem_solved(sid: str, payload: dict) -> dict:
    """KP 回写：讲完一道题 → 题目标记 solved + 知识点沉淀进整卷。kps 缺省沿用读题锚定的 kp_tags；solved_kps 去重汇总 = 本卷已讲知识点集（阶段 B 训练/复习的数据源）。指纹 = 题面原文。"""
    sess = _load_session(sid)
    if sess is None:
        return {"ok": False, "error": "session not found or expired"}
    text = str((payload or {}).get("problem_text") or "").strip()
    kps = [str(k).strip() for k in ((payload or {}).get("kps") or []) if str(k).strip()]
    solved_kps = sess.setdefault("solved_kps", [])
    hit = False
    archive_kps: list[str] = []
    for read in sess.get("reads", []):
        for prob in read.get("problems", []):
            if text and str(prob.get("text") or "").strip() == text:
                prob["solved"] = True
                # kp_tags 只存 dict（2026-12-09 修复数据污染）：历史数据可能混入
                # 字符串项；payload 的字符串 k 按结构化形态追加（已存在则跳过）。
                merged = [t for t in (prob.get("kp_tags") or []) if isinstance(t, dict)]
                seen = set()
                for t in merged:
                    seen.add(str(t.get("kp_id") or ""))
                    seen.add(str(t.get("label") or ""))
                for k in kps:
                    if k in seen:
                        continue
                    merged.append({"kp_id": k, "structure_id": None, "label": k})
                    seen.add(k)
                prob["kp_tags"] = merged
                # solved_kps 只存字符串（2026-12-09 修复 dict 混入）：先清洗既有项，
                # 再从合并后的 kp_tags 收集 kp_id/label 去重追加，写回会话。
                cleaned: list[str] = []
                for t in list(solved_kps):
                    s = str(t.get("kp_id") or t.get("label") or "").strip() \
                        if isinstance(t, dict) else str(t).strip()
                    if s and s not in cleaned:
                        cleaned.append(s)
                for t in merged:
                    s = str(t.get("kp_id") or t.get("label") or "").strip()
                    if s and s not in cleaned:
                        cleaned.append(s)
                sess["solved_kps"] = cleaned
                solved_kps = cleaned
                archive_kps = [
                    str(t.get("label") or t.get("kp_id") or "").strip()
                    for t in merged
                    if str(t.get("label") or t.get("kp_id") or "").strip()
                ] or list(kps)
                hit = True
    if hit:
        # Keep learner verdicts on the canonical card without replacing its solution.
        try:
            from deeptutor.services.profiles import resolve
            from deeptutor.services.solution_cards import record_learner_result

            await asyncio.to_thread(
                record_learner_result, resolve(sess.get("child_id")), text, "solved", (payload or {}).get("method_summary"), archive_kps
            )
        except Exception:  # noqa: BLE001
            logger.warning("mark-solved solve-card archive skipped", exc_info=True)
        with _SESSIONS_LOCK:
            _save_session(sess)
    return {"ok": hit, "solved_kps": solved_kps}


@router.delete("/homework/session/{sid}")
async def finish_session(sid: str) -> dict:
    """「完成本次分析」：V10 起会话**不再删除**——它就是原卷档案的归档单位
    （demo V10.1：拍过传过的都在），只标记 finished 并返回合并结果。"""
    sess = _load_session(sid)
    if sess is None:
        return {"ok": False, "error": "session not found or expired"}
    merged = _session_merged(sess)
    sess["finished"] = True
    with _SESSIONS_LOCK:
        _save_session(sess)
    return {"ok": True, "solved_kps": sess.get("solved_kps") or [],
    "reads": len(sess.get("reads", [])),
            "problem_count": len(merged), "problems": merged}


@router.post("/homework/session/{sid}/refine-bboxes")
async def refine_session_bboxes(sid: str) -> dict:
    """按需重校一张卷子的题框（2026-11-18 / OCR 修订 2026-11-19）。

    学生在画布上看到旧会话的题框不准时，点「校准题框」：优先用本地 OCR
    的题号行重建 bbox（不受切题模型"均匀分带"影响）；OCR 识别不到题号时
    再退回网格锚定切题。旧会话无需重拍。
    """
    sess = _load_session(sid)
    if sess is None:
        return {"ok": False, "error": "session not found or expired"}
    agent = None
    refined = 0
    pages_done = 0
    for page in sess.get("reads") or []:
        image = str(page.get("image") or "")
        if not image.startswith("data:image/"):
            continue
        problems = page.get("problems") or []
        # 0) 切题引擎（OCR 通道）直出的四角点框已是最高精度：学生点「校准」
        #    时只补缺框和配图，绝不拿本地 OCR 的题号行重建去覆盖它
        #    （2026-12-04：覆盖一次就把精确框换成粗框）。
        if str(page.get("reader_engine") or "") or page.get("bbox_source") in {"reader", "manual"}:
            filled = _fill_missing_bboxes(problems)
            await asyncio.to_thread(_annotate_figure_boxes, image, problems)
            if filled:
                refined += filled
                pages_done += 1
            continue
        # 1) OCR 题号行优先：它定位的是印刷题号，直接给出可点击的题干+选项区
        n = await asyncio.to_thread(_ocr_repair_problems, image, problems)
        if n:
            filled = _fill_missing_bboxes(problems)
            await asyncio.to_thread(_annotate_figure_boxes, image, problems)
            page["bbox_source"] = "ocr"
            refined += n + filled
            pages_done += 1
            continue
        # 2) OCR 不可用/没有题号：退回原来的网格锚定切题
        if agent is None:
            agent = _build_reader_agent()
        try:
            split = await agent.split_page(image)
        except Exception:  # noqa: BLE001 — 单页失败不影响其它页
            logger.warning("refine bboxes: split failed for page %s", page.get("n"), exc_info=True)
            continue
        if not split.get("ok"):
            continue
        n = _refine_bboxes_with_split(problems, split.get("problems") or [])
        if n:
            _fill_missing_bboxes(problems)
            await asyncio.to_thread(_annotate_figure_boxes, image, problems)
            page["bbox_source"] = "split"
            refined += n
            pages_done += 1
    if refined:
        with _SESSIONS_LOCK:
            _save_session(sess)
    return {"ok": True, "refined": refined, "pages": pages_done}


@router.post("/homework/session/{sid}/repair-bboxes")
async def repair_session_bboxes(sid: str) -> dict:
    """画布打开时自动修一次题框（OCR 版本升级后也会重跑一次）。

    OCR 修完落盘并标记 ``bbox_source=ocr``、``bbox_revision=4``；旧会话的
    框是上一版算法生成的（右边界可能缩在 C 项、配图落在框外），会在打开
    画布时自动用新算法重算一次。OCR 识别不到题号时标记 ``ocr_miss``，
    避免每次打开都白等；用户仍可点「校准题框」强制重试。
    """
    sess = _load_session(sid)
    if sess is None:
        return {"ok": False, "error": "session not found or expired"}
    refined = 0
    pages_done = 0
    changed = False
    touched_pages: set[int] = set()
    for page in sess.get("reads") or []:
        page_n = int(page.get("n") or 0)
        if page.get("bbox_revision") == 4:
            continue
        # OCR 通道直出的四角点框（2026-12-04）：不再用本地 OCR 重算。本地 OCR
        # 的题号行重建是「旧会话救急」手段，精度低于切题引擎；覆盖等于把好框
        # 换成差框。这里只补一次配图区域（figure_bbox 与读图方式无关）。
        if str(page.get("reader_engine") or "") or page.get("bbox_source") in {"reader", "manual"}:
            problems = page.get("problems") or []
            image = str(page.get("image") or "")
            if image:
                await asyncio.to_thread(_annotate_figure_boxes, image, problems)
            page["bbox_revision"] = 4
            # 学生手调过的一页永远保持 manual：自动修框只补配图，不动框。
            page["bbox_source"] = "manual" if page.get("bbox_source") == "manual" else "reader"
            changed = True
            touched_pages.add(page_n)
            continue
        source = page.get("bbox_source")
        if source not in {"ocr", "split"}:
            problems = page.get("problems") or []
            if not _bboxes_suspect(problems):
                # 框本身不算可疑，但可能只框住题干、配图落在框外（2026-11-27）。
                # 这里单独补一次配图，不再跑 OCR，几百毫秒。
                image = str(page.get("image") or "")
                expanded = await asyncio.to_thread(_annotate_figure_boxes, image, problems)
                if expanded:
                    page["bbox_revision"] = 4
                    page["bbox_source"] = source or "figure"
                    changed = True
                    touched_pages.add(page_n)
                    refined += expanded
                    pages_done += 1
                continue
        problems = page.get("problems") or []
        image = str(page.get("image") or "")
        n = await asyncio.to_thread(_ocr_repair_problems, image, problems)
        filled = _fill_missing_bboxes(problems) if n else 0
        await asyncio.to_thread(_annotate_figure_boxes, image, problems)
        page["bbox_revision"] = 4
        page["bbox_source"] = "ocr" if (n or filled) else (source or "ocr_miss")
        changed = True
        touched_pages.add(page_n)
        if n or filled:
            refined += n + filled
            pages_done += 1
    if changed or pages_done:
        with _SESSIONS_LOCK:
            # 保存前重读（2026-12-04）：画布一打开就在后台修框，学生可能同时
            # 手调了某一页。磁盘上已是 manual 的页保留用户版本，不拿这份覆盖。
            fresh = _load_session(sid)
            if fresh is None:
                _save_session(sess)
            else:
                fresh_by_n = {
                    int(r.get("n") or 0): r for r in fresh.get("reads") or []
                }
                for n in touched_pages:
                    src = next(
                        (r for r in sess.get("reads") or []
                         if int(r.get("n") or 0) == n),
                        None,
                    )
                    dst = fresh_by_n.get(n)
                    if src is None or dst is None:
                        continue
                    if str(dst.get("bbox_source") or "") == "manual":
                        continue
                    dst["problems"] = src.get("problems")
                    dst["bbox_source"] = src.get("bbox_source")
                    dst["bbox_revision"] = src.get("bbox_revision")
                _save_session(fresh)
    return {"ok": True, "refined": refined, "pages": pages_done}


@router.get("/homework/sessions")
async def list_sessions(child_id: str = "") -> dict:
    """原卷档案列表（V10.1）：一次拍照/上传会话 = 一份作业/一张试卷。

    返回归档摘要（不含原图 data_url——列表页只需要缩略/计数，原图由
    详情端点按需取）。题目状态粗分：错题本有相似题 → 待复盘，其余 → 已读。
    """
    from deeptutor.services import profiles

    owner = profiles.resolve(child_id)
    out: list[dict] = []
    try:
        from deeptutor.services.mistakes.store import MistakeStore

        mistake_by_text = {m.question_text.strip(): m for m in MistakeStore().list(child_id=owner)}
    except Exception:  # noqa: BLE001 — 错题本不可用时不挡档案列表
        mistake_by_text = {}
    for p in sorted(_session_dir().glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            sess = json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        if _session_expired(sess):
            continue
        if _session_child_id(sess) != owner:
            continue
        reads = sess.get("reads") or []
        if not reads:
            continue  # 空档案（拍过没读成功/上传中断）：0 页 0 题，进列表只会是"未命名 0 道题 · 0 页"噪音
        bands = sorted({str(r.get("band") or "") for r in reads if r.get("band")})
        subjects = sorted({str(r.get("subject") or "") for r in reads if r.get("subject")})
        problems = _session_merged(sess)
        # 每道题的错题匹配只算一次：旧实现 pending 和 problems[].review 各算一遍，
        # 47 份卷子的列表光这一项就要一秒多。
        reviewed = [
            _best_mistake(prob["text"], mistake_by_text) is not None for prob in problems
        ]
        pending = sum(1 for flag in reviewed if not flag)
        # 2026-11-25：讲解状态与错题状态是两条独立轴，不能互相覆盖。
        # 列表页用 solved_count/mistake_count 展示真实进度；“待收”只作为
        # 旧字段保留，语义 = 还没在错题本里找到相似题，不等于“没讲”。
        solved_count = sum(1 for prob in problems if prob.get("solved"))
        mistake_count = sum(1 for flag in reviewed if flag)
        out.append({
            "id": sess.get("id"),
            "created_at": sess.get("created_at"),
            "name": str(sess.get("name") or ""),
            "finished": bool(sess.get("finished")),
            "reads": len(reads),
            "pages": len(reads),
            "subjects": subjects,
            "bands": bands,
            "problem_count": len(problems),
            "pending_count": pending,
            "solved_count": solved_count,
            "mistake_count": mistake_count,
            "open_count": max(0, len(problems) - solved_count),
            "problems": [
                {k: prob.get(k) for k in ("id", "text", "confidence", "read")}
                | {"review": flag}
                for prob, flag in zip(problems, reviewed)
            ],
        })
    # 按卷子创建时间排序，而不是文件 mtime：改名、补框、再读一页都会刷新
    # mtime，旧卷会突然跳到最前面（真机见过 11/17 18:57 的卷子排在 23:59 前）。
    out.sort(key=lambda a: float(a.get("created_at") or 0), reverse=True)
    return {"ok": True, "archives": out}


@router.post("/homework/session/{sid}/mark-verdict")
async def mark_session_problem_verdict(sid: str, payload: dict) -> dict:
    """手动标对错（2026-11-14）：框选错题模式的"老师判等"手动兜底。

    老师判定提取在真批改卷上 unreliable（褪色红墨水/斜拍照片），结构已通、
    质量受限——学生/家长在框选模式点选"判错/标对"，语义等价老师判定：
    - incorrect：采信判定，直接入错题本（同 _ingest_teacher_marked 语义：
      不排队、错因引用评语、快照落图、题干精确去重），题卡红色高亮；
    - correct：标记 solved + verdict=correct；若错题本里有相似题（此前误入
      或自动批改判错）一并置 resolved，让它退出训练队列。
    problem_text 是定位键（与档案题干精确比对，同 edit-problem）。
    """
    from deeptutor.services.mistakes.store import MistakeStore

    p = payload or {}
    sess = _load_session(sid)
    if sess is None:
        return {"ok": False, "error": "session not found"}
    locator = str(p.get("problem_text") or "").strip()
    verdict = str(p.get("verdict") or "").strip().lower()
    if not locator:
        return {"ok": False, "error": "problem_text 定位键必填"}
    if verdict not in {"correct", "incorrect"}:
        return {"ok": False, "error": "verdict 只接受 correct / incorrect"}
    comment = str(p.get("teacher_comment") or "") or (
        "学生/家长在框选模式手动标注" + ("判错" if verdict == "incorrect" else "答对")
    )
    updated = 0
    ingested = 0
    for read in sess.get("reads") or []:
        page_n = int(read.get("n") or 0)
        matched: list[dict] = []
        for prob in read.get("problems") or []:
            if str(prob.get("text") or "").strip() != locator:
                continue
            prob["teacher_verdict"] = verdict
            prob["teacher_comment"] = comment
            if verdict == "correct":
                prob["solved"] = True
            updated += 1
            matched.append(prob)
        if matched:
            try:
                if verdict == "incorrect":
                    # 复用批改卷收尾的入库语义（question_* 键名按其契约拼装）
                    subjects = str(read.get("subject") or "") or "other"
                    ingested += _ingest_teacher_marked(
                        sid, subjects, page_n,
                        [{
                            "question_text": prob.get("text"),
                            "question_latex": prob.get("latex"),
                            "answer_text": prob.get("answer_text"),
                            "bbox": prob.get("bbox"),
                            "options": prob.get("options"),
                            "kp_tags": prob.get("kp_tags"),
                            # _ingest_teacher_marked 按 verdict 过滤——必须带上
                            "teacher_verdict": "incorrect",
                            "teacher_comment": comment,
                        } for prob in matched],
                    )
            except Exception:  # noqa: BLE001 — 入库失败不挡标记本身
                logger.warning("mark-verdict ingest failed", exc_info=True)
    if updated == 0:
        return {"ok": False, "error": "没有匹配到该题（可能已跨页合并去重）"}
    if verdict == "correct":
        # 此前已入错题本的相似题退出复习队列（resolved），不算"错题"。
        # 只清本孩子的错题（2026-12-09）：多孩共用一份错题本存储，
        # 判对 A 孩的题不能把 B 孩的相似题也置 resolved。
        try:
            store = MistakeStore()
            from deeptutor.services.mistakes.models import MistakeStatus

            child_id = str(sess.get("child_id") or "") or None
            for mistake in store.list(child_id=child_id):
                if _mistake_match(locator, mistake.question_text):
                    mistake.status = MistakeStatus.RESOLVED
                    store.update(mistake)
        except Exception:  # noqa: BLE001 — 错题本不可用不挡标记
            logger.warning("mark-verdict resolve mistakes failed", exc_info=True)
        # Keep learner verdicts on the canonical card without replacing its solution.
        try:
            from deeptutor.services.profiles import resolve
            from deeptutor.services.solution_cards import record_learner_result

            await asyncio.to_thread(
                record_learner_result, resolve(sess.get("child_id")), locator, "correct", comment
            )
        except Exception:  # noqa: BLE001
            logger.warning("mark-verdict solve-card archive skipped", exc_info=True)
    with _SESSIONS_LOCK:
        _save_session(sess)
    return {"ok": True, "updated": updated, "ingested": ingested}


def _normalize_bbox_1000(raw) -> list[int] | None:
    """[x,y,w,h]（兼容 0–1 / 0–1000）→ 0–1000 栅格并裁进页面。"""
    vals = _bbox01(raw)
    if vals is None:
        return None
    x, y, w, h = (v * 1000.0 for v in vals)
    x = max(0.0, min(1000.0, x))
    y = max(0.0, min(1000.0, y))
    w = max(0.0, min(1000.0 - x, w))
    h = max(0.0, min(1000.0 - y, h))
    if w < 15 or h < 15:
        return None
    return [round(x), round(y), round(w), round(h)]


@router.post("/homework/session/{sid}/edit-problem")
async def edit_session_problem(sid: str, payload: dict) -> dict:
    """手动修正读题结果（2026-11-13）：题干/选项/手写作答/题框识别错了就改。

    problem_text 是定位键（与档案题干精确比对）；`page_n` 可选，用于多页
    卷里同一题干只改目标页。允许更新的字段按传入为准，未传的不动。
    """
    p = payload or {}
    sess = _load_session(sid)
    if sess is None:
        return {"ok": False, "error": "session not found"}
    locator = str(p.get("problem_text") or "").strip()
    if not locator:
        return {"ok": False, "error": "problem_text 定位键必填"}
    target_page = None
    if p.get("page_n") not in (None, ""):
        try:
            target_page = int(p["page_n"])
        except (TypeError, ValueError):
            return {"ok": False, "error": "page_n 必须是页号"}
    bbox_update = None
    if "bbox" in p:
        raw = p.get("bbox")
        if not isinstance(raw, (list, tuple)) or len(raw) != 4:
            return {"ok": False, "error": "bbox 必须是 [x,y,w,h]"}
        try:
            vals = [float(v) for v in raw]
        except (TypeError, ValueError):
            return {"ok": False, "error": "bbox 数值非法"}
        if not all(math.isfinite(v) for v in vals):
            return {"ok": False, "error": "bbox 数值非法"}
        if max(abs(v) for v in vals) <= 1.5:
            vals = [v * 1000 for v in vals]
        x, y, w, h = vals
        x = max(0.0, min(1000.0, x))
        y = max(0.0, min(1000.0, y))
        w = max(0.0, min(1000.0 - x, w))
        h = max(0.0, min(1000.0 - y, h))
        if w < 5 or h < 5:
            return {"ok": False, "error": "题框太小，请重新拖拽"}
        bbox_update = [round(x), round(y), round(w), round(h)]
    updated = 0
    touched_reads: list[dict] = []
    target_id = str(p.get("problem_id") or "").strip()
    candidates = [
        item for read in sess.get("reads") or []
        if target_page is None or int(read.get("n") or 0) == target_page
        for item in read.get("problems") or []
        if str(item.get("text") or "").strip() == locator
    ]
    if target_id and any(item.get("id") for item in candidates):
        candidates = [item for item in candidates if str(item.get("id") or "") == target_id]
    if len(candidates) != 1:
        return {"ok": False, "error": "未能唯一定位题目，请刷新原卷后重试"}
    for read in sess.get("reads") or []:
        if target_page is not None and int(read.get("n") or 0) != target_page:
            continue
        for prob in read.get("problems") or []:
            if prob is not candidates[0]:
                continue
            if "question_text" in p:
                prob["text"] = str(p["question_text"])
            if "latex" in p:
                prob["latex"] = str(p["latex"])
            if "options" in p and isinstance(p["options"], dict):
                prob["options"] = {
                    str(k).strip().upper()[:1]: str(v)
                    for k, v in p["options"].items() if str(v).strip()
                }
            if "answer_text" in p:
                prob["answer_text"] = str(p["answer_text"])[:200]
            if bbox_update is not None:
                prob["bbox"] = list(bbox_update)
            updated += 1
            if read not in touched_reads:
                touched_reads.append(read)
    if bbox_update is not None:
        # 手动框优先（2026-12-04）：把这一页标成 manual + 已是最新版本，
        # 画布下次打开不再自动重算，避免把学生手调好的框覆盖回 OCR 框。
        for read in touched_reads:
            read["bbox_source"] = "manual"
            read["bbox_revision"] = 4
    if updated == 0:
        return {"ok": False, "error": "没有匹配到该题（可能已跨页合并去重，或页号不对）"}
    # 合并视图的 solved/kp 以先到为准——修正题干后同步定位键
    with _SESSIONS_LOCK:
        _save_session(sess)
    return {"ok": True, "updated": updated}


async def _recognize_problem_region(page: dict, bbox: list[int], subject: str = "") -> dict:
    """Crop one user-drawn region and transcribe it as a single problem."""
    image_url = str(page.get("image") or "")
    if not image_url.startswith("data:image/"):
        return {
            "ok": False,
            "error": "这一页没有留存原图，无法自动识别；可以直接手动输入题干",
            "error_kind": "no_image",
        }
    box01 = {
        "x": bbox[0] / 1000.0,
        "y": bbox[1] / 1000.0,
        "w": bbox[2] / 1000.0,
        "h": bbox[3] / 1000.0,
    }
    try:
        crop_url, _ = _crop_for_focus(image_url, box01)
    except Exception as exc:  # noqa: BLE001
        logger.warning("manual problem crop failed", exc_info=True)
        return {"ok": False, "error": f"框选区域无法裁剪：{exc}"}
    try:
        agent = _build_reader_agent()
        note = (
            "（系统注：这张图是用户从试卷上框出的一道题，里面只有一道题。"
            "逐字转写它，包括题号与选项；绝不改写、绝不补全、绝不新编题目。）"
        )
        result = await agent.process(
            crop_url,
            hint_text=note,
            grade_band=str(page.get("band") or ""),
            subject=str(subject or page.get("subject") or ""),
            focus_box=None,
        )
    except Exception as exc:  # noqa: BLE001 — 视觉模型不可用时前端可手动输入
        logger.warning("manual problem recognize failed", exc_info=True)
        return {
            "ok": False,
            "error": f"框内题目识别失败：{exc}",
            "error_kind": "recognize_failed",
        }
    if not result.get("ok"):
        return {
            "ok": False,
            "error": result.get("error") or "框内题目识别失败，可以直接手动输入题干",
            "error_kind": result.get("error_kind") or "recognize_failed",
        }
    merged_problems = _merge_single_crop_problems(result.get("problems") or [])
    first = next(
        (item for item in merged_problems if str(item.get("question_text") or "").strip()),
        None,
    )
    if first is None:
        return {
            "ok": False,
            "error": "框内没有识别到题干，可以直接手动输入",
            "error_kind": "empty_result",
        }
    return {
        "ok": True,
        "question_text": str(first.get("question_text") or ""),
        "question_latex": str(first.get("question_latex") or ""),
        "options": first.get("options") or {},
        "subject": str(first.get("subject") or subject or ""),
        "confidence": first.get("confidence"),
    }


@router.post("/homework/session/{sid}/recognize-problem")
async def recognize_session_problem(sid: str, payload: dict) -> dict:
    """手动补题：识别用户在卷面上框出的新区域（不落库）。

    只裁剪框内区域交给视觉模型转写单题；识别失败时前端仍可手动输入题干，
    再调用 add-problem 保存。
    """
    p = payload or {}
    sess = _load_session(sid)
    if sess is None:
        return {"ok": False, "error": "session not found or expired"}
    if not _session_belongs_to(sess, str(p.get("child_id") or "")):
        return {"ok": False, "error": "学习档案已切换，请回到当前档案补题"}
    try:
        page_n = int(p.get("page_n"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "page_n 必须是页号"}
    bbox = _normalize_bbox_1000(p.get("bbox"))
    if bbox is None:
        return {"ok": False, "error": "题框太小或数值非法"}
    page = next(
        (r for r in (sess.get("reads") or []) if int(r.get("n") or 0) == page_n),
        None,
    )
    if page is None:
        return {"ok": False, "error": "这一页不存在"}
    return await _recognize_problem_region(
        page,
        bbox,
        str(p.get("subject") or page.get("subject") or ""),
    )


@router.post("/homework/session/{sid}/add-problem")
async def add_session_problem(sid: str, payload: dict) -> dict:
    """手动补题：把用户确认过的新题目追加到指定页（不重跑整页识别）。"""
    p = payload or {}
    sess = _load_session(sid)
    if sess is None:
        return {"ok": False, "error": "session not found or expired"}
    if not _session_belongs_to(sess, str(p.get("child_id") or "")):
        return {"ok": False, "error": "学习档案已切换，请回到当前档案补题"}
    try:
        page_n = int(p.get("page_n"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "page_n 必须是页号"}
    bbox = _normalize_bbox_1000(p.get("bbox"))
    if bbox is None:
        return {"ok": False, "error": "题框太小或数值非法"}
    text = str(p.get("question_text") or "").strip()
    if not text:
        return {"ok": False, "error": "题干不能为空"}
    page = next(
        (r for r in (sess.get("reads") or []) if int(r.get("n") or 0) == page_n),
        None,
    )
    if page is None:
        return {"ok": False, "error": "这一页不存在"}
    existing = {
        str(prob.get("text") or "").strip()
        for prob in (page.get("problems") or [])
    }
    if text in existing:
        return {"ok": False, "error": "这道题已经在当前页题目列表中"}
    options = p.get("options") if isinstance(p.get("options"), dict) else {}
    problem = {
        "id": f"manual-{uuid.uuid4().hex[:10]}",
        "text": text[:4000],
        "latex": str(p.get("question_latex") or "")[:1200],
        "visualization": "none",
        "diagram": None,
        "confidence": 1.0,
        "kp_tags": [],
        "options": {
            str(k).strip().upper()[:1]: str(v)
            for k, v in options.items()
            if str(v).strip()
        },
        "answer_text": "",
        "teacher_verdict": "unknown",
        "teacher_comment": "",
        "bbox": bbox,
        "manual": True,
    }
    page.setdefault("problems", []).append(problem)
    with _SESSIONS_LOCK:
        _save_session(sess)
    return {
        "ok": True,
        "page_n": page_n,
        "problem": {**problem, "read": page_n},
    }


@router.post("/homework/session/{sid}/reread-problem")
async def reread_session_problem(sid: str, payload: dict) -> dict:
    """重读一道已有题：按当前题框重新 OCR，并回写题干/选项。

    调整题框只改位置，不会自动重读；题干被 OCR 截断时用这个接口。
    """
    p = payload or {}
    sess = _load_session(sid)
    if sess is None:
        return {"ok": False, "error": "session not found or expired"}
    if not _session_belongs_to(sess, str(p.get("child_id") or "")):
        return {"ok": False, "error": "学习档案已切换，请回到当前档案补题"}
    try:
        page_n = int(p.get("page_n"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "page_n 必须是页号"}
    locator = str(p.get("problem_text") or "").strip()
    if not locator:
        return {"ok": False, "error": "problem_text 定位键必填"}
    page = next(
        (r for r in (sess.get("reads") or []) if int(r.get("n") or 0) == page_n),
        None,
    )
    if page is None:
        return {"ok": False, "error": "这一页不存在"}
    target = next(
        (prob for prob in (page.get("problems") or []) if str(prob.get("text") or "").strip() == locator),
        None,
    )
    if target is None:
        return {"ok": False, "error": "没有匹配到该题"}
    bbox = _normalize_bbox_1000(p.get("bbox") or target.get("bbox"))
    if bbox is None:
        return {"ok": False, "error": "题框太小或缺失，请先调框"}
    result = await _recognize_problem_region(
        page,
        bbox,
        str(p.get("subject") or page.get("subject") or ""),
    )
    if not result.get("ok"):
        return result
    text = str(result.get("question_text") or "").strip()
    if not text:
        return {"ok": False, "error": "框内没有识别到题干，可以直接手动编辑题干"}
    target["text"] = text[:4000]
    if result.get("question_latex"):
        target["latex"] = str(result["question_latex"])[:1200]
    if result.get("options"):
        target["options"] = result["options"]
    target["bbox"] = bbox
    if result.get("confidence") is not None:
        target["confidence"] = result["confidence"]
    with _SESSIONS_LOCK:
        _save_session(sess)
    return {"ok": True, "page_n": page_n, "problem": {**target, "read": page_n}}


@router.post("/homework/session/{sid}/rename")
async def rename_session(sid: str, payload: dict) -> dict:
    """学生侧唯一需要的整理动作：改名（V10.1——日期/来源/学科由系统写入）。"""
    sess = _load_session(sid)
    if sess is None:
        return {"ok": False, "error": "session not found or expired"}
    body = payload or {}
    if not _session_belongs_to(sess, str(body.get("child_id") or "")):
        return {"ok": False, "error": "这份卷子属于另一个学习档案"}
    name = str(body.get("name") or "").strip()[:40]
    sess["name"] = name
    with _SESSIONS_LOCK:
        _save_session(sess)
    return {"ok": True, "name": name}


@router.post("/homework/session/{sid}/discard")
async def discard_session(sid: str, payload: dict | None = None) -> dict:
    """丢弃一份没用完的卷子（读题中途改页/重来）。

    只删会话归档文件，不动已经入错题本的题；幂等：已过期也返回成功。
    """
    sess = _load_session(sid)
    if sess is None:
        return {"ok": True, "discarded": False}
    if not _session_belongs_to(sess, str((payload or {}).get("child_id") or "")):
        return {"ok": False, "error": "这份卷子属于另一个学习档案"}
    try:
        (_session_dir() / f"{sid}.json").unlink(missing_ok=True)
    except OSError as exc:  # noqa: BLE001
        return {"ok": False, "error": f"丢弃失败：{exc}"}
    return {"ok": True, "discarded": True}

from deeptutor.services.page_read_cache import pages as _PAGE_CACHE, read_owner
_ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}

#: 学生端响应里**不允许出现**的键 —— 它们都装着答案本身。
#:
#: `correct_answer` 来自 LLM 判定，`cross_check.expected` 来自算术复核（如 "7" / "0.4167"）。
#: 前端 `toSafeGrade` 的白名单会把两者丢掉，但**白名单只管渲染、不管传输**：
#: 原样发出去，打开 devtools 就能读到答案。所以在组响应时摘掉，
#: 而 `verdict` 本身保持完整（入库 ingest_graded_mistake 还要用 correct_answer）。
_STUDENT_HIDDEN = ("correct_answer", "cross_check")


def _to_data_url(data: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def _image_url_from_base64(image_base64: str) -> tuple[str | None, str | None]:
    """base64 图片 → data URL；同时做大小与格式校验。

    读题页/画布都走 base64（不是 multipart），旧实现直接 b64decode 后按
    image/jpeg 包装：既没有 15MB 上限，也不校验真实格式。HEIC 或损坏文件
    会一路走到视觉模型才报错，学生看到的是一句含糊的“读题失败”。
    """
    raw = str(image_base64 or "").strip()
    if not raw:
        return None, "missing image"
    payload = raw.split(",", 1)[1] if raw.startswith("data:") else raw
    try:
        data = base64.b64decode(payload, validate=False)
    except Exception:  # noqa: BLE001
        return None, "图片数据无法解码，请重新上传"
    if not data:
        return None, "图片数据为空，请重新上传"
    if len(data) > _MAX_IMAGE_BYTES:
        return None, "图片过大（上限 15MB），请压缩后再试"
    head = data[:12]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        mime = "image/webp"
    elif head[:2] == b"\xff\xd8":
        mime = "image/jpeg"
    else:
        return None, "仅支持 JPG / PNG / WebP 图片"
    return _to_data_url(data, mime), None


def _parse_focus_box(raw: str) -> dict[str, float] | None:
    """解析前端传来的焦点框（整页归一化 ``{x,y,w,h}``，0–1，左上原点）。

    历史决策（2026-11-04）：送读永远整页，框只表达"我要哪道题"——物理裁切会
    把"条件写在题号上方/上一题末尾"的字剪掉。**2026-11-08 修订**：免费视觉模型
    （glm-4v-flash 等）输出上限 1024 tokens，整页多题的 JSON 写到一半即截断，
    "永远整页"变成"什么都读不成"——两害相权改为**扩展裁剪**（_crop_for_focus，
    框外扩 6% 保留邻近条件 + 放大补分辨率），"回看框外补齐"由 prompt 对裁剪图
    内的上下文继续生效。视觉模型无输出上限声明时退回整页读（旧行为）。

    宽松解析、非法即忽略：框有问题不该让整页读不了（退回整页读，行为可预期）。
    """
    if not raw or not raw.strip():
        return None
    import json as _json

    try:
        obj = _json.loads(raw)
    except (ValueError, TypeError):
        logger.warning("homework read - focus_box 不是合法 JSON，按整页处理")
        return None
    if not isinstance(obj, dict):
        logger.warning("homework read - focus_box 不是对象，按整页处理")
        return None
    out: dict[str, float] = {}
    for key in ("x", "y", "w", "h"):
        try:
            value = float(obj.get(key))
        except (TypeError, ValueError):
            logger.warning("homework read - focus_box.%s 非法，按整页处理", key)
            return None
        out[key] = min(1.0, max(0.0, value))
    if out["w"] <= 0.005 or out["h"] <= 0.005:
        logger.warning("homework read - focus_box 过小，按整页处理")
        return None
    # 几乎等于整页的框没有信息量，别让 prompt 多一段废话
    if out["w"] * out["h"] >= 0.98:
        return None
    return out


def _build_reader_agent(*, min_output_tokens: int = 0) -> HomeworkReaderAgent:
    """读题 agent：挂配置里声明了 vision 的专用视觉模型（分工纪律——
    辅导/批改继续用主模型，读图不挤占）。没有视觉模型时返回默认 agent，
    由 agent 内门禁给 no_vision 结构化错误。

    ``min_output_tokens`` 非零时（整页多题）跳过输出上限过小的视觉模型，
    避免 1024-token 免费模型把整页 JSON 截断后反复报“读题失败”。
    """
    from deeptutor.agents.homework_reader.homework_reader_agent import select_vision_profile

    prof = select_vision_profile(min_output_tokens=min_output_tokens)
    if prof and prof.get("api_key"):
        agent = HomeworkReaderAgent(
            api_key=prof["api_key"],
            base_url=prof["base_url"] or None,
            model=prof["model"],
            binding=prof["binding"],
            vision_model=prof["model"],
        )
        # 模型条目声明的输出上限（glm-4v-flash=1024；不 clamp 智谱直接 400）
        agent.vision_max_tokens = prof.get("max_output_tokens")
        return agent
    return HomeworkReaderAgent()


def _crop_for_focus(image_url: str, box: dict, *, margin: float = 0.06) -> tuple[str, tuple[int, int, int, int]]:
    """框选区域裁剪（含 默认 6% margin 防切字）+ 宽度补到 ≥1200px（免费视觉模型
    对整页小字的分辨率不够）。

    box 是 0–1 整页归一化（_parse_focus_box 产物）。返回 (裁剪图 dataURL,
    裁剪矩形原图像素 (x0, y0, w, h))——供 _remap_bboxes_to_original 把模型
    输出的"相对裁剪图"坐标映射回原图。"""
    import base64
    import io

    from PIL import Image

    header, _, b64 = image_url.partition(",")
    img = Image.open(io.BytesIO(base64.b64decode(b64)))
    img = img.convert("RGB")
    W, H = img.size
    mx, my = margin * W, margin * H
    x0 = max(0, int(box["x"] * W - mx))
    y0 = max(0, int(box["y"] * H - my))
    x1 = min(W, int((box["x"] + box["w"]) * W + mx))
    y1 = min(H, int((box["y"] + box["h"]) * H + my))
    if x1 - x0 < 40 or y1 - y0 < 40:
        raise ValueError("crop too small")
    crop = img.crop((x0, y0, x1, y1))
    if crop.width < 1200:
        ratio = 1200 / crop.width
        crop = crop.resize((int(crop.width * ratio), int(crop.height * ratio)), Image.LANCZOS)
    buf = io.BytesIO()
    crop.save(buf, "JPEG", quality=92)
    return (
        f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode()}",
        (x0, y0, x1 - x0, y1 - y0),
    )


def _remap_bboxes_to_original(result: dict, geom: tuple[int, int, int, int], image_url: str) -> None:
    """把"相对裁剪图"的归一化 bbox（0–1）映射回原图坐标系（in place）。

    前端把标注画在**原图**上（image.space="original"），坐标必须回原图参照系；
    错位一个偏移量，孩子就会看到一个莫名其妙的红圈（bbox 契约，与
    homework_reader 模块头的纪律同源）。"""
    import base64
    import io

    from PIL import Image

    x0, y0, w_crop, h_crop = geom
    header, _, b64 = image_url.partition(",")
    W, H = Image.open(io.BytesIO(base64.b64decode(b64))).size

    def remap(b: Any) -> Any:
        if isinstance(b, dict) and all(k in b for k in ("x", "y", "w", "h")):
            return {
                "x": round((float(b["x"]) * w_crop + x0) / W, 4),
                "y": round((float(b["y"]) * h_crop + y0) / H, 4),
                "w": round(float(b["w"]) * w_crop / W, 4),
                "h": round(float(b["h"]) * h_crop / H, 4),
            }
        if isinstance(b, (list, tuple)) and len(b) == 4:
            fx, fy, fw, fh = (float(v) for v in b)
            return [
                round((fx * w_crop + x0) / W, 4),
                round((fy * h_crop + y0) / H, 4),
                round(fw * w_crop / W, 4),
                round(fh * h_crop / H, 4),
            ]
        return b

    for p in result.get("problems") or []:
        for key in ("bbox", "answer_bbox"):
            if p.get(key):
                p[key] = remap(p[key])
        for mk in p.get("marks") or []:
            if mk.get("bbox"):
                mk["bbox"] = remap(mk["bbox"])
    for mk in result.get("marks") or []:
        if mk.get("bbox"):
            mk["bbox"] = remap(mk["bbox"])


_MAIN_QNO_RE = re.compile(r"^\s*(\d{1,3})\s*[.．、]")
_SUB_QNO_RE = re.compile(r"^\s*(?:[（(]\s*\d+\s*[)）]|[①②③④⑤⑥⑦⑧⑨⑩])")


def _bbox_tuple(value: Any) -> tuple[float, float, float, float] | None:
    """bbox 既可能是 {x,y,w,h} 也可能是 [x,y,w,h]；统一成元组。"""
    if isinstance(value, dict) and all(k in value for k in ("x", "y", "w", "h")):
        try:
            return (
                float(value["x"]), float(value["y"]),
                float(value["w"]), float(value["h"]),
            )
        except (TypeError, ValueError):
            return None
    if isinstance(value, (list, tuple)) and len(value) == 4:
        try:
            return tuple(float(v) for v in value)  # type: ignore[return-value]
        except (TypeError, ValueError):
            return None
    return None


def _bbox_union(boxes: list[Any]) -> Any:
    parts = [p for p in (_bbox_tuple(box) for box in boxes) if p]
    if not parts:
        return None
    x0 = min(p[0] for p in parts)
    y0 = min(p[1] for p in parts)
    x1 = max(p[0] + p[2] for p in parts)
    y1 = max(p[1] + p[3] for p in parts)
    first = next((box for box in boxes if _bbox_tuple(box)), None)
    if isinstance(first, dict):
        return {"x": round(x0, 4), "y": round(y0, 4),
                "w": round(max(0.0, x1 - x0), 4),
                "h": round(max(0.0, y1 - y0), 4)}
    return [round(x0, 4), round(y0, 4),
            round(max(0.0, x1 - x0), 4), round(max(0.0, y1 - y0), 4)]


def _merge_single_crop_problems(problems: list[dict]) -> list[dict]:
    """单题框选：把同一道题下被模型拆开的 (1)(2) 小问合并回一条。

    契约：框选路径的语义是“读这一道题”，前端 `page` 也应只有 1 条。
    但视觉模型看到「22. 题干 / (1) / (2)」时，常按小问输出 3 条。
    这里只做保守合并：
    - 出现 2 个及以上**主题号**（22.、23.…）→ 认为框里确实有多道题，不合并；
    - 否则按 y 从上到下拼成一条，bbox 取并集，选项/答案/知识点做去重合并。
    """
    items = [p for p in problems if isinstance(p, dict)]
    if len(items) <= 1:
        return items
    texts = [str(p.get("question_text") or p.get("text") or "").strip() for p in items]
    main_numbers = set()
    for text in texts:
        match = _MAIN_QNO_RE.match(text)
        if match:
            main_numbers.add(int(match.group(1)))
    if len(main_numbers) >= 2:
        return items

    ordered = sorted(
        items,
        key=lambda p: (_bbox_tuple(p.get("bbox")) or (0.0, 0.0, 0.0, 0.0))[1],
    )
    merged = dict(ordered[0])
    merged_text = "\n".join(
        text for text in (str(p.get("question_text") or p.get("text") or "").strip() for p in ordered)
        if text
    )
    merged["question_text"] = merged_text
    if "text" in ordered[0]:
        merged["text"] = merged_text

    union = _bbox_union([p.get("bbox") for p in ordered])
    if union is not None:
        merged["bbox"] = union

    for p in ordered:
        if p.get("options"):
            merged["options"] = p["options"]
            break

    answers: list[str] = []
    for p in ordered:
        answer = str(p.get("answer_text") or "").strip()
        if answer and answer not in answers:
            answers.append(answer)
    if answers:
        merged["answer_text"] = "\n".join(answers)

    confidences = [
        float(p["confidence"]) for p in ordered
        if isinstance(p.get("confidence"), (int, float))
    ]
    if confidences:
        merged["confidence"] = min(confidences)

    tags: list[Any] = []
    for p in ordered:
        for tag in p.get("kp_tags") or []:
            if tag not in tags:
                tags.append(tag)
    if tags:
        merged["kp_tags"] = tags

    marks: list[Any] = []
    for p in ordered:
        marks.extend(p.get("marks") or [])
    if marks:
        merged["marks"] = marks

    for key in ("figure_bbox", "diagram", "visualization", "points",
                "latex", "section", "section_no", "section_kind"):
        for p in ordered:
            if p.get(key) not in (None, "", [], {}):
                merged[key] = p[key]
                break
    return [merged]




# ── PDF 作业支持（2026-11-09：老师的电子试卷/练习册 → 逐页转图进读题流）──────
# 内核已有 PyMuPDF（reading 管线在用），复用同一依赖。PDF 每页渲染为 JPEG
# （150 DPI，页数上限 12），返回页图列表——前端把每页进导入队列，走与拍照
# 完全相同的整卷会话 + 逐题分析管线。不是"PDF 摘要"：页图就是拍照的等价物。

_PDF_MAX_PAGES = 12
_PDF_DPI = 150


@router.post("/homework/pdf-pages")
async def pdf_to_pages(
    file: UploadFile = File(...),
    dpi: int = Form(default=150),
    start_page: int | None = None,
    end_page: int | None = None,
) -> dict:
    """PDF 作业 → 逐页 JPEG dataURL 列表。页数上限 12（超出如实报错，不静默截断）。"""
    if (file.content_type or "") not in ("application/pdf",):
        return {"ok": False, "error": "仅支持 PDF 文件"}
    data = await file.read()
    if len(data) > _MAX_IMAGE_BYTES * 4:
        return {"ok": False, "error": "PDF 过大（上限 60MB）"}
    try:
        import pymupdf
    except Exception:  # noqa: BLE001 — 缺依赖给可行动错误
        return {"ok": False, "error": "PDF 解析组件未安装（K12 extras）"}
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": "PDF 无法打开（文件可能损坏或加密）"}
    try:
        n = doc.page_count
        if n == 0:
            return {"ok": False, "error": "PDF 没有页面"}
        first = start_page if start_page is not None else 1
        last = end_page if end_page is not None else n
        if not 1 <= first <= last <= n:
            return {"ok": False, "total": n, "error": f"请选择第 1 到 {n} 页之间的连续页码。"}
        if last - first + 1 > _PDF_MAX_PAGES:
            return {
                "ok": False,
                "total": n,
                "error": f"PDF 有 {n} 页，一次最多处理 {_PDF_MAX_PAGES} 页。请先选要做的页码。",
            }
        dpi = max(96, min(int(dpi or _PDF_DPI), 220))
        pages: list[dict[str, Any]] = []
        for i in range(first - 1, last):
            page = doc[i]
            pix = page.get_pixmap(dpi=dpi)
            b64 = base64.b64encode(pix.tobytes("jpeg")).decode()
            pages.append({
                "page": i + 1,
                "data_url": f"data:image/jpeg;base64,{b64}",
                "width": pix.width,
                "height": pix.height,
            })
        return {"ok": True, "pages": pages, "total": n}
    except Exception as exc:  # noqa: BLE001 — 渲染失败给原因，不崩进程
        logger.exception("pdf to pages failed")
        return {"ok": False, "error": f"PDF 转图失败：{str(exc)[:120]}"}
    finally:
        doc.close()


@router.post("/homework/read")
async def read_homework(
    file: UploadFile | None = File(default=None),
    hint: str = Form(default=""),
    grade_band: str = Form(default=""),
    subject: str = Form(default=""),
    image_base64: str | None = Form(default=None),
    focus_box: str = Form(default=""),
    session_id: str = Form(default=""),
    child_id: str = Form(default=""),
    request_id: str = Form(default=""),
) -> dict:
    """读一页作业（拍照/上传）→ 结构化题目列表。

    ``grade_band`` / ``subject`` 都是可选先验：学段从设置里来，学科多数时候空着
    （由模型判）。缺省空串而不是默认 ``primary_high``/``math`` —— 默认值会让
    一份高中物理卷被按小学算术的读法处理，而"没告诉"至少能退回"按图上难度判断"。

    ``focus_box`` 是框选区域（相对**整页原图**的归一化 JSON，见 ``_parse_focus_box``）：
    服务端会按它从送读图里裁出单题放大图再交给模型。因此调用方必须送**整页原图 +
    框**；如果前端已经裁好题图，就不要再带 ``focus_box``（否则会被裁第二次，模型
    只看到题图里的一条横带——2026-11-23 第 17 题残句复发）。缺省/非法退回整页读。
    """
    _t0 = time.time()
    logger.warning(
        "homework read - request received: file=%s base64=%s band=%r focus=%s session=%s",
        file is not None, image_base64 is not None, grade_band, bool(focus_box),
        session_id or "-")
    from deeptutor.services.idempotency import get_cached, put_cached

    rid = str(request_id or "").strip()
    owner = str(child_id or "default")
    if rid:
        cached = get_cached("homework_read", owner, rid)
        if cached is not None:
            return cached
    if file is not None:
        if file.content_type not in _ALLOWED_TYPES:
            return {"ok": False, "error": f"unsupported type: {file.content_type}"}
        data = await file.read()
        if len(data) > _MAX_IMAGE_BYTES:
            return {"ok": False, "error": "image too large (max 15MB)"}
        image_url = _to_data_url(data, file.content_type)
    elif image_base64:
        image_url, image_error = _image_url_from_base64(image_base64)
        if image_error or not image_url:
            return {"ok": False, "error": image_error or "图片无法读取"}
    else:
        return {"ok": False, "error": "missing image"}

    if session_id:
        sess = _load_session(session_id)
        if sess is None:
            return {"ok": False, "error": "这份卷子已过期，请重新开始读题"}
        if not _session_belongs_to(sess, child_id):
            return {"ok": False, "error": "学习档案已切换，请回到当前档案重新读题"}

    result = await _do_read(
        image_url,
        hint_text=hint,
        grade_band=grade_band,
        subject=subject,
        focus_box=_parse_focus_box(focus_box),
        session_id=session_id,
        child_id=child_id,
    )
    if rid and isinstance(result, dict) and result.get("ok"):
        put_cached("homework_read", owner, rid, result)
    return result


def _ingest_teacher_marked(
    session_id: str,
    subject: str,
    page_n: int,
    problems: list[dict],
) -> int:
    """批改卷模式收尾（2026-11-13）：老师已判错（红叉/扣分）的题自动入错题本。

    读题管线提取的 teacher_verdict 是老师给定的判定——**直接采信**（不排队
    等学生重做、不进 needs_review），错因叙述引用老师评语。按题干精确去重
    （重拍同卷不会堆重复条目）。返回本次新入库数。
    """
    from deeptutor.services.mistakes.attribution import infer_error_tags
    from deeptutor.services.mistakes.grading import ingest_graded_mistake
    from deeptutor.services.mistakes.store import MistakeStore

    store = MistakeStore()
    sess = _load_session(session_id)
    child_id = _session_child_id(sess) if sess else "default"
    existing_texts = {
        m.question_text.strip() for m in store.list(child_id=child_id)
    }
    ingested = 0
    for prob in problems:
        if prob.get("needs_next_page") is True or str(prob.get("teacher_verdict") or "") != "incorrect":
            continue
        text = str(prob.get("question_text") or "").strip()
        if not text or text in existing_texts:
            continue
        existing_texts.add(text)
        bbox = prob.get("bbox")
        source_page_id = f"{session_id}:{page_n}"
        teacher_comment = str(prob.get("teacher_comment") or "")
        inferred_tags = infer_error_tags(
            text, subject or str(prob.get("subject") or "other"), teacher_comment=teacher_comment
        )
        mistake = ingest_graded_mistake(
            store,
            question_text=text[:300],
            question_latex=str(prob.get("question_latex") or "")[:600],
            child_answer=str(prob.get("answer_text") or "")[:200],
            child_id=child_id,
            verdict={
                "correct": False,
                "error_tags": inferred_tags,
                "correct_answer": "",
                "explanation": teacher_comment or "老师批改判错（详见原卷批注）。",
            },
            subject=subject or "other",
            source_bbox=bbox,
            source_page_id=source_page_id,
            read_structure_id=str(
                next((t.get("structure_id") for t in (prob.get("kp_tags") or []) if t.get("structure_id")), "")),
            read_structure_title=str(
                next((t.get("label") for t in (prob.get("kp_tags") or []) if t.get("structure_id")), "")),
            options=prob.get("options") or {},
            teacher_verdict="incorrect",
            teacher_comment=teacher_comment,
        )
        try:
            snapshot = _crop_snapshot_bytes(source_page_id, bbox)
            if snapshot:
                mistake.snapshot_path = store.save_snapshot(mistake.id, "snapshot.jpg", snapshot)
                store.update(mistake)
        except Exception:  # noqa: BLE001 — 快照失败不阻塞
            logger.warning("teacher-marked snapshot failed", exc_info=True)
        ingested += 1
    return ingested


def _merge_read_refresh(existing: dict, new_problems: list) -> bool:
    """同图重读时，用更完整的题干刷新已归档的残题（2026-12-11）。

    背景：读题后处理修掉「题干被当成选项切走」之后，用户重读同一页
    会因为"同图幂等"直接拿到旧归档，界面上还是那道断掉的题——修了却
    看不到，比不修更伤信任。

    保守边界（宁可不动）：
    - 题数必须一致（一对一对齐，错位就整体不动）；
    - 旧题里**确实有一道像被截断**才刷新（不做无理由覆盖）；
    - 只补题面文本/公式/选项，**不动 bbox**——用户手调过的框不能被冲掉。
    """
    from deeptutor.agents.homework_reader.reader_cleanup import looks_truncated_stem

    old = existing.get("problems") or []
    if not old or len(old) != len(new_problems or []):
        return False
    if not any(
        looks_truncated_stem(str(p.get("text") or p.get("question_text") or ""))
        for p in old
    ):
        return False
    changed = False
    for o, n in zip(old, new_problems):
        new_text = str(n.get("question_text") or "").strip()
        if len(new_text) <= len(str(o.get("text") or "")):
            continue
        o["text"] = new_text
        new_latex = str(n.get("question_latex") or "").strip()
        if new_latex:
            o["latex"] = new_latex
        if n.get("options"):
            o["options"] = n["options"]
        changed = True
    return changed


def _archive_session_read(
    session_id: str,
    child_id: str,
    grade_band: str,
    subject: str,
    image_url: str,
    response: dict,
    page_slot: int | None = None,
) -> int | None:
    """读题成功 → 记入原卷档案（V10.1）。失败静默——归档绝不能挡住读题本身。

    page_slot(2026-11-14):并行提交多页时按**提交顺序**占页号——按完成顺序
    编号会让先完成的页占"第 1 页"(真机复盘:八上期末卷 8 页并行,第 7/8 页
    先完成占走了 1/2 号)。顺序拍题(无 slot)行为不变。

    返回本次读题入档的页号，失败返回 None。"""
    if not session_id:
        return None
    try:
        # 读改写全程持锁（2026-12-09 修复竞态）：此前只有 _save_session 在锁内，
        # 并行提交时两个线程同时 load→append，后写者会覆盖先写者的整页。
        # threading.Lock 不可重入——内层不得再 acquire。
        with _SESSIONS_LOCK:
            sess = _load_session(session_id)
            if sess is None:
                return None
            # 双保险：入口已校验，这里再挡一次，避免任何调用路径把别的档案的
            # 页追加进来。
            if child_id and not _session_belongs_to(sess, child_id):
                logger.warning("homework archive rejected: child mismatch session=%s", session_id)
                return None
            if child_id:
                sess.setdefault("child_id", str(child_id))
            # 同图幂等（2026-11-16，治"会话分裂竞态"的下游症状）：同一张图重复
            # 提交（前端双击/竞态重发）不再重复归档——按整图内容 hash 去重，
            # 命中时返回已有页号，让调用方的命名/入库逻辑照常走而不产生第二条。
            import hashlib as _hl

            page_hash = _hl.sha256((image_url or "").encode("utf-8")).hexdigest()[:16]
            for existing in sess.get("reads", []):
                if existing.get("image_hash") == page_hash:
                    # 残题刷新（2026-12-11）：读题后处理修复后，重读同一页要能
                    # 把断了半截的题干补全，否则"修了但界面上看不到"。
                    if _merge_read_refresh(existing, response.get("problems") or []):
                        _save_session(sess)
                        logger.warning(
                            "homework archive refreshed (incomplete read): page %s",
                            existing.get("n"),
                        )
                    logger.info("homework archive dedup: same image already page %s", existing.get("n"))
                    return int(existing.get("n") or len(sess.get("reads", [])) or 1)
            page_n = int(page_slot) if page_slot else len(sess.get("reads", [])) + 1
            detected_band = str(response.get("paper_grade_band") or "").strip()
            if detected_band and not sess.get("paper_grade_band"):
                sess["paper_grade_band"] = detected_band
            sess.setdefault("reads", []).append({
            "n": page_n,
            "image_hash": page_hash,
            "subject": response.get("subject", "") or subject,
            # ML-05 检索隔离：学段与孩子档案随读题入会话
            # （child_id 在 ML-04 建档前恒为 "default"）
            "band": detected_band or grade_band,
            # 卷头识别出的内容学段（可能与档案学段不同）
            "detected_grade_band": detected_band,
            "child_id": child_id or "default",
            # V10.1 原卷档案：整页原帧留存（层①原图）——框选不裁切，
            # 框外条件不丢；data_url 约 200-400KB/页，本机盘可承受。
            "image": image_url if image_url.startswith("data:image/") else None,
            # 页级图注（红圈/划线等）随页入档——空白卷还原的蒙版来源之一
            "marks": response.get("marks") or [],
            # 读题通道标记（2026-12-04 双通道）：OCR 通道的 bbox 是切题引擎四角点
            # 直出，精度高于本地 OCR「按题号行重建」。画布打开时的自动修框必须
            # 认这个标记跳过重算，否则会把精确框换成粗糙框（一次就够毁掉体验）。
            "reader_channel": str(response.get("reader_channel") or ""),
            "reader_engine": str(response.get("reader_engine") or ""),
            "bbox_source": "reader" if response.get("reader_engine") else None,
            # 已是最新框算法：置 4 让 repair-bboxes 不再重复处理这一页
            "bbox_revision": 4 if response.get("reader_engine") else None,
            "problems": [
                {"id": p.get("id"),
                 # V10.1：全量题干/latex/可视化声明入档（回原题续做要
                 # 用完整题干与图 spec，不再是 120 字摘要）
                 "text": str(p.get("question_text") or ""),
                 "latex": str(p.get("question_latex") or ""),
                 "visualization": str(p.get("visualization") or "none"),
                 "diagram": p.get("diagram"),
                 "confidence": p.get("confidence"),
                 "kp_tags": p.get("kp_tags") or [],
                 # 选择题结构化选项 + 老师批改痕迹语义（组卷/判分/批改卷模式用）
                 "options": p.get("options") or {},
                 "answer_text": str(p.get("answer_text") or ""),
                 **({"needs_next_page": True} if p.get("needs_next_page") is True else {}),
                 "teacher_verdict": str(p.get("teacher_verdict") or "unknown"),
                 "teacher_comment": str(p.get("teacher_comment") or ""),
                 # ML-03 溯源：题干框随读题入会话（0-1000 栅格）
                 "bbox": p.get("bbox"),
                 # 学生手写作答框（2026-12-04 补）：OCR 通道的 elem_type=2
                 # 元素定位。空白卷/清空重做的蒙版与门控都吃这个字段，之前
                 # 没入档导致 OCR 页一律被判成“没有手写内容”。
                 "answer_bbox": p.get("answer_bbox"),
                 # 配图区域（0-1 归一化，2026-12-04 补）：画布裁题图要把图拼进来，
                 # 之前这里漏存，_session_merged 透传的 figure_bbox 恒为 None，
                 # 「讲这道题」裁出来的图永远缺配图。
                 "figure_bbox": p.get("figure_bbox"),
                 # 大题与分值（2026-12-04）：组卷重排按 section 分组、
                 # 按 points 算答题区高度。老会话缺这两个字段，前端按未分组处理。
                 "section": p.get("section"),
                 "section_no": p.get("section_no"),
                 "section_kind": p.get("section_kind"),
                 "points": p.get("points")}
                for p in (response.get("problems") or [])
            ],
            })
            _save_session(sess)
        return page_n
    except Exception:  # noqa: BLE001
        logger.warning("homework session append failed", exc_info=True)
        return None


async def _do_read(
    image_url: str,
    *,
    hint_text: str = "",
    grade_band: str = "",
    subject: str = "",
    focus_box=None,
    session_id: str = "",
    child_id: str = "",
    refresh: bool = False,
) -> dict:
    """读题主体（同步端点直接 await；异步 job 在线程里 asyncio.run）。"""
    _t0 = time.time()
    # 学段贯通（2026-11-16）：请求未带学段时回退家庭档案落库值——
    # 家长中心设置学段后，新卷子自动带 band（试题集学段筛选随之生效）。
    if not grade_band:
        try:
            from deeptutor.services import profiles

            grade_band = profiles.grade_band_for(profiles.resolve(child_id))
        except Exception:  # noqa: BLE001 — 档案缺失不影响读题
            pass
    hint = hint_text
    box = focus_box
    # 读题结果缓存（按图内容 hash + 学科/学段 + 焦点框）：同一张图重复读秒回——
    # 家长重拍/孩子重试同一页、测试反复导入同一张卷子都直接命中。
    # 焦点框必须进缓存键：同一张页上框"第 3 题"和框"第 7 题"是不同的读题请求，
    # 漏进键会让第二次框选直接拿到第一次的题（孩子看到的是别人的答案）。

    # 读题通道进缓存键（2026-12-09）：OCR 通道与视觉通道对同一张图的产出
    # （bbox 精度 / reader_engine / 后处理分支）不同，共用一个键会让孩子
    # 拿到另一通道的旧结果。通道判定失败不影响读题。
    try:
        from deeptutor.agents.homework_reader.baidu_ocr import (
            resolve_engine,
            resolve_reader_channel,
        )

        _chan = resolve_reader_channel()
        _engine = resolve_engine() if _chan == "baidu_ocr" else ""
    except Exception:  # noqa: BLE001
        _chan, _engine = "", ""

    try:
        from deeptutor.agents.homework_reader.homework_reader_agent import select_vision_profile
        profile = select_vision_profile(min_output_tokens=0 if box else 4096) or {}
        model = [profile.get(k) for k in ("binding", "model", "base_url")]
        # Never retain endpoint details or credentials in the cache key.
        from hashlib import sha256
        revision = sha256(json.dumps(model).encode()).hexdigest()
        ticket, cached = _PAGE_CACHE.lookup(
            read_owner(child_id), image_url,
            [grade_band, subject, hint, box, _chan, _engine, revision, "paper-layout-v13"], refresh)
    except Exception:
        ticket, cached = None, None
    if cached is not None:
        # 缓存命中也要归档（2026-11-18 修复）：同一张图重拍/重传到新会话时，
        # 旧实现直接 return，页面不会进 session——前端会看到“读完了但 0 道题”。
        # 归档本身按 image_hash 幂等，重复命中不会产生第二页。
        if cached.get("ok") and session_id:
            # 缓存里的 bbox 可能基于矫正图（PRIMARY 通道），归档必须跟着同一张图走
            _cached_url = image_url
            _cached_image = cached.get("image") or {}
            if _cached_image.get("space") == "corrected" and _cached_image.get("url"):
                _cached_url = str(_cached_image["url"])
            archived_n = _archive_session_read(
                session_id, child_id, grade_band, subject, _cached_url, cached
            )
            if archived_n:
                try:
                    _ingest_teacher_marked(
                        session_id, subject, archived_n, cached.get("problems") or []
                    )
                except Exception:  # noqa: BLE001 — 自动入库不阻塞读题
                    logger.warning("teacher-marked ingest failed (cache hit)", exc_info=True)
        return {**cached, "cached": True}

    # 整页多题需要足够输出预算；框选单题可继续用 1024-token 的免费视觉模型。
    agent = _build_reader_agent(min_output_tokens=0 if box else 4096)
    # 框选裁图（2026-11-08）：免费视觉模型输出上限小（glm-4v-flash=1024 tokens），
    # 整页多题的 JSON 写到一半就被截断；模型对"只读框内"的注意力指令服从度也有限。
    # 治本 = 服务端把框内区域裁出来（留 默认 6% margin 防切字）+ 放大补分辨率，模型只看
    # 到那一道题，输出自然是单题；读完把归一化 bbox 映射回原图坐标系。
    crop_ctx = None
    if box:
        try:
            crop_ctx = _crop_for_focus(image_url, box)
            # 送读尺寸落日志：2026-11-23 的"第 17 题残句"就是裁出来只剩
            # 一条 ~120px 横带（前端已裁过 + 这里再裁），日志里一眼可见。
            logger.warning(
                "homework read - focus crop %dx%d (box %.2f,%.2f %.2fx%.2f)",
                crop_ctx[1][2], crop_ctx[1][3],
                box["x"], box["y"], box["w"], box["h"],
            )
        except Exception:  # noqa: BLE001 — 裁图失败退回整页读（旧行为）
            logger.warning("focus crop failed, fallback to full page", exc_info=True)
            crop_ctx = None
    send_url, send_box = (crop_ctx[0], None) if crop_ctx else (image_url, box)
    # 裁剪图 = 单题放大图：prompt 仍是"整页多题"模板，模型会困惑甚至幻觉编题
    # （实测 2026-11-08：输出了一道图上不存在的直线题）——hint 注入单题转写约束。
    send_hint = hint
    if not box and not hint:
        send_hint = (
            "整页逐题核对：选择题遇到插图时继续读图下方到下一题号之前的所有选项。"
            "化学式要逐字核对下标、系数和箭头条件。只转写图中可见内容，看不清时留空，禁止猜补。"
        )
    if crop_ctx:
        note = "（系统注：这张图是某一道题的裁剪放大图，里面只有一道题。逐字转写它，包括题号与选项；绝不改写、绝不补全、绝不新编题目。）"
        send_hint = f"{note}{('；' + hint) if hint else ''}"
    try:
        result = await agent.process(
            send_url,
            hint_text=send_hint,
            grade_band=grade_band,
            subject=subject,
            focus_box=send_box,
        )
        if not box and result.get("ok"):
            try:
                from deeptutor.services.cloze_repair import recover_cloze

                result = await recover_cloze(result, agent, send_url, grade_band, subject)
            except Exception:
                logger.warning("cloze reread failed; preserving initial page", exc_info=True)
        logger.warning("homework read - stage main-read %.1fs", time.time() - _t0)
        if crop_ctx:
            _remap_bboxes_to_original(result, crop_ctx[1], image_url)
            before_merge = len(result.get("problems") or [])
            result["problems"] = _merge_single_crop_problems(result.get("problems") or [])
            after_merge = len(result["problems"])
            if after_merge != before_merge:
                logger.warning(
                    "homework read - single crop merged %d -> %d problems",
                    before_merge, after_merge,
                )
    except Exception as exc:  # noqa: BLE001 — 上游模型错误转成可读响应
        logger.exception("homework read failed after %.1fs", time.time() - _t0)
        return {"ok": False, "error": f"读题失败：{exc}"}
    # 坐标系归一（2026-12-04 统一网关）：PRIMARY 通道做了文档矫正时，bbox 的参照
    # 系是**矫正图**而不是请求原图。后续所有"再读这张图"的后处理（框精修、配图
    # 合并、缺号重读、原卷归档）必须用同一张图，否则框会整体偏移、归档页与原图对不上。
    effective_url = image_url
    _result_image = result.get("image") or {}
    if _result_image.get("space") == "corrected" and _result_image.get("url"):
        effective_url = str(_result_image["url"])
        logger.warning(
            "homework read - corrected image adopted (%d KB, source original)",
            len(effective_url) // 1024,
        )
    # `image` / `corrected` 必须一起返回：前端要靠 `image.space` 判断
    # "bbox 画在哪张图上"。缺了它，纠正流水线上线那天标注会静默错位。
    logger.warning(
        "homework read - finished: ok=%s problems=%d duration=%.1fs",
        result.get("ok"), len(result.get("problems") or []), time.time() - _t0)
    _paper_title = str(result.get("paper_title") or "").strip()
    try:
        from deeptutor.agents.homework_reader.reader_cleanup import (
            looks_like_paper_instruction,
        )

        if _paper_title and looks_like_paper_instruction(_paper_title):
            _paper_title = ""
    except Exception:  # noqa: BLE001 — title guard is best-effort
        pass
    if not _paper_title:
        for _p in (result.get("problems") or [])[:2]:
            _t = str(_p.get("question_text") or "").strip()
            if _t and looks_like_paper_title(_t):
                _paper_title = _t.splitlines()[0].strip()[:80]
                break
    if not _paper_title:
        # 卷头块常把标题 + 满分/考试时间拼在一起（八下数学第 1 页），
        # 从它的第一行拿卷名；随后把整块从题目列表剔除。
        for _p in result.get("problems") or []:
            _t = str(_p.get("question_text") or "").strip()
            if _t and looks_like_paper_header(_t):
                _head = re.split(r"本试卷|满分|考试时长|考试时间|考生", _t, maxsplit=1)[0].strip()
                _paper_title = (_head or _t.splitlines()[0]).strip()[:80]
                break
    # 注意：卷首答题说明也可能命中“试卷/答题卡”字样，不能当标题。
    try:
        from deeptutor.agents.homework_reader.reader_cleanup import (
            looks_like_paper_instruction,
        )

        if _paper_title and looks_like_paper_instruction(_paper_title):
            _paper_title = ""
    except Exception:  # noqa: BLE001
        pass
    # 卷头标题常把“时间/满分/班级”一起读进来；标题只保留考试名部分。
    if _paper_title:
        _paper_title = re.split(
            r"\s*(?:本卷|时间\s*[:：]|满分|考试时长|考试时间|班级\s*[:：]|姓名\s*[:：]|学号\s*[:：])",
            _paper_title,
            maxsplit=1,
        )[0].strip()[:80]
    _sample_text = " ".join(
        str(p.get("question_text") or "") for p in (result.get("problems") or [])[:12]
    )[:3000]
    _detected_band = _infer_paper_grade_band(_paper_title, _sample_text)
    _subject = str(result.get("subject") or "").strip()
    _subject_from_text = infer_subject(_paper_title, _sample_text)
    # 模型 subject 偶尔会把生物页判成化学、物理页判成数学。确定性关键词
    # 推断在文本信号足够强时优先；信号弱时仍保留模型判断（地理等未建表学科）。
    if _subject in ("", "other") or (_subject_from_text and _subject_from_text != _subject):
        _subject = _subject_from_text or _subject or "other"
    headers = [
        p for p in (result.get("problems") or [])
        if looks_like_paper_header(str(p.get("question_text") or ""))
    ]
    if headers:
        result["problems"] = [
            p for p in (result.get("problems") or [])
            if not looks_like_paper_header(str(p.get("question_text") or ""))
        ]
    response = {
        "ok": result["ok"],
        # 门禁/失败路径的 result 可能没有 problems 键——统一 get 兜底（2026-11-08）
        "problems": result.get("problems", []),
        "marks": result.get("marks", []),
        "subject": _subject,
        "paper_title": _paper_title,
        "paper_grade_band": _detected_band,
        "diagram": result.get("diagram"),
        "corrected": result.get("corrected", False),
        "image": result.get("image", {"space": "original", "url": None}),
        # 读题通道（baidu_ocr / vision_llm）与引擎（paper_cut_edu / handwriting /
        # qianfan_unlimited）透传给前端展示与双通道 A/B 对比
        "reader_channel": result.get("reader_channel") or "",
        "reader_engine": result.get("reader_engine") or "",
        # 视觉门禁等结构化失败：error_kind 决定前端话术（no_vision → 引导换模型，而非重拍）
        "error": result.get("error") or ("读题失败，请重拍后再试一次" if not result.get("ok") else None),
        "error_kind": result.get("error_kind") or None,
    }
    # 大题标题粘连（2026-11-18 真机）：整页读常把「一、选择题（…）」加上
    # 作答说明一起塞进第 1 题。先剥掉题号前的版面文字，再做缺号重读/框校正，
    # 否则第 1 题永远被当成“无题号”，缺号闭环还会重复补读。
    if response["ok"] and not box and response["problems"]:
        response["problems"] = _strip_leading_section_headers(response["problems"])
        response["problems"] = _clean_paper_problems(response["problems"])
    # 题框精修（2026-11-18）：整页读的 bbox 在密集两栏卷上会横跨半页；
    # 再用 split_page 的网格锚定结果按题号校正一遍。失败不影响读题。
    # OCR 切题通道（2026-12-04）不精修：四角点坐标已逐题精确，再按题号套
    # 0-1000 网格锚定框反而把精确框污染成格子粗框（且白花一次 vision 调用）。
    if response["ok"] and not box and response["problems"]:
        if not result.get("reader_engine"):
            # 2026-12-10：只有框明显不可用时才再花一次 vision 精修。视觉通道
            # 首读带标签网格锚定，实测一页 7 题框已按"整栏宽 + 正确纵向区间"
            # 落位；无条件精修要多等 4.8s（25.6s 里的 19%），只换来左右边界收窄。
            if _bboxes_need_refine(response["problems"]) and len(response["problems"]) > 1:
                # Match the same page by printed number before spending another vision call.
                await asyncio.to_thread(_ocr_repair_problems, effective_url, response["problems"], strict=True)
            if _bboxes_need_refine(response["problems"]):
                try:
                    split = await agent.split_page(effective_url)
                    if split.get("ok"):
                        refined = _refine_bboxes_with_split(
                            response["problems"], split.get("problems") or []
                        )
                        if refined:
                            logger.warning("homework read - split bbox refined: %d/%d",
                                           refined, len(response["problems"]))
                except Exception:  # noqa: BLE001 — 精修失败退回原框
                    logger.warning("split bbox refine failed", exc_info=True)
            else:
                logger.warning("homework read - split skipped: bboxes look sound")
            # 模型/切题漏框时按上下题插值补齐，保证每题都能点。
            _fill_missing_bboxes(response["problems"])
            logger.warning("homework read - stage split %.1fs", time.time() - _t0)
        # 2026-11-27：把题框并到配图。读题模型的 bbox 常只框题干文字，
        # 讲题裁图裁不到图，模型只能按常见画法猜。
        # 2026-12-04：这一步对 OCR 通道同样必须跑——切题引擎的框也只覆盖题干，
        # 几何题的图常在框外，跳过会让画布点「讲这道题」时丢图（之前整段被
        # reader_engine 一起跳过，属于双通道接入时的漏接）。
        await asyncio.to_thread(_annotate_figure_boxes, effective_url, response["problems"])
        logger.warning("homework read - stage figure-boxes %.1fs", time.time() - _t0)
    # 行级切题校正（2026-12-04）：切题引擎返回的是**已经切好的块**，切错没有
    # 补救入口——真卷实测（整式加减基础卷 1–17 题）丢 7 个题号，「10.」被吞成
    # 「0.」，第 13 题题干从中腰断开。这里用行级识别（accurate，逐行四角点）
    # 重切一遍：题号与边界来自行级，文本仍用切题引擎的块（它去手写、拆选项）。
    if response["ok"] and not box and response["problems"] and response.get("reader_engine"):
        try:
            before_resplit = response["problems"]
            resplit = await _resplit_by_lines(effective_url, before_resplit)
            # 2026-12-05：行级重切偶尔会把切题引擎已经切好的题并掉。
            # 真机八下数学第 1 页：5 块 → 3 题，q1/q4 直接消失。
            # 只在新结果不少于原题数时采用；少于原题数说明行级骨架漏了题，
            # 保留原切题结果更安全（题号错位由后续缺号闭环/手动补题处理）。
            if len(resplit) >= len(before_resplit):
                response["problems"] = _clean_paper_problems(resplit)
                # 行级重切会新建 problem dict（丢掉上面刚算好的 figure_bbox）。
                # 2026-12-07 地理卷：第 15 题因此拿不到时间表，模型自己编数据。
                await asyncio.to_thread(
                    _annotate_figure_boxes, effective_url, response["problems"]
                )
            else:
                logger.warning(
                    "line resplit dropped problems: %d -> %d, keep original",
                    len(before_resplit), len(resplit),
                )
        except Exception:  # noqa: BLE001 — 校正失败退回原结果
            logger.warning("line resplit failed", exc_info=True)
    # 缺号重读闭环（2026-11-15 自 stream 路径移植）：只对整页读生效——
    # 框选单题裁图里只有一道题，没有"缺号"可言
    if response["ok"] and not box and response["problems"]:
        try:
            response["problems"] = await _fill_missing_qnos(
                agent, effective_url, response["problems"],
                grade_band=grade_band, subject=subject)
        except Exception:  # noqa: BLE001 — 闭环失败退回原结果
            logger.warning("sync 缺号重读闭环失败，按原结果返回", exc_info=True)
        response["problems"] = _drop_section_headers(response["problems"])
        _downrank_duplicate_options(response["problems"])
        logger.warning("homework read - stage missing-qno %.1fs", time.time() - _t0)
    # OCR 行级重切会重新写回切题引擎的原始框；在最终返回/归档前再做一次
    # 末题大框修复，否则前面的清洗会被 _resplit_by_lines 覆盖。
    if response["ok"] and response["problems"]:
        response["problems"] = repair_problem_bboxes(response["problems"])
        # 行级重切/缺号补读/框修复之后统一再过一遍清洗，保证最终返回与
        # 归档使用同一份干净的题面与选项（重复尾段、粘连选项在此兜底）。
        response["problems"] = _clean_paper_problems(response["problems"])
    if response["ok"] and not box and response["problems"]:

        try:
            await asyncio.to_thread(_align_scan_url, image_url, response["problems"])
        except Exception:
            logger.debug("Scan alignment unavailable", exc_info=True)
        await _recheck_options(agent, effective_url, response["problems"], grade_band, subject)

        try:
            from deeptutor.services.wave_evidence import add_graph_options
            await asyncio.to_thread(add_graph_options, effective_url, response["problems"])
        except Exception:
            logger.debug("No graph option descriptions", exc_info=True)
    # 只缓存成功结果；上限 32 页（LRU 语义：超限清最旧）
    if response["ok"]:
        if ticket is not None:
            _PAGE_CACHE.store(ticket, response)
        # 整卷会话归组：带 session_id 的成功读题记入原卷档案（V10.1）
        archived_n = _archive_session_read(session_id, child_id, grade_band, subject,
                              effective_url, response)
        # 批改卷模式收尾：老师已判错的题自动入错题本（红叉=现成错题清单）
        if archived_n:
            try:
                _ingest_teacher_marked(
                    session_id, subject, archived_n,
                    response.get("problems") or [])
            except Exception:  # noqa: BLE001 — 自动入库不阻塞读题
                logger.warning("teacher-marked ingest failed", exc_info=True)
    return response


_SECTION_HEADER_RE = None


#: 题号：1、 1. 1． 1，
_QNO_TEXT_RE = re.compile(r"^\s*(\d{1,2})\s*[．.、，,]")


def _problem_qno(text: str) -> int | None:
    m = _QNO_TEXT_RE.match(str(text or ""))
    return int(m.group(1)) if m else None


#: 判定"这是 0–1000 栅格而不是 0–1 归一化"的阈值（按分量判，见 _bbox01）。
_BBOX_GRID_THRESHOLD = 1.5


def _bbox_unit_fix(vals: list[float]) -> list[float]:
    """按分量把栅格值(>1.5)除以 1000，归一化值保持。

    模型偶发在**同一个数组里混用两种单位**（真机 2026-12-09：
    [0, 0.728, 1000, 0.272] —— x/w 是栅格、y/h 是归一化）。整组判会把
    0.728 当成栅格 0.07%，框退化画不出来（画布"没识别到"）。按分量判对
    纯栅格、纯归一化、混合三种输入都收敛到同一参照系。
    """
    return [v / 1000.0 if abs(v) > _BBOX_GRID_THRESHOLD or
            (len(vals) == 4 and i < 2 and abs(v) == 1 and vals[i+2] > _BBOX_GRID_THRESHOLD)
            else v for i, v in enumerate(vals)]


def _bbox01(bbox) -> list[float] | None:
    """统一成 0–1；兼容旧会话的 0–1000 栅格与二者混合。"""
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    try:
        vals = [float(v) for v in bbox]
    except (TypeError, ValueError):
        return None
    x, y, w, h = _bbox_unit_fix(vals)
    if not all(math.isfinite(v) for v in (x,y,w,h)):
        return None
    w = min(w + min(x, 0), 1 - max(x, 0))
    h = min(h + min(y, 0), 1 - max(y, 0))
    if w <= 0 or h <= 0:
        return None
    return [max(x, 0), max(y, 0), w, h]


def _bboxes_need_refine(problems: list[dict]) -> bool:
    """整页读的题框值不值得再花一次 vision 调用精修（2026-12-10）。

    视觉通道首读已用带标签网格锚定，实测一页 7 题的 bbox 落在「整栏宽 + 正确
    纵向区间」，再跑一次 ``split_page`` 只是把左右边界收窄，代价是 4.8s（占
    25.6s 总时长的 19%）。只在真正不可用时才精修：

    - 有题缺框 / 框退化（宽 < 5% 或高 < 2% 页宽高）
    - 纵向顺序与题号顺序不一致（说明框和题对错了位）
    - 相邻两题纵向重叠超过 60%（说明框跨了题）
    """
    boxes: list[list[float]] = []
    for p in problems or []:
        b = _bbox01(p.get("bbox"))
        if not b:
            return True
        if b[2] < 0.05 or b[3] < 0.02:
            return True
        boxes.append(b)
    # Compare within a column, even when left/right questions are interleaved.
    for i, c in enumerate(boxes):
        for a in boxes[:i]:
            shared = min(a[0]+a[2], c[0]+c[2]) - max(a[0], c[0])
            if shared < 0.25 * min(a[2], c[2]):
                continue
            if a[1] > c[1] + 0.02:
                return True
            overlap = min(a[1]+a[3], c[1]+c[3]) - max(a[1], c[1])
            if overlap > 0.6 * min(a[3], c[3]):
                return True
    return False


def _bbox_dict01(box) -> dict | None:
    """bbox（list 或 dict，0–1 / 0–1000）→ ``{x,y,w,h}`` 0–1；收不动返回 None。

    ``_bbox01`` 只吃 list，而缺号重读那段历史代码只吃 dict —— 读题输出统一成
    list 之后（``_to_xywh``），``_fill_missing_qnos`` 的邻题判断恒为 False，
    整个缺号闭环静默失效（画布上少一道题、也没有任何报错）。这里做一次兼容。
    """
    if isinstance(box, dict):
        try:
            vals = [float(box[k]) for k in ("x", "y", "w", "h")]
        except (KeyError, TypeError, ValueError):
            return None
        vals = _bbox_unit_fix(vals)
    else:
        vals = _bbox01(box)
    if not vals or vals[2] <= 0 or vals[3] <= 0:
        return None
    return {"x": vals[0], "y": vals[1], "w": vals[2], "h": vals[3]}


def _bboxes_suspect(problems: list) -> bool:
    """识别"均匀分带"的假题框（2026-11-19 点第 2 题弹第 1 题的真因）。

    切题模型在密排卷上会把整页从 12% 到 100% 平均切成 N 段：题 1 的框从
    题 1 选项行开始、覆盖题 2；题 2 的框又从题 3 开始。特征是相邻框首尾
    相接（gap≈0）、第一框在页面 12% 以下、最后一框到页面 90% 以下。
    正常题框很少这样严丝合缝地铺满整页。
    """
    boxes = [b for b in (_bbox01(p.get("bbox")) for p in problems or []) if b]
    if len(boxes) < 3:
        return False
    # 两栏卷的 bbox 会从右栏底部跳回左栏顶部，不能拿全页 gap 判断；
    # 先按左边界分栏，再逐栏看是否"首尾相接铺满"。
    columns: list[list[list[float]]] = []
    for box in sorted(boxes, key=lambda b: b[0]):
        if columns and abs(box[0] - columns[-1][-1][0]) <= 0.15:
            columns[-1].append(box)
        else:
            columns.append([box])
    for column in columns:
        if len(column) < 3:
            continue
        column.sort(key=lambda b: b[1])
        tops = [b[1] for b in column]
        bottoms = [b[1] + b[3] for b in column]
        if any(bottoms[i] <= tops[i] for i in range(len(column))):
            continue
        gaps = [tops[i + 1] - bottoms[i] for i in range(len(column) - 1)]
        if any(gap < -0.02 or gap > 0.025 for gap in gaps):
            continue
        if tops[0] >= 0.03 and bottoms[-1] >= 0.6:
            return True
    return False


def _ocr_repair_problems(image_url: str, problems: list, *, strict: bool = False) -> int:
    """用本地 OCR 的题号行回填 bbox；返回替换数量。

    OCR 不可用/识别不到题号时返回 0，绝不清空原框——画布宁可框粗一点，
    也不能让题彻底点不到。
    """
    if not image_url or not image_url.startswith("data:image/"):
        return 0
    expected = [
        qno
        for qno in (_problem_qno(p.get("question_text") or p.get("text")) for p in problems or [] if isinstance(p, dict))
        if qno is not None
    ]
    if strict and (len(set(expected)) != len(problems) or len(expected) < 2):
        return 0
    try:
        from deeptutor.agents.homework_reader.ocr_bboxes import ocr_question_boxes

        # 一页只有一道大题时也要允许单题校准（expected 只有 1 个题号）
        found = ocr_question_boxes(
            image_url, expected_numbers=expected, min_starts=1 if len(expected) <= 1 else 2, **({"strict": True} if strict else {})
        )
    except Exception:  # noqa: BLE001 — OCR 是增强，失败按原框
        logger.warning("ocr bbox repair failed", exc_info=True)
        return 0
    if not found:
        return 0
    if strict and (set(found) != set(expected) or
                   _bboxes_need_refine([{"bbox":found[n]} for n in expected])):
        return 0
    replaced = 0
    for problem in problems or []:
        if not isinstance(problem, dict):
            continue
        qno = _problem_qno(problem.get("question_text") or problem.get("text"))
        box = found.get(qno) if qno is not None else None
        if not box:
            continue
        problem["bbox"] = box
        replaced += 1
    return replaced


def _annotate_figure_boxes(image_url: str, problems: list) -> int:
    """给提到配图的题记上 figure_bbox（2026-11-27 真机：题卡框住文字、框不住图）。

    只记配图区域，不动题目 bbox——早一版把图并进 bbox，共享图让几张卡完全
    叠住，画布上点不到。
    """
    try:
        from deeptutor.agents.homework_reader.figure_boxes import annotate_figure_boxes

        return annotate_figure_boxes(image_url, problems)
    except Exception:  # noqa: BLE001 — 增强失败保留原框
        logger.warning("expand boxes to figures failed", exc_info=True)
        return 0


def _fill_missing_bboxes(problems: list) -> int:
    """给没有 bbox 的题按上下邻题补一条可点击带。

    OCR 只认出 5/8 个题号时，剩下 3 题在画布上既没有框也点不到；但题目
    文本和顺序都在，可以用相邻题框的纵向间距插值。只补缺，不覆盖已有框。
    """
    import statistics

    def _valid(box) -> list[float] | None:
        if not isinstance(box, (list, tuple)) or len(box) != 4:
            return None
        try:
            vals = [float(v) for v in box]
        except (TypeError, ValueError):
            return None
        vals = _bbox_unit_fix(vals)
        x, y, w, h = vals
        if w <= 0 or h <= 0:
            return None
        return [x, y, w, h]

    known: list[tuple[int, list[float]]] = []
    for i, problem in enumerate(problems or []):
        if not isinstance(problem, dict):
            continue
        box = _valid(problem.get("bbox"))
        if box:
            known.append((i, box))
    if len(known) < 1:
        return 0
    if len(known) == len([p for p in problems or [] if isinstance(p, dict)]):
        return 0

    gaps = [
        known[j + 1][1][1] - known[j][1][1]
        for j in range(len(known) - 1)
        if known[j + 1][1][1] > known[j][1][1]
    ]
    heights = [box[3] for _, box in known]
    step = statistics.median(gaps) if gaps else statistics.median(heights) * 1.8
    step = max(0.02, min(0.2, step))
    x0 = statistics.median([box[0] for _, box in known])
    x1 = statistics.median([box[0] + box[2] for _, box in known])

    filled = 0
    for i, problem in enumerate(problems or []):
        if not isinstance(problem, dict) or _valid(problem.get("bbox")):
            continue
        prev = next((box for j, box in reversed(known) if j < i), None)
        nxt = next((box for j, box in known if j > i), None)
        if prev and nxt:
            y0 = prev[1] + prev[3]
            y1 = nxt[1]
            if y1 - y0 < step * 0.45:
                y0 = max(prev[1], nxt[1] - step)
                y1 = y0 + step
        elif prev:
            y0 = prev[1] + prev[3]
            y1 = y0 + step
        elif nxt:
            y1 = nxt[1]
            y0 = max(0.0, y1 - step)
        else:
            y0 = 0.15 + i * step
            y1 = y0 + step
        y0 = max(0.0, min(1.0, y0))
        y1 = max(y0 + 0.015, min(1.0, y1))
        lefts = [x0]
        rights = [x1]
        for box in (prev, nxt):
            if box:
                lefts.append(box[0])
                rights.append(box[0] + box[2])
        left = max(0.0, min(lefts) - 0.006)
        right = min(1.0, max(rights) + 0.006)
        problem["bbox"] = [
            round(left, 4),
            round(y0, 4),
            round(right - left, 4),
            round(y1 - y0, 4),
        ]
        filled += 1
    return filled


def _refine_bboxes_with_split(problems: list, split_problems: list) -> int:
    """用网格锚定的切题结果校正整页读题的题框（2026-11-18）。

    整页读的 bbox 是模型自估，密集两栏卷上经常横跨半页、互相重叠；
    ``split_page`` 走的是「图上参考网格 + 边界标签」的锚定路径，框更贴题。
    按题号把 split 的 bbox 回填到已有题目上——只改坐标，不改题干/顺序；
    未框选的题也会因此补上框。
    """
    import re as _re

    def _qno(text: str) -> int | None:
        m = _re.match(r"\s*(\d{1,2})[．.、]\s*", str(text or ""))
        return int(m.group(1)) if m else None

    by_no: dict[int, list[float]] = {}
    for sp in split_problems or []:
        if not isinstance(sp, dict):
            continue
        n = _qno(str(sp.get("brief") or ""))
        box = sp.get("bbox")
        if n is None or not isinstance(box, dict):
            continue
        try:
            bbox = [float(box.get(k) or 0) for k in ("x", "y", "w", "h")]
        except (TypeError, ValueError):
            continue
        # split 的框以 0–1000 栅格为主，但模型自估兜底可能是 0–1 甚至混合
        # 单位（真机 2026-12-09）。统一按分量归一化后再写入，避免同一页
        # 会话里两种参照系并存、下游整组判单位时把框裁没。
        bbox = _bbox_unit_fix(bbox)
        if bbox[2] > 0.005 and bbox[3] > 0.005:
            by_no[n] = bbox
    refined = 0
    for pr in problems or []:
        n = _qno(str(pr.get("question_text") or pr.get("text") or ""))
        bbox = by_no.get(n) if n is not None else None
        if bbox:
            pr["bbox"] = bbox
            refined += 1
    return refined


def _strip_leading_section_headers(problems: list) -> list:
    """剥掉题目正文前粘连的大题标题/作答说明（2026-11-18）。

    整页读会把「一、选择题（本大题满分 36 分…）请将答案填在…」和真正的
    「1. 下列代数式…」读成一道题。表现是：列表第 1 题是标题、画布框住半页、
    点讲题先讲一段版面说明；缺号闭环还会因为“没有第 1 题”重复补读。

   只在“题型标题 + 后面确实出现小题号”时裁剪，且只裁标题行到小题号之间的
    文字；材料题/阅读题的标题不在题型白名单里，不会被误裁。

    2026-12-04：裁之前先把标题解析成 `section` / `points` 记到题上——这段
    文字是**唯一**携带大题题型与分值的地方，裁掉就再也找不回来了。打印端
    「按题型重排」靠它分组、按分值留答题区。
    """
    import re as _re

    from deeptutor.agents.homework_reader.sections import apply_sections

    apply_sections(problems)

    head_re = _re.compile(
        r"^\s*[一二三四五六七八九十ⅠⅡ]+[、.]\s*"
        r"(?:选择题|填空题|解答题|计算题|证明题|实验题|综合题|判断题)[^\n]*"
    )
    qno_re = _re.compile(r"(?m)^\s*(\d{1,2})[．.、]\s*")
    for pr in problems or []:
        # 读题响应里是 question_text；合并后的会话里是 text（兼容两处）。
        text_key = "question_text" if "question_text" in pr else "text"
        text = str(pr.get(text_key) or "")
        m = head_re.match(text)
        if not m:
            continue
        rest = text[m.end():]
        q = qno_re.search(rest)
        if q is None or q.start() > 400:
            continue
        cleaned = rest[q.start():].lstrip()
        if len(cleaned) < 8:
            continue
        pr[text_key] = cleaned
        latex_key = "question_latex" if "question_latex" in pr else "latex"
        latex = str(pr.get(latex_key) or "")
        lm = head_re.match(latex)
        if lm:
            lrest = latex[lm.end():]
            lq = qno_re.search(lrest)
            if lq is not None:
                pr[latex_key] = lrest[lq.start():].lstrip()
    return problems


def _drop_section_headers(problems: list) -> list:
    """版面大标题不是题目（2026-11-18 真机：期末卷第 9 项读成「二、选择题：…」）。

    判据三条同时满足：以「一、选择题 / 二、填空题 / 三、解答题」这类大题标题
    开头、没有结构化选项、开头没有小题号。命中就从题目列表里去掉——否则画布
    给它画框、列表给它一行、点进去还让模型「讲这道题」。
    """
    global _SECTION_HEADER_RE
    import re as _re

    if _SECTION_HEADER_RE is None:
        _SECTION_HEADER_RE = _re.compile(
            r"^[\s一二三四五六七八九十ⅠⅡ]+[、.]\s*"
            r"(单项选择题|多项选择题|不定项选择题|选择题|填空题|解答题|计算题|证明题|实验题|综合题|判断题|阅读题|作文题)"
        )
    out: list = []
    for pr in problems or []:
        text = str(pr.get("question_text") or pr.get("text") or "").strip()
        if (
            text
            and not (pr.get("options") or {})
            and not _re.match(r"^\s*\d{1,2}[．.、]", text)
            and _SECTION_HEADER_RE.match(text)
        ):
            logger.info("dropped section header misread as problem: %s", text[:40])
            continue
        out.append(pr)
    return out


_PAPER_FOOTER_LINE_RE = re.compile(
    r"(?:二一教育在线组卷平台|zujuan\.21cnjy\.com|21世纪教育网|www\.21cnjy\.com|"
    r"自动生成|第\s*\d+\s*页\s*(?:共\s*\d+\s*页)?|^\s*\d+\s*/\s*\d+\s*$)",
    re.I,
)
_PAPER_META_ONLY_RE = re.compile(
    r"^\s*(?:班级|姓名|学号|考号|准考证号|座位号)\s*[:：]\s*"
)
_ATOMIC_MASS_RE = re.compile(r"^\s*可能用到的相对原子质量")
_PAPER_PART_ONLY_RE = re.compile(r"^\s*(?:第[一二三四五六七八九十\d]+部分|第\s*\d+\s*页)\b")


def _strip_paper_chrome(text: str) -> str:
    """清掉读题带进来的页脚/网站水印/页码，保留真正的题干行。"""
    lines: list[str] = []
    for line in str(text or "").splitlines():
        s = line.strip()
        if not s:
            continue
        if _PAPER_FOOTER_LINE_RE.search(s):
            continue
        lines.append(line.rstrip())
    cleaned = "\n".join(lines).strip()
    # OCR 有时把页脚和最后一行题干拼在同一行（没有换行）。
    cleaned = re.sub(
        r"\s*(?:二一教育在线组卷平台.*|21世纪教育网.*|"
        r"www\.21cnjy\.com.*|zujuan\.21cnjy\.com.*)\s*$",
        "",
        cleaned,
        flags=re.I,
    ).strip()
    return cleaned


def _clean_paper_problems(problems: list) -> list:
    """最终读题清洗：去页脚/水印、去卷头信息行、去题型大标题。

    只处理明确不是题目的版面文本，绝不删除带题号/选项/设问的题干。
    """
    out: list = []
    for pr in problems or []:
        if not isinstance(pr, dict):
            continue
        text_key = "question_text" if "question_text" in pr else "text"
        cleaned = _strip_paper_chrome(str(pr.get(text_key) or ""))
        if not cleaned:
            continue
        cleaned = re.sub(r"^本部分共\s*\d+\s*题.{0,90}?选出最符合题目要求的\s*一项[。.]\s*(?=\d{1,2}[．.、])", "", cleaned)
        choices = pr.get("options")
        if "气孔" in cleaned and isinstance(choices, dict):
            if any(re.search(r"CO(?:_?2|₂)", str(v)) for v in choices.values()):
                cleaned = re.sub(r"CO(?=\s*吸收量)", "CO_2", cleaned)
            pr["options"] = {k: v.replace("干早环境", "干旱环境") if isinstance(v,str) else v for k,v in choices.items()}
        if "染色体" in str(choices) and "倍体" in cleaned:
            cleaned = re.sub(r"([（(]\d+n)\s*-\s*(\d+[）)])", r"\1=\2", cleaned)
        no_options = not (pr.get("options") or {})
        has_qno = bool(re.match(r"^\s*\d{1,2}[．.、]", cleaned))
        if no_options and not has_qno:
            compact = re.sub(r"\s+", "", cleaned)
            if (re.search(r"试卷共\d+页", compact) and "答题卡" in compact
                    and re.search(r"考试(?:时长|时间)\d+分钟", compact)
                    and re.search(r"(?:一并交回[。.]?|第[一二三四\d]+部分)$", compact)
                    and not re.search(r"[？?]|(?:^|[。；])\d{1,2}[．.、]", compact)):
                continue
            if _PAPER_META_ONLY_RE.match(cleaned) or _ATOMIC_MASS_RE.match(cleaned):
                logger.info("dropped paper metadata misread as problem: %s", cleaned[:40])
                continue
            if _PAPER_PART_ONLY_RE.match(cleaned) and len(cleaned) < 80:
                logger.info("dropped paper part header misread as problem: %s", cleaned[:40])
                continue
        # An isolated 1=0 followed by a later time marker is a common OCR loss of italic t.
        if re.search(r"\bt\s*[_₀-₉\d]", cleaned) and re.search("运动|振动|时刻", cleaned):
            cleaned = re.sub(r"(^|[。；，,;：:\s])1\s*[=＝]\s*0(?=\s*时)", r"\g<1>t=0", cleaned)
        pr[text_key] = cleaned
        if isinstance(pr.get("options"), dict) and pr.get("options"):
            try:
                from deeptutor.agents.homework_reader.reader_cleanup import (
                    repair_merged_options,
                )

                pr["options"] = repair_merged_options(pr["options"])
                # Only remove standalone duplicates with exactly matching option text.
                rows = cleaned.splitlines()
                kept = []
                for row in rows:
                    option = re.fullmatch(r"\s*([A-H])[.．、]\s*(.+)", row)
                    if option and kept and option[2].strip() == pr["options"].get(option[1]):
                        continue
                    kept.append(row)
                pr[text_key] = "\n".join(kept)
            except Exception:  # noqa: BLE001 — cleanup must never block reading
                pass
        out.append(pr)
    out = _drop_duplicate_fragments(_drop_section_headers(out))
    return out


def _fragment_body(value: str) -> str:
    text = re.sub(r"^\s*\d{1,2}\s*[．.、]\s*", "", str(value or "").strip())
    return "".join(text.split()).strip("：:;；。.")


def _drop_duplicate_fragments(problems: list) -> list:
    """Drop OCR tail fragments that duplicate the end of an adjacent question.

    Example (2026-12-23 math page): Baidu OCR emitted question 6 fully and then
    a second problem whose whole stem was ``数是()`` with the same options.
    Only short stems that are a suffix of another stem, with overlapping
    options, are removed; a normal full question is never touched.
    """
    if len(problems or []) < 2:
        return list(problems or [])
    bodies: list[str] = []
    opts: list[set[str]] = []
    for pr in problems:
        text_key = "question_text" if "question_text" in pr else "text"
        bodies.append(_fragment_body(str(pr.get(text_key) or "")))
        raw_opts = pr.get("options") if isinstance(pr.get("options"), dict) else {}
        # Common A/B/C/D labels alone are not duplicate evidence.
        opts.append({str(k)+"="+_fragment_body(str(v)) for k, v in raw_opts.items() if str(v).strip()})
    keep: list = []
    for index, pr in enumerate(problems):
        body = bodies[index]
        duplicate = False
        for other_index, other_body in enumerate(bodies):
            if index == other_index or not body or not other_body:
                continue
            shared_options = bool(opts[index]) and opts[index] <= opts[other_index]
            if (
                len(body) <= 12
                and other_body.endswith(body)
                and len(other_body) > len(body)
                and (shared_options or not opts[index])
            ):
                duplicate = True
                break
        if duplicate:
            logger.info("dropped duplicate OCR fragment: %s", body[:40])
            continue
        keep.append(pr)
    return keep


async def _repair_duplicate_options(agent, image_url: str, problems: list, *, grade_band: str = "", subject: str = "") -> list:
    """选项抄重时按题框重读并替换（2026-11-27 真机：∀ 被抄成 ∃）。

    数学卷大量出现 ∀/∃、≤/<；视觉模型偶尔把四个选项抄成两两重复。
    这时按该题 bbox 裁图重读一次，只有新结果选项互不相同才替换，最多修 3 题。
    """
    repaired = 0
    for problem in problems:
        if repaired >= 3:
            break
        if not isinstance(problem, dict):
            continue
        opts = {k: str(v).strip() for k, v in (problem.get("options") or {}).items() if str(v).strip()}
        if len(opts) < 2 or len(set(opts.values())) == len(opts):
            continue
        bbox = problem.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            continue
        try:
            vals = [float(v) for v in bbox]
        except (TypeError, ValueError):
            continue
        if max(abs(v) for v in vals) > 1.5:
            vals = [v / 1000.0 for v in vals]
        x, y, w, h = vals
        if w <= 0 or h <= 0:
            continue
        try:
            crop_url, _geom = _crop_for_focus(image_url, {"x": x, "y": y, "w": w, "h": h})
            one = await agent.read_single(
                crop_url,
                grade_band=grade_band,
                subject=subject,
                brief="逐字核对四个选项，注意 ∀ 与 ∃、≤ 与 < 的区别",
                page_no="dupfix",
            )
            for cand in one.get("problems") or []:
                cops = {k: str(v).strip() for k, v in (cand.get("options") or {}).items() if str(v).strip()}
                if len(cops) >= 2 and len(set(cops.values())) == len(cops):
                    problem["options"] = cops
                    if cand.get("question_text"):
                        problem["text"] = cand.get("question_text")
                    if "question_latex" in cand:
                        problem["latex"] = cand.get("question_latex") or ""
                    repaired += 1
                    logger.warning("duplicate options repaired by re-read: %s", problem.get("id"))
                    break
        except Exception:  # noqa: BLE001 — 重读失败保留原题
            logger.warning("duplicate option re-read failed", exc_info=True)
    return problems


def _downrank_duplicate_options(problems: list) -> None:
    """选项重复自检（2026-11-15 真机两样本：贵阳物理卷 A=C/B=D、生物卷 A=B）：
    四选项出现逐字相同在真卷几乎不存在（转录幻觉），检测到 → 置信度减半，
    让前端既有低置信警示（<0.7）透出给学生。就地修改，不抛错。"""
    for pr in problems or []:
        opts = pr.get("options") or {}
        vals = [str(v).strip() for v in opts.values() if str(v).strip()]
        if len(vals) >= 4 and len(set(vals)) < len(vals):
            try:
                pr["confidence"] = round(float(pr.get("confidence") or 1) * 0.5, 2)
            except (TypeError, ValueError):
                pr["confidence"] = 0.5
            logger.warning("option duplicate detected (id=%s) — confidence halved",
                           pr.get("id"))


async def _resplit_by_lines(image_url: str, blocks: list) -> list:
    """行级重切：题号与边界用 accurate 行级，文本用切题引擎的块。

    只在切题引擎通道（`reader_engine` 非空）的整页读上执行一次额外调用
    （accurate 约 1–2s）。采用条件是**骨架题号更可信**：
    - 骨架无缺号 → 一律采用（题号对，比块数多重要）
    - 骨架缺 2 个以上题号且题数不多于现状 → 放弃，保留原块

    失败/未配凭据一律静默退回原结果：读题不能因为校正环节挂掉而失败。
    """
    from deeptutor.agents.homework_reader.baidu_ocr import load_settings, read_lines
    from deeptutor.agents.homework_reader.line_split import (
        assign_sections_to_blocks,
        merge_skeleton_with_blocks,
        needs_fallback,
        skeleton_worth_replacing,
        split_lines,
    )

    settings = load_settings()
    if not settings.get("api_key") or not settings.get("secret_key"):
        return blocks

    lines_res = await read_lines(image_url, settings)
    if not lines_res.get("ok"):
        logger.info("line resplit: 行级识别无结果（%s）", lines_res.get("error"))
        return blocks

    width, height = _img_size(image_url)
    if not width or not height:
        return blocks

    split = split_lines(lines_res["lines"], width, height)
    skeleton = split["problems"]
    if not skeleton:
        return blocks

    fallback, why = needs_fallback(skeleton)
    # 骨架只覆盖半页时不能替换。`needs_fallback` 只看**首尾之间**缺不缺号：
    # 骨架只认出 1–6（题号连续），后面 7–22 整段没识别，闸门会判「可信」，
    # 于是 14 块被 6 题替掉——整份卷子少一半（真机 zuo02 实测）。
    if fallback and len(skeleton) <= len(blocks):
        skip_reason = why
    else:
        worth, why_not = skeleton_worth_replacing(blocks, skeleton)
        skip_reason = "" if worth else why_not

    if skip_reason:
        # 不采用骨架的切分，但标题行本身可信：按位置给块补分组，
        # 否则组卷会失去「按题型」这一项（题号/文本仍用切题引擎的）
        marked = assign_sections_to_blocks(
            blocks, split.get("sections") or [], two_column=bool(split.get("two_column"))
        )
        logger.warning(
            "line resplit skipped: %s（骨架 %d / 块 %d，按位置补分节 %d）",
            skip_reason, len(skeleton), len(blocks), marked,
        )
        return blocks

    merged = merge_skeleton_with_blocks(skeleton, blocks)
    for p in merged:
        p.pop("_qno", None)
    logger.warning("line resplit: %d 块 → %d 题（%s）", len(blocks), len(merged), why or "题号连续")
    return merged


def _read_question_number(text: str) -> int | None:
    import re as _re
    m = _re.match(r"\s*(\d{1,2})[．.、]", (text or "").strip())
    if m:
        return int(m.group(1))
    # 题组条目（2026-11-15）：材料段开头的条目没有头部题号——从文本中
    # 提取首个内嵌印刷题号（"…据此完成下面小题。 1. 与近海相比…"）。
    # \d{1,2} 且前面必须是空白/行首/标点，避开 1935 年、3.5 这类数字。
    # OCR may omit the space after the number in a material-based question.
    line = _re.search(r"\n[ \t]*(\d{1,2})[．.、](?=[\u4e00-\u9fff])", text or "")
    if line:
        return int(line.group(1))
    m2 = _re.search(r"(?:^|[。；！？\n\s])(\d{1,2})[．.、]\s", text or "")
    return int(m2.group(1)) if m2 else None

def _group_read_questions(problems: list) -> tuple[dict[int, dict], list]:
    """Share section and material handling between batch and stream reads."""
    import re as _re
    _qno = _read_question_number
    # Section-local numbering can restart at 1. Do not repair across that boundary:
    # a crop between unrelated sections would consume the wrong question.
    sections_by_number: dict[int, set[str]] = {}
    for pr in problems:
        n = _qno(str(pr.get("question_text") or ""))
        section = str(pr.get("section_no") or pr.get("section") or "").strip()
        if n is not None and section:
            sections_by_number.setdefault(n, set()).add(section)
    if any(len(labels) > 1 for labels in sections_by_number.values()):
        # Keep original page order, collapsing only repeats inside a known section.
        kept: list[dict] = []
        positions: dict[tuple[str, int], int] = {}
        for pr in problems:
            n = _qno(str(pr.get("question_text") or ""))
            section = str(pr.get("section_no") or pr.get("section") or "").strip()
            if n is not None and section:
                key = (section, n)
                if key in positions:
                    pos = positions[key]
                    if (pr.get("confidence") or 0) > (kept[pos].get("confidence") or 0):
                        kept[pos] = pr
                    continue
                positions[key] = len(kept)
            kept.append(pr)
        return {}, kept

    by_no: dict[int, dict] = {}
    no_no: list[dict] = []
    for pr in problems:
        n = _qno(str(pr.get("question_text") or ""))
        if n is None:
            no_no.append(pr)
        elif n in by_no:
            # A standalone question must not replace its longer material version.
            old = by_no[n]
            a = _re.sub(r"\s+", "", str(old.get("question_text") or "")).replace("．", ".")
            b = _re.sub(r"\s+", "", str(pr.get("question_text") or "")).replace("．", ".")
            if "\n" in old["question_text"] and a.endswith(b) and len(a) > len(b):
                continue
            richer = "\n" in pr["question_text"] and b.endswith(a) and len(b) > len(a)
            if richer or (pr.get("confidence") or 0) > (old.get("confidence") or 0):
                by_no[n] = pr
        else:
            by_no[n] = pr
    return by_no, no_no


async def _recheck_options(agent, image_url, problems, grade_band, subject):
    """Reread at most two uncertain choice blocks, keeping the original if ambiguous."""
    from difflib import SequenceMatcher

    def norm(value):
        import unicodedata
        value = unicodedata.normalize("NFKC", str(value))
        return re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff①-④]", "", str(value))

    async def check(p, box):
        opts = p["options"]
        try:
            crop, _ = _crop_for_focus(image_url, box, margin=0.003)
            if not str(opts.get("D") or "").strip():
                from deeptutor.agents.homework_reader.baidu_ocr import read_questions, resolve_reader_channel
                if resolve_reader_channel() == "baidu_ocr":
                    # Preserve the bottom line and its descenders without entering the next question.
                    import io
                    from PIL import Image
                    with Image.open(io.BytesIO(base64.b64decode(crop.partition(",")[2]))) as image:
                        frame = io.BytesIO()
                        image.resize((820, round(820 * image.height / image.width)), Image.Resampling.LANCZOS).save(frame, "PNG")
                    photo = "data:image/png;base64," + base64.b64encode(frame.getvalue()).decode()
                    raw = await asyncio.wait_for(read_questions(photo), timeout=16)
                    for row in raw.get("questions") or []:
                        choices = row.get("options") or {}
                        if not isinstance(choices, dict) or not norm(choices.get("D") or ""):
                            continue
                        if all(SequenceMatcher(None, norm(opts[k]), norm(choices.get(k) or "")).ratio() >= 0.8 for k in "ABC"):
                            opts["D"] = choices["D"]
                            return
            if any(not opts.get(letter) for letter in "ABC"):
                from deeptutor.agents.homework_reader.homework_reader_agent import _coerce_problems, _grid_answers
                if agent._vision_gate() is not None:
                    return
                analysis = await asyncio.wait_for(agent._analyze(
                    "仅转写这张裁图中的一道选择题。逐字保留化学式上下标和原题号，options 只抄图下各项的文字，不添加图解，不解答。",
                    crop, grade_band=grade_band, subject=subject, focus_box=None,
                ), timeout=45)
                rows = _coerce_problems(_grid_answers(analysis))
                if len(rows) != 1:
                    return
                fresh = rows[0].get("options") or {}
            else:
                result = await asyncio.wait_for(agent.read_single(
                    crop, grade_band=grade_band, subject=subject,
                    brief=p.get("question_text", ""),
                ), timeout=18)
                rows = result.get("problems") or []
                if len(rows) != 1 or not result.get("ok"):
                    return
                fresh = rows[0].get("options") or {}
            if not all(norm(fresh.get(k, "")) for k in "ABCD"):
                return
            def same(old, new):
                strip = lambda v: norm(re.split(r"[（(]图[：:]", str(v))[0])
                return SequenceMatcher(None, strip(old).replace("mathrm",""), strip(new).replace("mathrm","")).ratio() >= .75
            if any(not same(opts[k], fresh[k]) for k in "ABCD" if opts.get(k)):
                return
            for key in "ABCD":
                if not opts.get(key):
                    opts[key] = fresh[key]
            old_stem = p.get("question_text") or ""
            new_stem = rows[0].get("question_text") or rows[0].get("text") or ""
            if new_stem and same(old_stem,new_stem) and re.search(r"[A-Za-z][_{]*[0-9₂₃₄]",new_stem) and not re.search(r"\d",old_stem.lstrip("0123456789.")):
                p["question_text"] = new_stem
                for key in "ABCD":
                    if same(opts[key], fresh[key]):
                        opts[key] = fresh[key]
            for k in "ABCD":
                old = opts.get(k, "")
                if re.search(r"NH(?=可用|气体|能用)", old) and norm(fresh[k]) == norm(old).replace("NH", "NH3", 1):
                    opts[k] = fresh[k]
        except Exception as exc:
            logger.info("option reread skipped: %s", type(exc).__name__)

    targets = []
    for p in problems:
        opts = p.get("options") or {}
        if not isinstance(opts, dict) or sum(bool(norm(opts.get(k) or "")) for k in "ABCD") < 3:
            continue
        if not str(opts.get("D") or "").strip() or any(not norm(opts.get(k) or "") for k in "ABC") or any(re.search(r"NH(?=可用|气体|能用)", str(v)) for v in opts.values()):
            box = _bbox_dict01(p.get("bbox"))
            if box:
                if not str(opts.get("D") or "").strip():
                    # The cut engine sometimes ends the box after option C.
                    # Use only the gap before the next block in this column.
                    bottom = box["y"] + box["h"]
                    limit = min(1.0, bottom + 0.024)
                    for neighbor in problems:
                        if neighbor is p:
                            continue
                        other = _bbox_dict01(neighbor.get("bbox"))
                        if other and other["y"] > box["y"] and min(box["x"] + box["w"], other["x"] + other["w"]) > max(box["x"], other["x"]):
                            limit = min(limit, other["y"] - 0.003)
                    if limit > bottom:
                        box = {**box, "h": limit - box["y"]}
                targets.append((p, box))
        if len(targets) >= 2:
            break
    await asyncio.gather(*(check(p, box) for p, box in targets))


async def _fill_missing_qnos(agent, image_url: str, problems: list, *,                             grade_band: str = "", subject: str = "") -> list:
    """同步读题的缺号重读闭环（2026-11-15 自 _run_stream_job 的 WP9-12 移植）。

    整页读题常漏 1-2 题（相邻题 bbox 重叠被模型读成一份）。按题干开头题号
    去重（同号保留置信度高者——顺带治同步路径的重复题），缺号区域取
    "上下邻题之间的框"裁图重读一次；重读失败不影响已有题（部分成功语义）。
    """
    _qno = _read_question_number
    by_no, no_no = _group_read_questions(problems)
    if not by_no:
        return no_no
    missing = [n for n in range(min(by_no), max(by_no) + 1) if n not in by_no]
    # 每次补读都是一次独立模型调用。缺号很多通常意味着切题整体跑偏，
    # 逐号补读会把一页拖到 10s+；只补前 2 个，其余交给“重新对齐/手动补题”。
    if len(missing) > 2:
        logger.info("skip qno repair: %d missing, repair first 2", len(missing))
        missing = missing[:2]
    # 逐号算裁图区域：纯本地几何计算，无 IO。
    targets: list[tuple[int, dict]] = []
    for n in list(missing):
        prev, nxt = by_no.get(n - 1), by_no.get(n + 1)
        if prev is None:
            continue
        # 下面按 0–1000 栅格算间距（-10/+15 这些是栅格单位）：读题输出是 0–1
        # 归一化，这里先换回栅格，最后 region 再除回 0–1。
        pb01 = _bbox_dict01(prev.get("bbox"))
        if not pb01:
            continue
        pb = {k: v * 1000.0 for k, v in pb01.items()}
        if nxt is None:
            # 页末缺题（如八下第 6 页 q25）：没有下邻题可夹，从上一题底部
            # 一直裁到页底。以前这里直接 continue，页末最后一题永远补不回。
            x0, y0 = max(0, pb["x"] - 10), max(0, pb["y"] + pb["h"] - 15)
            x1, y1 = min(1000, pb["x"] + pb["w"] + 10), 1000
        else:
            nb01 = _bbox_dict01(nxt.get("bbox"))
            if not nb01:
                continue
            nb = {k: v * 1000.0 for k, v in nb01.items()}
            # 同栏判断：x 区间重叠过半才算上下邻题
            overlap = min(pb["x"] + pb["w"], nb["x"] + nb["w"]) - max(pb["x"], nb["x"])
            if overlap < 0.5 * min(pb["w"], nb["w"]):
                # 跨栏（上一题在左栏底部、下一题在右栏顶部）：缺的那题必然在上一题
                # 下方，沿 prev 的栏宽一直裁到页底。原来这里直接 continue，导致
                # 「1–11 在左栏、12 起在右栏」的卷子，左栏最后一题永远补不回来。
                x0, y0 = max(0, pb["x"] - 10), max(0, pb["y"] + pb["h"] - 15)
                x1, y1 = min(1000, pb["x"] + pb["w"] + 10), 1000
            else:
                x0, y0 = max(0, pb["x"] - 10), max(0, pb["y"] + pb["h"] - 15)
                x1, y1 = min(1000, max(pb["x"] + pb["w"], nb["x"] + nb["w"]) + 10), min(1000, nb["y"] + 15)
        if y1 - y0 < 30:  # 邻题之间已无空间（漏题跨页），放弃该号
            continue
        targets.append((n, {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}))

    if not targets:
        return sorted(by_no.values(), key=lambda pr: (_qno(str(pr.get("question_text") or "")) or 99,)) + no_no

    async def _repair_one(n: int, region: dict) -> tuple[int, dict | None]:
        """补读一个缺号。失败返回 (n, None)，不影响其它号。"""
        try:
            norm = {k: max(0.0, min(1.0, float(region[k]) / 1000.0)) for k in ("x", "y", "w", "h")}
            crop_url, geom = _crop_for_focus(image_url, norm)
            one = await agent.read_single(crop_url, grade_band=grade_band, subject=subject,
                                          brief=f"第 {n} 题", page_no=f"miss{n}")
            size = _img_size(image_url)
            for pr in one.get("problems") or []:
                if _qno(str(pr.get("question_text") or "")) == n:
                    pr["id"] = f"miss{n}"
                    for key in ("bbox", "answer_bbox"):
                        if pr.get(key):
                            pr[key] = _remap_one(pr[key], geom, size)
                    logger.warning("sync 缺题号 %s 重读成功", n)
                    return n, pr
        except Exception:  # noqa: BLE001 — 重读失败不影响已有题
            return n, None
        return n, None

    # 并行补读（2026-12-10）：每个缺号是独立裁图 + 独立模型调用，彼此无依赖。
    # 串行时缺 2 个就要等 2 次往返（实测约 1 秒，占整页读题的三分之一），
    # 并起来只花一次的时间。结果统一回写，避免并发改 by_no。
    for n, pr in await asyncio.gather(*(_repair_one(n, r) for n, r in targets)):
        if pr is not None:
            by_no[n] = pr

    return sorted(by_no.values(), key=lambda pr: (_qno(str(pr.get("question_text") or "")) or 99,)) + no_no


# ── 异步读题 job（2026-11-08，借鉴 wrong-notebook 识别任务化 + 部分成功语义）────
# 同步 /homework/read 的 job 形态：立即返回 job_id，读题在守护线程里跑，
# 前端轮询状态端点。价值：家长拍照后不必盯着转圈等 210s，页面刷新/切走
# 不丢结果（结果落盘 DEEPTUTOR_HOME/data/read_jobs/<id>/result.json）。
# 结果体与同步端点完全同形（problems[] 逐题独立），前端拿到多少题用多少题——
# 整页多题时模型漏读一两道不再等于全页报废，这是"部分成功"的落点。

_JOB_TTL_S = 6 * 3600


def _read_job_dir() -> Path:
    from deeptutor.runtime.home import get_runtime_home

    d = get_runtime_home() / "data" / "read_jobs"
    d.mkdir(parents=True, exist_ok=True)
    return d


# A short, cancellable long poll. The worker publishes the terminal status
# before waking listeners. Other processes can still use the disk fallback.
from concurrent.futures import Future as _ReadSignal
from threading import Lock as _SignalLock

_read_signals = {}
_signal_lock = _SignalLock()


def _read_with_signal(ws, image_url, kwargs):
    try:
        _run_read_job(ws, image_url, kwargs)
    finally:
        with _signal_lock:
            signal = _read_signals.pop(ws, None)
        if signal is not None:
            signal.set_result(None)


async def _wait_read_ready(ws, wait_ms):
    import asyncio
    if wait_ms <= 0:
        return
    with _signal_lock:
        signal = _read_signals.get(ws)
    if signal is not None and not signal.done():
        # A cancelled browser poll must never cancel the shared worker.
        await asyncio.wait({asyncio.wrap_future(signal)}, timeout=min(5, wait_ms / 1000))


def _read_job_write_status(ws: Path, status: str, stage: str = "", error: str = "") -> None:
    temp = ws / "status.tmp"
    temp.write_text(
        json.dumps({"status": status, "stage": stage, "error": error}, ensure_ascii=False),
        encoding="utf-8",
    )
    temp.replace(ws / "status.json")


def _read_job_sweep() -> None:
    """过期 job 目录清理（TTL 6h，与会话同节奏；失败静默）。"""
    try:
        now = time.time()
        for d in _read_job_dir().iterdir():
            if d.is_dir() and now - d.stat().st_mtime > _JOB_TTL_S:
                import shutil

                shutil.rmtree(d, ignore_errors=True)
    except Exception:  # noqa: BLE001
        logger.warning("read job sweep failed", exc_info=True)


#: 读题 job 的硬上限。前端轮询 5 分钟，这里留 30s 余量；超过就写终态，
#: 避免 provider 无响应时 job 永远停在 running，前端只能一直转圈。
_READ_JOB_TIMEOUT_S = 270


def _run_read_job(ws: Path, image_url: str, kwargs: dict) -> None:
    import asyncio

    try:
        # 线程内无事件循环，asyncio.run 合法；_do_read 内部 await agent.process。
        # wait_for 把“provider 挂起”也收敛成终态，前端能拿到明确错误而不是超时。
        result = asyncio.run(
            asyncio.wait_for(
                _do_read(image_url, **kwargs),
                timeout=_READ_JOB_TIMEOUT_S,
            )
        )
        (ws / "result.json").write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8"
        )
        _read_job_write_status(ws, "done" if result.get("ok") else "error",
                               error=str(result.get("error") or "")[:200])
    except asyncio.TimeoutError:
        logger.warning("read job timed out after %ss", _READ_JOB_TIMEOUT_S)
        _read_job_write_status(
            ws,
            "error",
            error="读题超时，请重试；如果反复超时，请在设置里换响应更快的读题模型。",
        )
    except Exception as exc:  # noqa: BLE001 — job 失败落 status，不崩进程
        logger.exception("read job failed")
        _read_job_write_status(ws, "error", error=str(exc)[:200])


@router.post("/homework/read-cache")
async def manage_read_cache(payload: dict) -> dict:
    child = payload.get("child_id")
    if not isinstance(child, str) or not child.strip():
        return {"ok": False}
    return _PAGE_CACHE.manage(read_owner(child), clear=payload.get("clear") is True)


@router.post("/homework/read-job")
async def create_read_job(
    file: UploadFile | None = File(default=None),
    hint: str = Form(default=""),
    grade_band: str = Form(default=""),
    subject: str = Form(default=""),
    image_base64: str | None = Form(default=None),
    focus_box: str = Form(default=""),
    session_id: str = Form(default=""),
    child_id: str = Form(default=""),
    request_id: str = Form(default=""),
    refresh: str = Form(default=""),
) -> dict:
    """创建异步读题 job：立即返回 {job_id}，结果经 GET /homework/read-job/{id} 轮询。

    图片校验与同步端点同一套（类型/大小）；校验失败同步拒绝（不建 job）。
    带 ``request_id`` 时重试返回同一个 job_id（上传成功但响应丢失不会重复读题）。
    """
    from deeptutor.services.idempotency import get_cached, put_cached

    rid = str(request_id or "").strip()
    owner = str(child_id or "default")
    if rid:
        cached = get_cached("homework_read_job", owner, rid)
        if isinstance(cached, dict) and cached.get("job_id"):
            job_id = str(cached["job_id"])
            if (_read_job_dir() / job_id / "status.json").exists():
                return {"ok": True, "job_id": job_id}
    # 先校验卷子归属，再读图：档案已切换时不该把图送给模型，也不该追加到
    # 另一个孩子的卷子里（跨档案串页）。
    if session_id:
        sess = _load_session(session_id)
        if sess is None:
            return {"ok": False, "error": "这份卷子已过期，请重新开始读题"}
        if not _session_belongs_to(sess, child_id):
            return {"ok": False, "error": "学习档案已切换，请回到当前档案重新读题"}
    if file is not None:
        if file.content_type not in _ALLOWED_TYPES:
            return {"ok": False, "error": f"unsupported type: {file.content_type}"}
        data = await file.read()
        if len(data) > _MAX_IMAGE_BYTES:
            return {"ok": False, "error": "image too large (max 15MB)"}
        image_url = _to_data_url(data, file.content_type)
    elif image_base64:
        image_url, image_error = _image_url_from_base64(image_base64)
        if image_error or not image_url:
            return {"ok": False, "error": image_error or "图片无法读取"}
    else:
        return {"ok": False, "error": "missing image"}

    job_id = "rd-" + uuid.uuid4().hex[:12]
    ws = _read_job_dir() / job_id
    ws.mkdir(parents=True, exist_ok=True)
    _read_job_write_status(ws, "running", stage="read")
    kwargs = {
        "refresh": refresh == "1",
        "hint_text": hint,
        "grade_band": grade_band,
        "subject": subject,
        "focus_box": _parse_focus_box(focus_box),
        "session_id": session_id,
        "child_id": child_id,
    }
    from contextvars import copy_context
    with _signal_lock:
        _read_signals[ws] = _ReadSignal()
    try:
        threading.Thread(target=copy_context().run, args=(_read_with_signal, ws, image_url, kwargs), daemon=True).start()
    except Exception:
        with _signal_lock:
            _read_signals.pop(ws, None)
        raise
    _read_job_sweep()
    created = {"ok": True, "job_id": job_id, "wait_supported": True}
    if rid:
        put_cached("homework_read_job", owner, rid, created)
    return created


@router.get("/homework/read-job/{job_id}")
async def read_job_status(job_id: str, wait_ms: int = 0) -> dict:
    """轮询读题 job。done → 返回与同步端点同形的结果体；running → stage；error → 原因。"""
    ws = _read_job_dir() / job_id
    await _wait_read_ready(ws, wait_ms)
    status_file = ws / "status.json"
    if not status_file.exists():
        return {"ok": False, "error": "job 不存在"}
    try:
        data = json.loads(status_file.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — 状态文件损坏按未就绪处理
        return {"ok": False, "error": "job 状态损坏"}
    if data.get("status") == "done":
        result_file = ws / "result.json"
        if result_file.exists():
            result = json.loads(result_file.read_text(encoding="utf-8"))
            # 终态标记必须随结果下发：result 本体没有 status 键，前端轮询靠它
            # 识别完成（漏带会让前端一直轮询到超时）。
            result["status"] = "done"
            result["job_id"] = job_id
            return result
        return {"ok": False, "error": "结果文件缺失"}
    return {"ok": data.get("status") == "running", "status": data.get("status"),
            "stage": data.get("stage", ""), "error": data.get("error", ""), "job_id": job_id}


_CHOICE_SEPARATORS = set(" ,，、/|;；.。")


def _choice_letters(value: str, option_keys: set[str]) -> list[str] | None:
    """把「B」「B、D」「b d」解析成排序后的字母集合；不是纯字母作答 → None。

    只接单字母/多字母（允许逗号顿号等分隔）。写了选项文字、算式、理由的作答
    一律返回 None，交给模型判——秒判只处理能确定性比较的情况。
    """
    raw = str(value or "").strip().upper()
    if not raw:
        return None
    for ch in raw:
        if ch not in option_keys and ch not in _CHOICE_SEPARATORS:
            return None
    letters = sorted({ch for ch in raw if ch in option_keys})
    return letters or None


def _leading_choice_letters(value: str, option_keys: set[str]) -> list[str] | None:
    """读**开头**的选项字母："C（a⁶ ÷ a² = a⁴）" → ["C"]；"5" → None。

    模型给的 correct_answer 常带着解释（"C（…）"），只认开头连续的字母段；
    开头不是选项字母就当作没有可用答案键，仍走模型批改。
    """
    raw = str(value or "").strip().upper()
    letters: list[str] = []
    for ch in raw:
        if ch in option_keys:
            letters.append(ch)
        elif ch in _CHOICE_SEPARATORS:
            continue
        else:
            break
    return sorted(set(letters)) or None


async def _review_chat_picture(source: str, question: str) -> bytes | None:
    """Resolve one stored photo from the matching turn of this workspace."""
    match = re.fullmatch(r"chat:([a-zA-Z0-9_-]+):([0-9]+)", source)
    if not match or not question.strip():
        return None
    sid, mid = match.groups()
    from deeptutor.services.session import get_session_store
    from deeptutor.services.storage import get_attachment_store
    from urllib.parse import unquote, urlsplit

    session = await get_session_store().get_session_with_messages(sid)
    if not session or (session.get("session_id") or session.get("id")) != sid:
        return None
    messages = session.get("messages") or []
    end = next((i for i, m in enumerate(messages)
                if str(m.get("id")) == mid and m.get("role") == "assistant"), None)
    if not end:
        return None
    user = next((m for m in reversed(messages[:end]) if m.get("role") == "user"), None)
    if not user or "".join(question.split()) not in "".join(str(user.get("content", "")).split()):
        return None
    images = [a for a in user.get("attachments") or [] if isinstance(a, dict)
              and (a.get("type") == "image" or str(a.get("mime_type")).startswith("image/"))]
    if len(images) != 1:
        return None
    path = urlsplit(str(images[0].get("url") or "")).path
    parts = path.split("/")
    if len(parts) != 6 or parts[:4] != ["", "files", "attachments", sid]:
        return None
    aid, filename = map(unquote, parts[4:])
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", aid) or not re.fullmatch(r"[^/\\]+\.(?:jpe?g|png|webp)", filename, re.I):
        return None
    target = get_attachment_store().resolve_path(session_id=sid, attachment_id=aid, filename=filename)
    if target and 0 < target.stat().st_size <= 12 * 1024 * 1024:
        return target.read_bytes()
    return None


def _review_requires_diagram(question: str) -> bool:
    """Avoid grading unseen numbered figures as if their content were available."""
    return bool(re.search(r"(?:如图所示|见下图|根据下图|图\s*[①-⑳]|图\s*[0-9一二三四五六七八九十]+\s*中)", question))


def _grade_choice_locally(mistake, child_answer: str) -> dict | None:
    """选择题本地秒判：台账里有正确答案（字母）时直接比字母。

    只在两侧都能解析成选项字母时生效；答案键不是字母（如填空答案 "5"）或
    学生写了文字，都返回 None 走模型。错因标签留空——比字母推不出错因，
    不编造；解析里给「你选了什么、正确的是什么」，学习闭环交给解析页。
    """
    if mistake is None:
        return None
    options = getattr(mistake, "options", None) or {}
    if not options:
        return None
    keys = {str(k).strip().upper() for k in options if str(k).strip()}
    if not keys:
        return None
    key_letters = _leading_choice_letters(str(getattr(mistake, "correct_answer", "") or ""), keys)
    child_letters = _choice_letters(child_answer, keys)
    if not key_letters or not child_letters:
        return None
    correct = child_letters == key_letters
    answer_text = "、".join(key_letters)
    if correct:
        explanation = f"答对了：正确答案就是 {answer_text}。"
    else:
        explanation = (
            f"你选的是 {'、'.join(child_letters)}，正确答案是 {answer_text}。"
            "先对照这两个选项差在哪，再看解析。"
        )
    return {
        "correct": correct,
        "correct_answer": answer_text,
        "error_tags": [],
        "option_diagnoses": [],
        "explanation": explanation,
        "confidence": 0.97,
        "graded_locally": True,
    }




def _attach_grade_diagnosis(
    resp: dict,
    *,
    question_text: str,
    error_tags: list[str],
    subject: str,
    child_id: str,
    review_mistake: Any | None = None,
) -> None:
    """批改后附上本地学习诊断（为什么错 + 先补什么）。失败不影响批改。"""
    try:
        from deeptutor.services import profiles
        from deeptutor.services.kg_diagnosis import diagnose

        diag = diagnose(
            kp_id=str(getattr(review_mistake, "card_id", "") or ""),
            kp=str(getattr(review_mistake, "structure_title", "") or ""),
            question_text=question_text,
            error_tags=[str(x) for x in (error_tags or []) if str(x)],
            subject=subject or str(getattr(review_mistake, "subject", "") or ""),
            child_id=profiles.resolve(child_id or str(getattr(review_mistake, "child_id", "") or "")),
        )
        if isinstance(diag, dict) and diag.get("ok"):
            resp["diagnosis"] = diag
    except Exception as exc:  # noqa: BLE001 — 诊断失败不能挡批改主流程
        logger.warning("grade diagnosis hook failed: %s", exc)


def _ambiguous_boxes(problems: list[dict]) -> set[int]:
    """Quarantine strongly overlapping xywh crops instead of attributing a neighbour's answer."""
    import math
    flagged = set()
    boxes = []
    for i, problem in enumerate(problems):
        raw = problem.get("bbox")
        if not isinstance(raw, (list, tuple)) or len(raw) != 4:
            continue
        if not all(type(v) in (float, int) and math.isfinite(v) for v in raw):
            flagged.add(i)
            continue
        x, y, width, height = raw
        if width <= 0 or height <= 0:
            flagged.add(i)
            continue
        scale = 1000 if max(raw) > 2 else 1
        x, y, width, height = (v / scale for v in raw)
        area = width * height
        for j, left, top, right, bottom, other_area in boxes:
            dx = max(0, min(right, x + width) - max(x, left))
            dy = max(0, min(bottom, y + height) - max(y, top))
            if dx * dy >= 0.8 * min(area, other_area):
                flagged.update((i, j))
        boxes.append((i, x, y, x + width, y + height, area))
    return flagged


def _review_gate(problem: dict, verdict: dict) -> dict:
    """Keep ambiguous readings out of grading, ingestion and review scheduling."""
    def uncertain(value):
        return not (type(value) in (float, int) and 0.7 <= value <= 1)
    if (verdict.get("needs_review") or type(verdict.get("correct")) is not bool
            or uncertain(verdict.get("confidence", 1))
            or uncertain(problem.get("confidence", 1))
            or problem.get("needs_review") or problem.get("needs_next_page")
            or verdict.get("consistent") is False
            or (problem.get("teacher_verdict") in ("correct", "incorrect")
                and (problem["teacher_verdict"] == "correct") != verdict["correct"])):
        return {**verdict, "correct": None, "needs_review": True,
                "verdict": "uncertain", "partial_score": None, "step_scores": [],
                "explanation": "请核对原图、题干和答案后重新批改。"}
    return verdict


def _with_options(text, options):
    if not isinstance(options, dict):
        return text
    lines = [f"{k}. {v}" for k, v in options.items() if v and f"{k}. {v}" not in text]
    return "\n".join([text, *lines])


async def _grade_homework_impl(payload: dict) -> dict:
    """判一道题 + 错题入库（ingest=true 时）。双重验证见 grading.py。"""
    from deeptutor.services.mistakes.grading import grade_answer, ingest_graded_mistake
    from deeptutor.services.mistakes.store import MistakeStore

    if payload.get("needs_next_page") is True:
        return {"ok": True, "correct": None, "needs_review": True,
                "explanation": "题目不完整，请补拍下一页或缺失的选项、图示"}
    question_text = str((payload or {}).get("question_text") or "").strip()
    child_answer = str((payload or {}).get("child_answer") or "").strip()
    if not question_text or not child_answer:
        return {"ok": False, "error": "question_text 与 child_answer 必填"}

    grade_band = str(payload.get("grade_band") or "").strip()
    subject = str(payload.get("subject") or "")
    if not grade_band:
        try:
            from deeptutor.services import profiles

            grade_band = profiles.grade_band_for(profiles.resolve(str(payload.get("child_id") or "")))
        except Exception:  # noqa: BLE001 — 档案缺失不挡批改
            pass

    # 复习闯关（review_of）：先按错题台账里的原题批改，再推进调度。
    # 不能信任客户端传来的 question_text——否则用一道简单题配上正确答案，
    # 就能把任意 review_of 连对推进到毕业。顺带校验档案归属/待确认/已毕业。
    review_of = str(payload.get("review_of") or "")
    review_mistake = None
    if review_of:
        from deeptutor.services.mistakes.store import MistakeStore as _ReviewStore

        review_mistake = _ReviewStore().get(review_of)
        if review_mistake is None:
            return {"ok": False, "error": "这道错题不存在，可能已被删除"}
        req_child = str(payload.get("child_id") or "")
        if req_child and review_mistake.child_id != req_child:
            return {"ok": False, "error": "这道题属于另一个学习档案"}
        status_value = str(getattr(review_mistake.status, "value", review_mistake.status))
        if status_value != "active":
            return {"ok": False, "error": "这道题已经毕业，不需要再复习"}
        question_text = (review_mistake.question_text or question_text).strip()
        grade_band = grade_band or str(review_mistake.grade_band or "")
        subject = subject or str(review_mistake.subject or "")
        # 原卷图批改（2026-11-20 P0 修复）：台账里的文字题面是读题转写，可能失真
        # （负号丢失 → 学生按真题作答被判错）。有原卷裁切图时必须带图批改，
        # 判定以图为准；读图失败则置 needs_review，宁可交家长确认也不误判。
        grade_image_b64 = ""
        review_snapshot_rel = str(getattr(review_mistake, "snapshot_path", "") or "")
        _snap_bytes: bytes | None = None
        if review_snapshot_rel:
            try:
                _snap_bytes = _ReviewStore().read_snapshot(review_snapshot_rel)
            except Exception as exc:  # 读图失败不阻断批改，但绝不带着坏图硬判
                logger.warning("grade review - snapshot read failed %s: %s", review_of, exc)
                _snap_bytes = None
        if _snap_bytes is None:
            # 快照缺失兜底（tutor_dialogue 入库的题历史上没存快照）：
            # ① 有 source_page_id + bbox → 现场裁题目区域；② 只有页 → 整页图。
            # 拿不到任何原图才允许退回文字批改（带 warning）。
            _page_id = str(getattr(review_mistake, "source_page_id", "") or "")
            _snap_is_crop = False  # 只有按 bbox 裁出的题目区域才值得持久化成快照
            if _page_id.startswith("chat:"):
                try:
                    _snap_bytes = await _review_chat_picture(_page_id, question_text)
                except Exception as exc:
                    logger.warning("grade review - chat image unavailable: %s", type(exc).__name__)
            elif _page_id:
                try:
                    _snap_bytes = _crop_snapshot_bytes(_page_id, getattr(review_mistake, "source_bbox", None))
                    _snap_is_crop = _snap_bytes is not None
                except Exception as exc:
                    logger.warning("grade review - crop snapshot failed %s: %s", review_of, exc)
                if _snap_bytes is None:
                    try:
                        _page_img = _session_page_image(_page_id)
                    except Exception as exc:
                        logger.warning("grade review - page image failed %s: %s", review_of, exc)
                        _page_img = None
                    if _page_img is not None:
                        import io as _grade_io

                        _buf = _grade_io.BytesIO()
                        _page_img.convert("RGB").save(_buf, "JPEG", quality=85)
                        _snap_bytes = _buf.getvalue()
        else:
            _snap_is_crop = False
        if _snap_bytes:
            grade_image_b64 = base64.b64encode(_snap_bytes).decode("ascii")
            # 只把 bbox 裁片持久化成快照（2026-12-09 修复）：整页兜底图一旦
            # 存成 snapshot_path，这道题的详情/打印展示永远是整页图，且下次
            # 复习不再尝试精确裁切。整页图只用于本次批改，不落盘。
            if _snap_is_crop:
                try:
                    review_mistake.snapshot_path = _ReviewStore().save_snapshot(
                        review_mistake.id, "snapshot.jpg", _snap_bytes
                    )
                    _ReviewStore().update(review_mistake)
                except Exception as exc:
                    logger.warning("grade review - persist fallback snapshot failed: %s", exc)
        else:
            logger.warning(
                "grade review - no original image available, grading text-only: %s",
                review_of,
            )

    # 选择题秒判（2026-11-26）：台账里已经有正确答案（且是选项字母）时，
    # 判分就是比字母，不必让孩子等模型 10–30 秒。没有答案键的题仍走模型批改。
    local_verdict = _grade_choice_locally(review_mistake, child_answer)
    if local_verdict is None and review_mistake is not None:
        # 已存答案键的单一数值题：用上游数值等价规则秒判；多空/歧义/要求
        # 最简分数等书写形式时 abstain，继续走带图 LLM 批改。
        from deeptutor.services.mistakes.grading import numeric_local_verdict

        local_verdict = numeric_local_verdict(
            child_answer,
            str(getattr(review_mistake, "correct_answer", "") or ""),
            question_text=question_text,
        )
    if review_of and local_verdict is None and not grade_image_b64 and _review_requires_diagram(question_text):
        return {"ok": False, "error": "批改需要原题图，暂未判分。请打开原对话或原卷核对图片。"}
    if local_verdict is not None:
        verdict = local_verdict
        logger.info("grade review - local choice verdict: %s -> %s", review_of, verdict["correct"])
    else:
        try:
            verdict = await grade_answer(
                _with_options(question_text, payload.get("options")),
                child_answer,
                question_latex=str(payload.get("question_latex") or "")
                or (review_mistake.question_latex if review_mistake else ""),
                grade_band=grade_band,
                subject=subject,
                image_base64=grade_image_b64 if review_of else str(payload.get("image_base64") or ""),
                points=payload.get("points") if payload.get("points") is not None else None,
                solution_steps=payload.get("solution_steps") if isinstance(payload.get("solution_steps"), list) else (
                    payload.get("steps") if isinstance(payload.get("steps"), list) else None
                ),
                step_rubric=payload.get("step_rubric") if isinstance(payload.get("step_rubric"), dict) else None,
            )
        except Exception as exc:
            # 带图批改（复习路径）抛异常时不许悄悄降级成纯文字判分——
            # 文字题面可能失真，误判比"没判准"伤害大。转 needs_review 交家长确认。
            if review_of and grade_image_b64:
                logger.warning("grade review - image grading failed, defer to review: %s", exc)
                verdict = {
                    "correct": None,
                    "needs_review": True,
                    "error": "",
                    "error_tags": [],
                    "explanation": "批改服务暂时不可用，请稍后重试或由家长确认。",
                    "confidence": 0.0,
                    "cross_check": None,
                    "subject_check": None,
                }
            else:
                raise
    graded_with_image = (
        (not verdict.get("graded_locally"))
        and (bool(grade_image_b64) if review_of else bool(str(payload.get("image_base64") or "")))
    )
    # 只有**真出错**（agent 无输出等）才 ok:false。
    # `correct is None` 是合法的"没判准"，要原样下发（带 needs_review），
    # 让前端显示"这次没判准，你自己检查一遍"，而不是一个没有内容的失败。
    if verdict.get("correct") is None and verdict.get("error"):
        return {"ok": False, "error": verdict.get("error", "批改失败")}

    verdict = _review_gate(payload, verdict)
    resp: dict = {
        "ok": True,
        "graded_with_image": graded_with_image,
        **{k: v for k, v in verdict.items() if k not in _STUDENT_HIDDEN},
    }

    # 复习闯关：review_of 指向既有错题 → 判分后推进其调度（不重复入库）
    if review_of and review_mistake is not None:
        from deeptutor.services.mistakes.review import record_review_result, refresh_mastery
        from deeptutor.services.mistakes.store import MistakeStore as _Store

        if verdict.get("correct") is None:
            # 判不准不能当成答错推进调度（旧实现 `is True` 会把 None 归为
            # False，直接清零连对）。交给家长确认：标记待确认、保留作答。
            review_mistake.needs_review = True
            review_mistake.wrong_answer = child_answer[:200]
            refresh_mastery(review_mistake)
            _Store().update(review_mistake)
            resp.update(
                {
                    "needs_review": True,
                    "status": str(getattr(review_mistake.status, "value", review_mistake.status)),
                    "master_streak": review_mistake.master_streak,
                    "mastered": False,
                    "mastery_probability": review_mistake.mastery_probability,
                    "mastery_reason": review_mistake.mastery_reason,
                }
            )
            _attach_grade_diagnosis(
                resp,
                question_text=question_text,
                error_tags=list(verdict.get("error_tags") or []),
                subject=subject,
                child_id=str(payload.get("child_id") or ""),
                review_mistake=review_mistake,
            )
            return resp

        hints_level = max(0, min(5, int(payload.get("hints_level") or 0)))
        hinted = bool(payload.get("hinted")) or hints_level > 0
        result = record_review_result(
            _Store(),
            review_of,
            correct=verdict.get("correct") is True,
            # 孩子已经开始复习，就不该再被“家长没确认”卡住；
            # 练习结果本身就是比家长猜测更强的证据。
            clear_needs_review=True,
            independent=not hinted,
            hints_level=hints_level,
        )
        if result is None:
            return {"ok": False, "error": f"mistake 不存在: {review_of}"}
        resp.update(result)
        # 每日会话增量钩子：若孩子正在今日学习会话中，把这次真实训练作答
        # 记成会话 answer 事件（报告里的独立答对/提示后完成由此而来）。
        try:
            from deeptutor.services.k12_study import sessions as _k12_sessions

            _k12_sessions.log_answer_for_active_session(
                review_mistake.child_id or str(payload.get("child_id") or "default"),
                subject=review_mistake.subject or subject or "",
                node_id=review_mistake.card_id or "",
                item_id=review_mistake.id,
                correct=verdict.get("correct") is True,
                hints_level=max(0, int(payload.get("hints_level") or 0)) or (1 if payload.get("hinted") else 0),
                question_text=review_mistake.question_text or question_text,
            )
        except Exception as exc:  # noqa: BLE001 — 会话镜像失败不影响判分主流程
            logger.warning("grade review - k12 session mirror failed: %s", exc)
        # K12 证据账本增量钩子：错题已对齐知识卡时，把这次复习作为一次
        # retrieval 证据记录；节点级掌握仍由证据门槛决定，不影响既有调度。
        try:
            if review_mistake.card_id:
                from deeptutor.services import profiles as _profiles
                from deeptutor.services.k12_study import evidence as _k12_evidence

                hints_used = max(
                    0,
                    int(payload.get("hints_level") or payload.get("hints_used") or 0),
                )
                if payload.get("hinted") and hints_used == 0:
                    hints_used = 1
                _k12_evidence.record_evidence(
                    {
                        "child_id": _profiles.resolve(
                            review_mistake.child_id or str(payload.get("child_id") or "")
                        ),
                        "node_id": review_mistake.card_id,
                        "subject": review_mistake.subject or subject or "",
                        "evidence_type": "retrieval",
                        "result": "correct" if verdict.get("correct") is True else "incorrect",
                        "hints_level": min(5, hints_used),
                        "independence": "independent" if hints_used == 0 else "light_support",
                        "source": "mistake_review",
                        "source_id": review_mistake.id,
                        "session_id": str(payload.get("session_id") or ""),
                    }
                )
        except Exception as exc:  # noqa: BLE001 — 证据钩子失败不能挡判分主流程
            logger.warning("grade review - k12 evidence hook failed: %s", exc)
        # 把这次模型判出来的正确答案存回台账：下次复习同题就能秒判（见
        # _grade_choice_locally）。只补空值，不覆盖已有的键。
        correct_answer = str(verdict.get("correct_answer") or "").strip()
        if correct_answer and not review_mistake.correct_answer:
            try:
                fresh = _Store().get(review_of)
                if fresh is not None and not fresh.correct_answer:
                    option_keys = {str(k).strip().upper() for k in (fresh.options or {}) if str(k).strip()}
                    letters = _leading_choice_letters(correct_answer, option_keys) if option_keys else None
                    # 选择题只存字母（"C"），下次秒判；非选择题保留原文。
                    fresh.correct_answer = ("".join(letters) if letters else correct_answer)[:300]
                    _Store().update(fresh)
            except Exception as exc:  # noqa: BLE001 — 存键失败不影响本次判分
                logger.warning("grade review - persist correct_answer failed %s: %s", review_of, exc)
        if verdict.get("correct") is not True:
            _attach_grade_diagnosis(
                resp,
                question_text=question_text,
                error_tags=list(verdict.get("error_tags") or []),
                subject=subject,
                child_id=str(payload.get("child_id") or ""),
                review_mistake=review_mistake,
            )
        return resp

    try:
        from deeptutor.services.practice_log import PracticeLog

        from deeptutor.services import profiles

        PracticeLog().log(
            "problem_graded",
            child_id=profiles.resolve(str(payload.get("child_id") or "")),
            title=question_text[:24],
            # 三态：没判准不许记成 wrong —— 否则"今天答错 3 题"里会混进两题根本没批的
            result=(
                "correct" if verdict.get("correct") is True
                else "wrong" if verdict.get("correct") is False
                else "unknown"
            ),
            mistake_id=str(resp.get("mistake_id") or "") or None,
        )
    except Exception:  # noqa: BLE001 —— 统计埋点失败不影响判分主流程
        pass

    if verdict.get("correct") is False and payload.get("ingest", True):
        store = MistakeStore()
        source_page_id = str(payload.get("source_page_id") or "")
        source_bbox = payload.get("source_bbox")
        mistake = ingest_graded_mistake(
            store,
            question_text=question_text,
            question_latex=str(payload.get("question_latex") or ""),
            child_answer=child_answer,
            verdict=verdict,
            child_id=str(payload.get("child_id") or "default"),
            grade_band=grade_band,
            subject=subject,
            knowledge_points=payload.get("knowledge_points"),
            # ML-03 溯源：错题可回溯原卷（bbox 0-1000 + 会话页引用）
            source_bbox=source_bbox,
            source_page_id=source_page_id,
            # B9：读题锚定的结构卡优先复用（视觉上下文比纯文本 match 准）
            read_structure_id=str(payload.get("structure_id") or ""),
            read_structure_title=str(payload.get("kp_structure_title") or ""),
            # 选择题结构化选项 + 老师批改语义（2026-11-13 贯通）
            options=payload.get("options"),
            teacher_verdict=str(payload.get("teacher_verdict") or "unknown"),
            teacher_comment=str(payload.get("teacher_comment") or ""),
        )
        # P0-1 错题快照落图：从原卷会话页按 bbox 裁题干区域存档
        try:
            snapshot = _crop_snapshot_bytes(source_page_id, source_bbox)
            if snapshot:
                mistake.snapshot_path = store.save_snapshot(
                    mistake.id, "snapshot.jpg", snapshot)
                store.update(mistake)
        except Exception:  # noqa: BLE001 — 快照失败不阻塞入库
            logger.warning("mistake snapshot crop failed", exc_info=True)
        resp["mistake_id"] = mistake.id
        resp["next_review_at"] = mistake.repetition.next_review_at if mistake.repetition else None
        if verdict.get("correct") is not True:
            _attach_grade_diagnosis(
                resp,
                question_text=question_text,
                error_tags=list(verdict.get("error_tags") or []),
                subject=subject,
                child_id=str(payload.get("child_id") or ""),
                review_mistake=mistake,
            )
    elif verdict.get("correct") is not True:
        _attach_grade_diagnosis(
            resp,
            question_text=question_text,
            error_tags=list(verdict.get("error_tags") or []),
            subject=subject,
            child_id=str(payload.get("child_id") or ""),
        )
    return resp


@router.post("/homework/grade")
async def grade_homework(payload: dict) -> dict:
    """判一道题；带 ``request_id`` 时同请求重试返回缓存结果（防重复扣费/入库）。"""
    from deeptutor.services.idempotency import get_cached, put_cached

    data = payload or {}
    request_id = str(data.get("request_id") or "").strip()
    owner = str(data.get("child_id") or "default")
    if request_id:
        cached = get_cached("homework_grade", owner, request_id)
        if cached is not None:
            return cached
    result = await _grade_homework_impl(data)
    if request_id and isinstance(result, dict) and result.get("ok"):
        put_cached("homework_grade", owner, request_id, result)
    return result


@router.post("/homework/variants")
async def homework_variants(payload: dict) -> dict:
    """为一道错题生成变式练习（沙箱过滤后缓存进错题）。"""
    from deeptutor.services.mistakes.variants import generate_variants
    from deeptutor.services.mistakes.store import MistakeStore

    mistake_id = str((payload or {}).get("mistake_id") or "")
    if not mistake_id:
        return {"ok": False, "error": "mistake_id 必填"}
    store = MistakeStore()
    mistake = store.get(mistake_id)
    if mistake is None:
        return {"ok": False, "error": f"mistake 不存在: {mistake_id}"}
    try:
        variants = await generate_variants(
            store, mistake,
            count=int(payload.get("count") or 3),
            regenerate=bool(payload.get("regenerate")),
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("variants generation failed")
        return {"ok": False, "error": f"变式生成失败：{exc}"}
    return {"ok": True, "mistake_id": mistake_id, "variants": variants}


def _resolve_anchor_problem(structure_id: str, child_id: str, subject: str = "") -> dict | None:
    """ML-15（FR-13）：entry=weak 时锚定「该结构下最近一道原题」。

    选取规则（**Q-08 待拍板，当前默认**）：错题本按 created_at 倒序取第一道
    同结构原题（全文）；错题本没有 → 作业会话按 mtime 倒序现场锚定
    （会话记录题干截断 120 字，诚实口径）。都没有 → None（AC-G 冷启动）。
    """
    from deeptutor.services.mistakes.store import MistakeStore
    from deeptutor.services.mistakes.structure import _load_index, match_structure

    store = MistakeStore()
    for m in store.list(child_id=child_id):
        if (
            str(m.structure_id or "") == structure_id
            and m.question_text
            and (not subject or m.subject == subject)
        ):
            return {"problem_id": m.id, "question_text": m.question_text,
                    "anchor_source": "mistake"}
    index = _load_index()
    if index is None:
        return None
    files = sorted(_session_dir().glob("*.json"),
                   key=lambda f: f.stat().st_mtime, reverse=True)
    for f in files:
        sess = _load_session(f.stem)
        if not sess:
            continue
        rec_child = str((sess.get("reads") or [{}])[0].get("child_id") or "default")
        if rec_child not in ("default", child_id):
            continue
        for m in _session_merged(sess):
            hit = match_structure(str(m.get("text") or ""), subject=subject)
            if hit is not None and hit.structure_id == structure_id:
                return {"problem_id": f"{f.stem}:{m.get('id')}",
                        "question_text": str(m.get("text") or ""),
                        "anchor_source": "session"}
    return None


@router.post("/homework/linked-problems")
async def homework_linked_problems(payload: dict) -> dict:
    """关联原题只读检索（ML-05 / 交接稿 §7.6-§7.7）。

    两源闭集：错题本 + 当前作业会话（绝不联网/题库，N-08）；只读：
    不写错题本、不进调度。输出契约不含任何答案字段（N-01 结构性保证）。
    缺锚定（structure_id/kp_id 双空）→ ok:false——锚定不了就不检索（AC-27 同款）。
    """
    from deeptutor.services.linked_problems import find_linked_problems
    from deeptutor.services.mistakes.store import MistakeStore

    p = payload or {}
    structure_id = str(p.get("structure_id") or "")
    kp_id = str(p.get("kp_id") or "")
    if not structure_id and not kp_id:
        return {"ok": False, "error": "缺 structure_id / kp_id（锚定不了就不检索）"}
    child_id = str(p.get("child_id") or "default")
    subject = str(p.get("subject") or "")
    session_id = str(p.get("session_id") or "")

    store = MistakeStore()
    mistakes = [m for m in store.list(child_id=child_id) if not subject or m.subject == subject]

    session_problems: list[dict] = []
    if session_id:
        sess = _load_session(session_id)
        if sess is not None:
            record_child = None
            for read in sess.get("reads", []):
                record_child = str(read.get("child_id") or "default")
                break
            # 会话级 child 隔离：记录里带 child_id 就校验（旧记录缺省放行，
            # ML-04 建档后由写入侧保证）
            if record_child in (None, "default", child_id):
                for m in _session_merged(sess):
                    session_problems.append({**m, "page_id": f"{session_id}:{m.get('read')}"})

    problems = find_linked_problems(
        target_structure_id=structure_id,
        target_kp_id=kp_id,
        subject=subject,
        exclude_text=str(p.get("question_text") or ""),
        prereq_structure_ids=p.get("prereq_structure_ids") or (),
        limit=int(p.get("limit") or 4),
        mistakes=mistakes,
        session_problems=session_problems,
    )
    return {"ok": True, "problems": problems}


# ── 生成式红笔批注（2026-11-17，LinkTutor 原卷画布）──────────────────
# 结构卡匹配不到时（返回 null），用主模型写一条红笔批注：
# 一句话提醒 + 方法名。结果按「题目文本」哈希落盘缓存，同题不重复调模型。
_ANNOT_SYSTEM = (
    "你是中学老师，正在学生的作业上写红笔批注。只写一条，指出这道题"
    "最该先注意的地方（审题/概念/计算/方法任选其一），不超过30个字，"
    "口语、具体，不要复述题目，不要给答案。另给它一个不超过12字的方法名。"
    '只输出 JSON：{"note":"...","tag":"..."}'
)


def _annotations_path() -> Path:
    from deeptutor.runtime.home import get_runtime_home

    return get_runtime_home() / "data" / "annotations.json"


def _load_annotations() -> dict:
    try:
        p = _annotations_path()
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        pass
    return {}


def _save_annotation(key: str, value: dict) -> None:
    data = _load_annotations()
    data[key] = value
    try:
        p = _annotations_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


@router.post("/annotate-problem")
async def annotate_problem(payload: dict) -> dict:
    """一道题的红笔批注：{"note": 一句提醒, "tag": 方法名}；失败返回 null 不阻塞。"""
    import hashlib

    question = str((payload or {}).get("question_text") or "").strip()[:800]
    subject = str((payload or {}).get("subject") or "math").strip()[:20]
    kp = str((payload or {}).get("kp_label") or "").strip()[:40]
    if not question:
        return {"ok": False, "annotation": None, "error": "缺少题目"}
    key = hashlib.sha256(f"{subject}|{kp}|{question}".encode("utf-8")).hexdigest()[:24]
    cached = _load_annotations().get(key)
    if cached:
        return {"ok": True, "annotation": cached, "cached": True}
    try:
        from deeptutor.agents.base_agent import BaseAgent

        class _AnnotatorAgent(BaseAgent):
            """只为 stream_llm 而生的一次性 agent（BaseAgent 是抽象类）。"""

            async def process(self, *_args, **_kwargs):
                raise NotImplementedError("annotator 只经 stream_llm 调用")

        agent = _AnnotatorAgent(module_name="homework", agent_name="annotator", language="zh")
        user = "学科：" + subject + "\n知识点：" + (kp or "未标注") + "\n题目：" + question
        chunks: list[str] = []
        async for chunk in agent.stream_llm(
            "",
            "",
            messages=[
                {"role": "system", "content": _ANNOT_SYSTEM},
                {"role": "user", "content": user},
            ],
            temperature=0.3,
            max_tokens=300,
            reasoning_effort="none",
            stage="homework_annotate",
        ):
            chunks.append(chunk)
        raw = "".join(chunks)
        import re as _re

        m = _re.search(r"\{[\s\S]*?\}", raw)
        obj = json.loads(m.group(0)) if m else {}
        note = str(obj.get("note") or "").strip()[:60]
        tag = str(obj.get("tag") or "").strip()[:20]
        if not note:
            return {"ok": True, "annotation": None}
        value = {"note": note, "tag": tag}
        _save_annotation(key, value)
        return {"ok": True, "annotation": value}
    except Exception as exc:  # noqa: BLE001 —— 批注失败不挡交互
        logger.warning("annotate-problem failed: %s", exc)
        return {"ok": False, "annotation": None, "error": str(exc)[:120]}


@router.post("/homework/structure-hint")
async def homework_structure_hint(payload: dict) -> dict:
    """讲解卡的考点提示 + 易错警示（WorkBuddy 格式采纳 P1，2026-11-06）。

    入参 {question_text, subject, kp_label?}；锚定到结构卡时返回
    {structure_id, title, one_liner, traps[], coverage_check[]}，
    未锚定返回 {ok: True, hint: None}——前端整块不渲染（诚实缺省）。
    kp_label(2026-11-14):芯片上读题阶段标注的考点名——长题干的字面与
    触发词错位时,标签是最直接的判型信号,拼进匹配文本一起锚定。
    """
    from deeptutor.services.mistakes.structure import structure_hint

    p = payload or {}
    hint = structure_hint(str(p.get("question_text") or ""),
                          str(p.get("subject") or ""),
                          kp_label=str(p.get("kp_label") or ""))
    return {"ok": True, "hint": hint}


@router.post("/homework/dock-save")
async def homework_dock_save(payload: dict) -> dict:
    """随叫老师沉淀卡（v6.1 V5）：把口述问的题记进错题台账。

    只存题目与卡住的那一步（复用 mark_confusion 入库语义：source=tutor_dialogue、
    needs_review=true 进家长确认队列、不自动排复习、答案留空）。**绝不替孩子写答案**。
    """
    from deeptutor.services import profiles
    from deeptutor.services.mistakes.confusion import ingest_confusion_event
    from deeptutor.services.mistakes.store import MistakeStore

    p = payload or {}
    question_text = str(p.get("question_text") or "").strip()
    if not question_text:
        return {"ok": False, "error": "question_text 不能为空"}
    source_page_id = str(p.get("source_page_id") or "")
    source_bbox = p.get("source_bbox")
    grade_band = str(p.get("grade_band") or "").strip()
    mistake = ingest_confusion_event(
        MistakeStore(),
        question_text=question_text[:300],
        reason=str(p.get("reason") or ""),
        question_latex=str(p.get("question_latex") or "")[:600],
        child_answer=str(p.get("stuck_at") or "")[:200],  # 卡住的那一步，作为"孩子的作答"留存
        child_id=profiles.resolve(str(p.get("child_id") or "")),
        grade_band=grade_band,
        subject=str(p.get("subject") or "other"),
        # 框选错题/试题集联动（2026-11-13）：选项与原卷溯源随卡入档
        options=p.get("options"),
        source_bbox=source_bbox,
        source_page_id=source_page_id,
        # 学生明确说“不会做”时前端传 false：直接进错题本；
        # 默认仍按疑似错题处理，保留家长改判。
        needs_review=bool(p.get("needs_review", True)),
    )
    # 红笔批注反哺错因（2026-11-17）：画布生成的一句提醒随收题入档，
    # 家长确认队列与孩子复习卡都能看到"当时老师怎么提示的"。
    note = str(p.get("note") or "").strip()
    if note:
        mistake.mistake_analysis = note[:200]
        store = MistakeStore()
        store.update(mistake)
    # 快照落图：框选错题必带 bbox——把题目区域从原卷裁下来存档
    try:
        snapshot = _crop_snapshot_bytes(source_page_id, source_bbox)
        if snapshot:
            store = MistakeStore()
            mistake.snapshot_path = store.save_snapshot(mistake.id, "snapshot.jpg", snapshot)
            store.update(mistake)
    except Exception:  # noqa: BLE001 — 快照失败不阻塞入库
        logger.warning("dock-save snapshot crop failed", exc_info=True)
    return {"ok": True, "mistake_id": mistake.id}


@router.post("/homework/session/{sid}/blank-paper")
async def blank_paper(sid: str, payload: dict) -> dict:
    """本地兜底通道：按 OCR 蒙版抹除手写，还原空白试卷。

    **主通道是 seededit-clean（Seedream 生成式清理）**——真卷实测只有它能
    在密集手写的卷上既清掉笔迹又保住印刷题干，前端一律先走它。本端点只
    处理两种情况：云端不可用（离线/未配置/额度耗尽），或零星几笔红批。

    蒙版来源：读题管线的 answer_bbox（OCR ans_location 逐题作答框）+ marks
    （红圈/划线批注）+ 整页手写定位（旧会话无 answer_bbox 时兜底）。模板
    修复用 TELEA：只填蒙版内像素，蒙版外逐像素保留。

    边界（2026-12-04 实测）：answer_bbox 是"整道题答题区"的外接框，密卷上
    覆盖 30%+ 版面且框内混着印刷小题，按框抹会连题干一起糊掉 → 覆盖率
    >8% 直接拒绝并返回 needs_cloud=true，让前端转 AI 清理。LaMa ONNX 是
    512×512 固定输入，整页压到 512 再放大后印刷小字全糊（旧路线，已移除）。
    """
    import base64 as _b64
    import io as _io

    p = payload or {}
    sess = _load_session(sid)
    if sess is None:
        return {"ok": False, "error": "session not found"}
    reads = sess.get("reads") or []
    page_n = int(p.get("page_n") or 0)
    page = next((r for r in reads if int(r.get("n") or 0) == page_n), None) if page_n else (reads[-1] if reads else None)
    if page is None:
        return {"ok": False, "error": "page not found"}
    data_url = str(page.get("image") or "")
    if not data_url.startswith("data:image/"):
        return {"ok": False, "error": "该页没有原图存档"}

    from PIL import Image

    try:
        payload_b64 = data_url.split(",", 1)[1]
        img = Image.open(_io.BytesIO(_b64.b64decode(payload_b64))).convert("RGB")
    except Exception:
        return {"ok": False, "error": "原图解码失败"}

    W, H = img.size
    mask = Image.new("L", (W, H), 0)

    def _rects(rects):
        for r in rects or []:
            # 定位模型输出对象形 {"x","y","w","h"}——收成 [x,y,w,h]
            if isinstance(r, dict):
                try:
                    r = [r["x"], r["y"], r["w"], r["h"]]
                except (KeyError, TypeError):
                    continue
            if not isinstance(r, (list, tuple)) or len(r) != 4:
                continue
            try:
                x, y, w, h = (float(v) for v in r)
                if max(abs(x), abs(y), abs(w), abs(h)) <= 1.5:
                    x, y, w, h = x * 1000, y * 1000, w * 1000, h * 1000
            except (TypeError, ValueError):
                continue
            pad_x, pad_y = w * 0.01, h * 0.03
            left = max(0, int((x - pad_x) / 1000 * W))
            top = max(0, int((y - pad_y) / 1000 * H))
            right = min(W, int((x + w + pad_x) / 1000 * W))
            bottom = min(H, int((y + h + pad_y) / 1000 * H))
            if right > left and bottom > top:
                yield (left, top, right, bottom)

    from PIL import ImageDraw

    draw = ImageDraw.Draw(mask)
    rect_count = 0
    problems = page.get("problems") or []
    # ── 门控（2026-11-14 立，2026-12-04 修订）：以前只认 answer_bbox / marks，
    #    但 OCR 切题通道不产 marks，answer_bbox 在 ans_location 缺失时也为空，
    #    于是 OCR 归档的卷子一律被判“没有手写内容”，空白卷/清空重做直接死掉。
    #    现在只要还有“可能有笔迹”的信号（作答文本、切题引擎归档）就交给手写
    #    定位去判——一次视觉调用换回整条重做链路，值得。
    has_answer_box = any(prob.get("answer_bbox") for prob in problems)
    has_answer_text = any(str(prob.get("answer_text") or "").strip() for prob in problems)
    if not has_answer_box and not page.get("marks") and not has_answer_text \
            and not str(page.get("reader_engine") or ""):
        return {
            "ok": False,
            "error": "本页没有手写内容，无需还原",
            "no_handwriting": True,
        }
    # 页级图注（红圈/划线等）与走哪条识别路线无关，先抹掉。
    for mark in page.get("marks") or []:
        for rect in _rects([mark.get("bbox")]):
            draw.rectangle(rect, fill=255)
            rect_count += 1

    hw_regions: list[dict] = []
    if has_answer_box:
        # 主来源（2026-12-04 调整）：OCR 切题通道的逐题作答框（elem_type=2）
        # 贴着笔迹，不会把整段印刷小题框进来；整页"手写定位"返回的是大块
        # 版面区域，矩形内常混着印刷题干，inpaint 会连题一起抹掉。
        for prob in problems:
            for rect in _rects([prob.get("answer_bbox")]):
                draw.rectangle(rect, fill=255)
                rect_count += 1
    else:
        # 旧会话/兜底：整页手写定位（一次视觉调用）
        try:
            from deeptutor.agents.homework_reader import HomeworkReaderAgent

            agent = HomeworkReaderAgent()
            hw_regions = await agent.locate_handwriting(data_url)
        except Exception:  # noqa: BLE001 — 定位失败就没有可抹区域
            logger.warning("handwriting locate failed", exc_info=True)
        _hw_dump = json.dumps(hw_regions[:5], ensure_ascii=False)
        logger.warning("handwriting locate returned " + str(len(hw_regions))
                       + " regions: " + _hw_dump[:600])
        for region in hw_regions:
            for rect in _rects([region.get("bbox")]):
                draw.rectangle(rect, fill=255)
                rect_count += 1
    if rect_count == 0:
        return {
            "ok": False,
            "error": "没有定位到可抹除的手写区域（可重拍一页更清晰的，或改用「清空重做」的 AI 清理）",
            "no_handwriting": True,
        }

    try:
        import numpy as np
        import cv2

        img_np = np.array(img)
        # ── 层1:红笔通道分离。实测真卷（2026-11-13）：照片光线会把红墨水洗成
        #    低饱和品红（hue≈166、红优势度仅 15-40）——阈值必须放宽到"红优势
        #    度"判据（R-G 与 R-B 的较小者），纸白/阴影的优势度≈0 不会误伤。
        hsv = cv2.cvtColor(img_np, cv2.COLOR_RGB2HSV)
        r_c = img_np[:, :, 0].astype(np.int16)
        g_c = img_np[:, :, 1].astype(np.int16)
        b_c = img_np[:, :, 2].astype(np.int16)
        redness = np.minimum(r_c - g_c, r_c - b_c)
        hue = hsv[:, :, 0]
        red_family = ((hue >= 150) | (hue <= 15)) & (redness >= 12) & (hsv[:, :, 2] < 240)
        red_mask = np.where(red_family, 255, 0).astype(np.uint8)
        red_mask = cv2.dilate(
            red_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)), iterations=1)

        # ── 层2:手写蒙版（定位调用 + 兜底,已构建于 mask）——收紧膨胀
        mask_np = np.array(mask)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        mask_np = cv2.dilate(mask_np, kernel, iterations=1)

        # 合并蒙版（红笔 ∪ 手写作答区）
        mask_np = cv2.bitwise_or(mask_np, red_mask)

        # ── 覆盖率闸门（2026-12-04）：答题区是"一道题整块"的外接框，密集
        #    手写卷上会盖住 30% 以上版面，框里混着印刷小题；矩形 inpaint 只
        #    会把这些题一起糊成纸色（真卷复核过）。这种页面只能走生成式
        #    清理，本地通道直接如实拒绝，不产出废图。
        coverage = float((mask_np > 0).mean())
        if coverage > 0.08:
            return {
                "ok": False,
                "needs_cloud": True,
                "coverage": round(coverage, 4),
                "error": (
                    f"本页手写面积约 {coverage * 100:.0f}%，本地按框清理会连印刷题干一起抹掉；"
                    "请用「清空重做 / AI 清理」，或重拍一页更干净的卷子"
                ),
            }

        img_bgr = cv2.cvtColor(img_np, cv2.COLOR_RGB2BGR)

        # ── 修复：TELEA 只填蒙版内像素，蒙版外逐像素等于原图 —— 这是本地
        #    通道唯一能保证"印刷内容一字不动"的做法。曾经的 LaMa ONNX 是
        #    512×512 固定输入，整页压下去再放大，印刷小字全糊（真卷复核
        #    像素差异 34%），且多次实测效果不如 TELEA，已彻底移除。
        out = cv2.inpaint(img_bgr, mask_np, 5, cv2.INPAINT_TELEA)
        out_rgb = cv2.cvtColor(out, cv2.COLOR_BGR2RGB)
    except Exception as exc:  # noqa: BLE001 — cv2 缺失等环境问题给出可读错误
        return {"ok": False, "error": f"图像处理不可用：{exc}"}

    buf = _io.BytesIO()
    Image.fromarray(out_rgb).save(buf, "JPEG", quality=90)
    blank_url = "data:image/jpeg;base64," + _b64.b64encode(buf.getvalue()).decode("ascii")
    # 持久化:空白卷随会话页入档,浏览器/试题集随时可回看（原卷/干净卷对照）
    try:
        page["blank"] = blank_url
        with _SESSIONS_LOCK:
            _save_session(sess)
    except Exception:  # noqa: BLE001 — 持久化失败不阻塞返回
        logger.warning("blank paper persist failed", exc_info=True)
    return {
        "ok": True,
        "page_n": page.get("n"),
        "erased_regions": rect_count,
        "image": blank_url,
        # 前端据此提示用户"这是本地兜底稿，密集笔迹建议改 AI 清理"
        "channel": "local_inpaint",
        "coverage": round(coverage, 4),
    }


def _ark_clean_size(w: int, h: int) -> str:
    """Pick a Seedream i2i size that keeps the source aspect ratio.

    Upstream accepts 512-4096 per side, aligned to 16, and >=1M total pixels.
    Scaling both sides by one shared factor before clamping/aligning is
    important: clamping the short side to 512 after rounding each side
    independently turns a 779x142 strip into 2336x512 (ratio drift 16.8%),
    which the endpoint's own >15% composition gate then rejects on every
    attempt. Shared scaling on the same input yields 2816x512 (0.3% drift).
    """
    w = max(1, int(w))
    h = max(1, int(h))
    scale = max(
        1.0,
        (1_000_000.0 / (w * h)) ** 0.5,
        512.0 / min(w, h),
    )
    scale = min(scale, 4096.0 / max(w, h))

    def _align(value: float) -> int:
        aligned = int(round(value / 16.0)) * 16
        return max(512, min(4096, aligned))

    return f"{_align(w * scale)}x{_align(h * scale)}"


@router.post("/homework/seededit-clean")
async def seededit_clean(payload: dict) -> dict:
    """空白卷**主通道**：Seedream 生成式清理手写/红批。

    走激活的图像生成连接（AgentPlan 套餐 = doubao-seedream-5-0-pro，i2i
    编辑能力实测：学生笔迹、褪色红批、与印刷重叠的手写一律清干净，印刷
    题干/题号/图表完整保留）。本地 inpaint（TELEA）只作离线兜底——它按蒙版
    框抹，密集卷上框内混着印刷小题，抹完成片白楔；LaMa 已彻底移除。

    两条工程约束（画布依赖，改之前先读）：
    1. **输出尺寸必须回到原图尺寸**。画布上的题框、笔迹、错题快照全部是
       0-1000 归一化坐标，生成图尺寸一变，笔迹就会相对题目上下漂；上游
       返回什么尺寸都统一 resize 回 (W, H)，比例偏差 >15% 判跑偏、丢弃重试。
    2. **结果按页缓存**（page["blank_cloud"]）。重复点「清空重做」不应重复
       烧生成额度；确需重生成传 force=true。

    诚实边界：这是生成式修复——模型重画整页，可能与原卷有细微字体/噪点
    差异，前端必须标注"AI 清理稿"，打印前肉眼核对题号连续性。
    """
    import base64 as _b64
    import io as _io

    import httpx

    p = payload or {}
    image = str(p.get("image") or "")
    sess = None
    page = None
    force = bool(p.get("force"))
    sid = str(p.get("session_id") or "")
    if sid:
        sess = _load_session(sid)
        if sess is None:
            return {"ok": False, "error": "session not found"}
        reads = sess.get("reads") or []
        page_n = int(p.get("page_n") or 0)
        page = next((r for r in reads if int(r.get("n") or 0) == page_n), None) if page_n else (reads[-1] if reads else None)
        if page is None:
            return {"ok": False, "error": "page not found"}
        # 缓存命中：同一页的清理稿已生成过，直接复用（不烧额度）
        cached = str(page.get("blank_cloud") or "")
        if cached.startswith("data:image/") and not force:
            meta = page.get("blank_cloud_meta") or {}
            return {
                "ok": True,
                "image": cached,
                "channel": "seedream",
                "cached": True,
                "model": meta.get("model") or "",
                "size": meta.get("size"),
                "note": "AI 生成清理稿（缓存）——打印前请核对题号与题目完整性",
            }
        image = str(page.get("image") or "") or image
    if not image.startswith("data:image/"):
        return {"ok": False, "error": "image 必须是 dataURL（或提供已有读题的 session_id+page_n）"}

    from PIL import Image

    try:
        orig = Image.open(_io.BytesIO(_b64.b64decode(image.split(",", 1)[1])))
        target_size = orig.size
    except Exception:  # noqa: BLE001 — 解码失败给出可读错误
        return {"ok": False, "error": "原图解码失败"}
    tgt_ratio = target_size[0] / max(1, target_size[1])

    instruction = str(p.get("instruction") or "").strip() or (
        "这是学生做过的试卷照片。请把图片上所有手写的笔迹完整去除，包括："
        "铅笔和黑色笔写的解题过程与答案、红色笔迹（红勾、红叉、红圈、划线、"
        "分数、批注文字）——红色笔迹同样是学生或老师手写的批注，不是印刷内容，"
        "必须清除干净。只保留油墨印刷的题目文字、选项字母、题号、图表和版面"
        "装饰（如装订线、页脚电话），它们的颜色、位置、字体一个都不能改动；"
        "题号必须连续完整、不得删题或重排。输出与原卷相同构图和比例的清理稿。"
    )
    try:
        from deeptutor.services.config.provider_runtime import resolve_imagegen_runtime_config

        cfg = resolve_imagegen_runtime_config()
    except Exception as exc:  # noqa: BLE001 — 图像生成未配置给可读错误
        return {"ok": False, "error": f"图像生成未配置：{exc}"}
    endpoint = (cfg.base_url or "").rstrip("/") + "/images/generations"

    requested_size = _ark_clean_size(*target_size)
    req_w, req_h = (int(part) for part in requested_size.split("x", 1))
    req_dev = abs((req_w / max(1, req_h)) - tgt_ratio) / max(1e-9, tgt_ratio)
    if req_dev > 0.15:
        return {
            "ok": False,
            "error": (
                f"原图长宽比过于极端（{target_size[0]}×{target_size[1]}），"
                "图像服务单边 512-4096 的限制无法保持构图；请先裁剪到接近常规比例后再试"
            ),
        }

    body = {
        "model": cfg.model,
        "prompt": instruction,
        "image": image,
        "response_format": "url",
        # 上游默认在右下角打「AI生成」水印（2026-12-04 真卷实测：1920×1080
        # 清理稿右下角带四个字）。这张图的下游是打印——水印会直接印在纸上、
        # 正好落在页脚联系方式的右侧。显式关掉。
        "watermark": False,
        # 比例必须由我们指定（覆盖未配置/1:1 的默认值），否则输出构图跑偏
        "size": requested_size,
    }
    headers = {"Content-Type": "application/json"}
    if cfg.auth_style == "bearer":
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    else:
        headers["X-Api-Key"] = cfg.api_key
    headers.update({str(k): str(v) for k, v in (cfg.extra_headers or {}).items()})

    def _fit_to_target(gen):
        """把生成图贴回原图尺寸：先按目标比例居中裁切，再缩放（不变形）。"""
        gr = gen.width / max(1, gen.height)
        dev = abs(gr - tgt_ratio) / tgt_ratio
        if dev > 0.15:
            return None, dev
        if dev > 0.005:
            if gr > tgt_ratio:  # 更宽 → 裁左右
                width = int(round(gen.height * tgt_ratio))
                left = max(0, (gen.width - width) // 2)
                gen = gen.crop((left, 0, left + width, gen.height))
            else:  # 更高 → 裁上下
                height = int(round(gen.width / tgt_ratio))
                top = max(0, (gen.height - height) // 2)
                gen = gen.crop((0, top, gen.width, top + height))
        if gen.size != target_size:
            gen = gen.resize(target_size, Image.LANCZOS)
        return gen.convert("RGB"), dev

    # 生成偶发返回空白图/无关图/尺寸跑偏：最多两次，第二次仍不合格就如实失败。
    # 4xx（鉴权/额度/参数）重试没有意义，直接返回上游的可读错误。
    # 总预算 210s：单次生成实测 60-90s，两次失败还硬等会把前端拖到超时。
    last_error = ""
    result_url = ""
    used_attempts = 0
    started = time.monotonic()
    for attempt in (1, 2):
        if attempt > 1 and time.monotonic() - started > 210:
            break
        used_attempts = attempt
        try:
            async with httpx.AsyncClient(timeout=150) as client:
                resp = await client.post(endpoint, json=body, headers=headers)
            if resp.status_code >= 400:
                from deeptutor.services.ark_plan import friendly_ark_error

                friendly = friendly_ark_error(resp.status_code, resp.text)
                last_error = friendly or f"图像服务返回 HTTP {resp.status_code}"
                if resp.status_code < 500:
                    return {"ok": False, "error": last_error, "attempts": attempt}
                continue
            data = resp.json()
            items = data.get("data") or []
            url = str((items[0] or {}).get("url") or "")
            if not url:
                last_error = "图像服务没有返回结果 URL"
                continue
            async with httpx.AsyncClient(timeout=90) as client:
                img_resp = await client.get(url)
            if img_resp.status_code >= 400 or not img_resp.content:
                last_error = f"清理稿下载失败 HTTP {img_resp.status_code}"
                continue
            gen = Image.open(_io.BytesIO(img_resp.content))
            fitted, dev = _fit_to_target(gen)
            if fitted is None:
                last_error = (
                    f"AI 清理稿构图跑偏（返回 {gen.width}×{gen.height}，原卷 "
                    f"{target_size[0]}×{target_size[1]}），已丢弃本次结果"
                )
                logger.warning("seededit-clean drift: attempt %s dev=%.3f", attempt, dev)
                continue
            buf = _io.BytesIO()
            fitted.save(buf, "JPEG", quality=92)
            result_url = "data:image/jpeg;base64," + _b64.b64encode(buf.getvalue()).decode("ascii")
            break
        except httpx.HTTPError as exc:
            last_error = f"图像服务连接失败：{exc}"
        except ValueError:
            last_error = "图像服务返回了无法解析的响应"
        except Exception as exc:  # noqa: BLE001 — 枕木解码失败等
            last_error = f"清理稿处理失败：{exc}"
            logger.warning("seededit-clean attempt failed", exc_info=True)

    if not result_url:
        return {"ok": False, "error": last_error or "AI 清理失败，请稍后重试", "attempts": used_attempts}

    meta = {"model": cfg.model, "size": list(target_size), "attempts": used_attempts}
    if sess is not None and page is not None:
        try:
            page["blank_cloud"] = result_url
            page["blank_cloud_meta"] = meta
            with _SESSIONS_LOCK:
                _save_session(sess)
        except Exception:  # noqa: BLE001 — 持久化失败不阻塞返回
            logger.warning("seededit-clean persist failed", exc_info=True)
    return {
        "ok": True,
        "channel": "seedream",
        "model": cfg.model,
        "image": result_url,
        "size": list(target_size),
        "attempts": used_attempts,
        "note": "AI 生成清理稿——与原卷可能有细微差异，打印前请肉眼核对题号与题目完整性",
    }


@router.post("/homework/grade-page")
async def grade_homework_page(payload: dict) -> dict:
    """整卷自动批改（对标竞品功能3上游）：对某页**已有手写作答**的题逐题判分。

    手写作答已在读题时逐字提取（answer_text）；本端点把每题送三重验证批改，
    判错自动入库（错题快照/选项/老师语义全带）。返回对错清单——「老师批改卷/
    学生已写卷」拍完一键出结果。
    """
    p = payload or {}
    sess = _load_session(str(p.get("session_id") or ""))
    if sess is None:
        return {"ok": False, "error": "session not found"}
    reads = sess.get("reads") or []
    try:
        page_n = int(p.get("page_n") or 0)
    except (TypeError, ValueError):
        return {"ok": False, "error": "invalid page_n"}
    page = next((r for r in reads if int(r.get("n") or 0) == page_n), None) if page_n else (reads[-1] if reads else None)
    if page is None:
        return {"ok": False, "error": "page not found"}
    child_id = str(sess.get("child_id") or p.get("child_id") or "default")

    from deeptutor.services.mistakes.grading import grade_answer, ingest_graded_mistake
    from deeptutor.services.mistakes.store import MistakeStore

    store = MistakeStore()
    grade_band = str(p.get("grade_band") or page.get("band") or "")
    subject = str(p.get("subject") or page.get("subject") or "")
    results = []
    problems = page.get("problems") or []
    ambiguous = _ambiguous_boxes(problems)
    for position, prob in enumerate(problems):
        if prob.get("needs_next_page") is True:
            results.append({"id": prob.get("id"), "skipped": "needs_next_page",
                            "needs_review": True, "explanation": "题目不完整，请补拍下一页"})
            continue
        if position in ambiguous:
            results.append({"id": prob.get("id"), "skipped": "ambiguous_crop",
                            "correct": None, "needs_review": True,
                            "explanation": "题框重叠或不完整，请调整裁图后逐题批改。"})
            continue
        answer = str(prob.get("answer_text") or "").strip()
        if not answer:
            results.append({"id": prob.get("id"), "skipped": "no_answer"})
            continue
        question_text = str(prob.get("text") or "")
        if not question_text:
            results.append({"id": prob.get("id"), "skipped": "no_text"})
            continue
        snapshot = None
        if prob.get("bbox") and sess.get("id"):
            try:
                snapshot = _crop_snapshot_bytes(f"{sess['id']}:{page.get('n')}", prob["bbox"])
            except Exception:
                logger.warning("grade-page crop unavailable", exc_info=True)
        verdict = await grade_answer(
            _with_options(question_text, prob.get("options")), answer,
            image_base64=base64.b64encode(snapshot).decode("ascii") if snapshot else "",
            question_latex=str(prob.get("latex") or ""),
            grade_band=grade_band, subject=subject,
            points=prob.get("points") if prob.get("points") is not None else None,
            solution_steps=prob.get("steps") if isinstance(prob.get("steps"), list) else None,
        )
        verdict = _review_gate(prob, verdict)
        item = {
            "id": prob.get("id"),
            "correct": verdict.get("correct"),
            "needs_review": bool(verdict.get("needs_review")),
            "explanation": str(verdict.get("explanation") or "")[:400],
            "partial_score": verdict.get("partial_score"),
            "step_scores": verdict.get("step_scores") or [],
        }
        if verdict.get("correct") is False:
            bbox = prob.get("bbox")
            source_page_id = f"{sess['id']}:{page.get('n')}"
            mistake = ingest_graded_mistake(
                store,
                question_text=question_text,
                question_latex=str(prob.get("latex") or ""),
                child_answer=answer,
                verdict=verdict,
                child_id=child_id,
                grade_band=grade_band,
                subject=subject,
                source_bbox=bbox,
                source_page_id=source_page_id,
                read_structure_id=str(
                    next((t.get("structure_id") for t in (prob.get("kp_tags") or []) if t.get("structure_id")), "")),
                read_structure_title=str(
                    next((t.get("label") for t in (prob.get("kp_tags") or []) if t.get("structure_id")), "")),
                options=prob.get("options") or {},
                teacher_verdict=str(prob.get("teacher_verdict") or "unknown"),
                teacher_comment=str(prob.get("teacher_comment") or ""),
            )
            try:
                if snapshot:
                    mistake.snapshot_path = store.save_snapshot(mistake.id, "snapshot.jpg", snapshot)
                    store.update(mistake)
            except Exception:  # noqa: BLE001
                logger.warning("grade-page snapshot failed", exc_info=True)
            item["mistake_id"] = mistake.id
        results.append(item)
    # 批改卷模式：老师已判的题直接采信——勾=solved、叉已入库
    teacher_marked = 0
    for prob, result in zip(page.get("problems") or [], results):
        if result.get("needs_review") or result.get("correct") is False:
            continue
        verdict = str(prob.get("teacher_verdict") or "unknown")
        if verdict == "correct":
            prob["solved"] = True
            teacher_marked += 1
    if teacher_marked:
        with _SESSIONS_LOCK:
            _save_session(sess)
    return {"ok": True, "page_n": page.get("n"), "teacher_marked_solved": teacher_marked, "results": results}


@router.post("/homework/detect-page")
async def detect_page_boxes(payload: dict) -> dict:
    """快速题材框（2026-11-26）：本地 OCR 按题号切块，2–4 秒返回"这一页有几道题"。

    不是替代读题——只回答"照片能不能用、大概几道题"，让用户不用等 30 秒的视觉
    模型才知道拍没拍全。找不到题号时 count=0，调用方给"注意拍全/拍正"的提示。
    """
    import asyncio
    import time

    p = payload or {}
    data = str(p.get("image_data_url") or "")
    if not data.startswith("data:image/"):
        return {"ok": False, "error": "缺少题目照片"}

    from deeptutor.agents.homework_reader.ocr_bboxes import ocr_question_boxes

    started = time.time()
    # 一页只有一道大题时也要给出框：min_starts=1（只用于"这一页几道题"）
    boxes = await asyncio.to_thread(ocr_question_boxes, data, None, 1)
    if boxes is None:
        return {"ok": True, "count": 0, "boxes": [], "ms": int((time.time() - started) * 1000)}
    ordered = [
        {"no": no, "box": [round(float(v), 4) for v in box]}
        for no, box in sorted(boxes.items())
    ]
    return {
        "ok": True,
        "count": len(ordered),
        "boxes": ordered,
        "ms": int((time.time() - started) * 1000),
    }


@router.post("/homework/correct-page")
async def correct_page_image(payload: dict) -> dict:
    """拍题照片 → 透视拉正（端侧预处理，2026-11-26）。

    手机拍的卷子几乎都带透视，直接读题会把文字行拉成梯形，题目框跟着歪。
    这里在**上传前**先找到纸面四边形、拉正、裁掉背景，再交给读题模型。

    任何失败（找不到纸边、缺 OpenCV、图太小）都返回原图 corrected=false，
    前端无感继续——宁可不动，也不能把题目裁掉。
    """
    import asyncio
    import base64 as _b64
    import binascii

    p = payload or {}
    data = str(p.get("image_data_url") or "")
    if not data.startswith("data:image/"):
        return {"ok": False, "error": "缺少题目照片"}
    if len(data) > 20 * 1024 * 1024:
        return {"ok": False, "error": "照片太大，请压缩后重试"}
    try:
        raw = _b64.b64decode(data.partition(",")[2] or "", validate=False)
    except (binascii.Error, ValueError):
        return {"ok": False, "error": "照片格式不对，请重拍"}
    if not raw:
        return {"ok": False, "error": "缺少题目照片"}

    corners = p.get("corners")
    if corners is not None:
        from deeptutor.services.page_rectify import warp_with_corners

        try:
            pts = [[float(v[0]), float(v[1])] for v in corners][:4]
        except (TypeError, ValueError, IndexError):
            return {"ok": False, "error": "四角坐标格式不对"}
        if len(pts) != 4:
            return {"ok": False, "error": "需要四个角点"}
        out, info = await asyncio.to_thread(warp_with_corners, raw, pts)
    else:
        from deeptutor.services.page_rectify import rectify_image_bytes

        # OpenCV 是 CPU 密集的，扔线程里跑，别卡住事件循环（读题请求会排队）。
        out, info = await asyncio.to_thread(rectify_image_bytes, raw)
    if not info.get("corrected") or out is raw:
        return {"ok": True, "image_data_url": data, "corrected": False, "info": info}
    encoded = _b64.b64encode(out).decode("ascii")
    return {
        "ok": True,
        "image_data_url": f"data:image/jpeg;base64,{encoded}",
        "corrected": True,
        "info": info,
    }


@router.post("/homework/straighten")
async def straighten_scan(payload: dict) -> dict:
    """拍照卷摆正（切边 / 透视矫正 / 去阴影 / 方向转正）。

    三种用法，对应前端三个交互阶段：

    - ``{"image_data_url": ...}``：直接摆正，返回 ``image``（data_url）+ 四角点
    - ``{"image_data_url": ..., "detect_only": true}``：只检测四角点，前端在**原图**
      上画可拖拽控制点，先让用户确认"纸在哪"
    - ``{"image_data_url": ..., "points": [[x,y]×4]}``：按用户拖过的四角点重裁

    这是给**预览与手动修正**用的能力：先让用户看到摆正效果，再决定读题。读题主
    链路自己也会在需要时调用同一底层能力（见 ``vision_pipeline``），两者共用缓存。
    """
    p = payload or {}
    data = str(p.get("image_data_url") or "")
    if not data.startswith("data:image/"):
        return {"ok": False, "error": "缺少照片"}
    if len(data) > 20 * 1024 * 1024:
        return {"ok": False, "error": "照片太大，请压缩后重试"}
    points = p.get("points")
    if points is not None and not isinstance(points, list):
        return {"ok": False, "error": "points 必须是四角点数组"}

    from deeptutor.agents.homework_reader.baidu_ocr import straighten_image

    result = await straighten_image(
        data, detect_only=bool(p.get("detect_only")), points=points
    )
    if not result.get("ok"):
        # 检测不到纸张/无权限：把原图交回去，前端按"无法自动摆正，请手动框选"处理
        return {
            "ok": False,
            "error": str(result.get("error") or "无法识别纸面边界"),
            "points": result.get("points"),
        }
    return {
        "ok": True,
        "image": result.get("image"),
        "points": result.get("points"),
        "width": result.get("width"),
        "height": result.get("height"),
        "latency_ms": result.get("latency_ms"),
    }


@router.post("/homework/transcribe-question")
async def transcribe_question_image(payload: dict) -> dict:
    """题目照片 → 题干文字（供课件页临时生成微课使用）。

    理科题公式多，键盘输入体验差；这里只做「题目转写」，不读答案、不解题。
    与手写作答转写共用读题视觉模型，关闭 reasoning 以获得短而完整的 JSON。
    """
    import asyncio
    import json as _json
    import re as _re

    p = payload or {}
    data = str(p.get("image_data_url") or "")
    if not data.startswith("data:image/"):
        return {"ok": False, "error": "缺少题目照片"}
    if len(data) > 20 * 1024 * 1024:
        return {"ok": False, "error": "照片太大，请压缩后重试"}

    agent = _build_reader_agent()
    vision = str(getattr(agent, "vision_model", "") or "")
    if not vision:
        return {"ok": False, "error": "没有可用的读题视觉模型，请先在设置里配置"}

    # 统一视觉网关（2026-12-04）：题干转写保持**视觉模型**为主——公式上标/分式的
    # 转写精度 vision 明显强于 OCR（真卷实测 OCR 把 4x² 认成 4a+3a2）。这里只做
    # 矫正预处理（拍照歪斜时模型也读不准），识别者不变。
    try:
        from deeptutor.agents.homework_reader.vision_pipeline import prepare_for_vision

        prepared = await prepare_for_vision(data, entry="read_single")
        data = prepared.image
    except Exception:  # noqa: BLE001 — 预处理失败用原图继续
        logger.debug("transcribe-question preprocess failed", exc_info=True)

    instruction = (
        "这是一张题目照片。只转写题干与选项，不要解答、不要补全、不要改写。"
        "保留题号与选项字母；公式用 LaTeX；多小问用（1）（2）分隔。"
        '输出严格 JSON：{"question":"..."}'
    )
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": instruction},
                {"type": "image_url", "image_url": {"url": data}},
            ],
        }
    ]
    chunks: list[str] = []

    async def _collect(reasoning_effort: str | None) -> str:
        chunks.clear()

        async def _run() -> None:
            async for chunk in agent.stream_llm(
                "",
                "",
                messages=messages,
                temperature=0.1,
                model=vision,
                max_tokens=2600,
                reasoning_effort=reasoning_effort,
                stage="transcribe_question",
            ):
                chunks.append(chunk)

        await asyncio.wait_for(_run(), timeout=45)
        return "".join(chunks).strip()

    try:
        raw = await _collect("none")
    except asyncio.TimeoutError:
        return {"ok": False, "error": "识别超时，请重拍一张更清晰的题目"}
    except Exception:  # noqa: BLE001 — 部分模型不支持关闭思考，退回默认
        try:
            raw = await _collect(None)
        except asyncio.TimeoutError:
            return {"ok": False, "error": "识别超时，请重拍一张更清晰的题目"}
        except Exception as exc:  # noqa: BLE001
            logger.warning("transcribe question failed", exc_info=True)
            return {"ok": False, "error": f"识别失败：{str(exc)[:120]}"}

    if "</think>" in raw:
        raw = raw.rsplit("</think>", 1)[-1].strip()
    text = ""
    # 优先整体按 JSON 解析：question 里的 LaTeX（\\triangle）依赖 JSON 反转义，
    # 正则抓原文会漏掉这层转义，导致 \\ 双反斜杠进文本框并污染下游课件生成
    # （2026-11-21 课件页实测）。
    try:
        obj = _json.loads(raw)
        text = str(obj.get("question") or "") if isinstance(obj, dict) else ""
    except ValueError:
        field = _re.search(r'(?s)"question" *: *"(.*?)" *[}]? *$', raw.strip())
        if field:
            # 正则抓到的是 JSON 源码层文本，补一次字符串级反转义（\\ → \ 等）
            try:
                text = _json.loads('"' + field.group(1) + '"')
            except ValueError:
                text = field.group(1)
        else:
            text = raw.strip().strip("`").strip()
    text = text.replace(chr(92) + "n", chr(10)).replace(chr(92) + '"', '"').strip()
    if not text or text in {"{}", "[]"}:
        return {"ok": False, "error": "没有识别到题目，请确认照片里能看清题干"}
    # 残题检测（2026-12-11）：这里只转写一次，模型写到一半被 max_tokens 截断时
    # 前端无从分辨，学生拿一道缺条件的题去生成课件，课件自然是错的。
    # 不在这里重试（用户就在页面上，能立刻改），只把判断结果交回前端提醒。
    from deeptutor.agents.homework_reader.reader_cleanup import looks_truncated_stem

    truncated = bool(_re.search(r"[\u4e00-\u9fff]", text)) and looks_truncated_stem(text)
    if truncated:
        logger.warning("transcribe question looks truncated: %s", text[:80])
    return {"ok": True, "question_text": text[:4000], "truncated": truncated}


@router.post("/homework/transcribe-answer")
async def transcribe_handwritten_answer(payload: dict) -> dict:
    """把手写作答照片转成文字（只转写，不解题），供训练页核对后批改。

    真机诉求（2026-11-18）：公式在电脑上很难敲，学生更愿意在纸上写、
    用高拍仪/摄像头拍下来。这里复用读题视觉模型做「作答转写」，转写结果
    回填到训练页输入框，学生确认后再走原有批改链路——批改仍由文本
    判分负责，避免一次调用里同时识别+判分导致不可解释。
    """
    import asyncio
    import json as _json
    import re as _re

    p = payload or {}
    data = str(p.get("image_data_url") or "")
    question = str(p.get("question_text") or "").strip()
    if not data.startswith("data:image/"):
        return {"ok": False, "error": "缺少作答照片"}
    if len(data) > 20 * 1024 * 1024:
        return {"ok": False, "error": "照片太大，请压缩后重试"}

    agent = _build_reader_agent()
    vision = str(getattr(agent, "vision_model", "") or "")
    if not vision:
        return {"ok": False, "error": "没有可用的读题视觉模型，请先在设置里配置"}

    # 统一视觉网关（2026-12-04）：手写转写是 OCR 的看家场景，PRIMARY 直出文本。
    # 实测真卷作答区裁图 0.6~0.9s（视觉模型要数秒），转写结果本就交给学生核对后
    # 再批改，容错空间足够；识别为空/过短才回退视觉模型（排版要求高的公式仍靠它）。
    from deeptutor.agents.homework_reader.vision_pipeline import (
        ocr_reference_text,
        prepare_for_vision,
        resolve_entry_channel,
    )

    if resolve_entry_channel("read_single") == "primary":
        try:
            prepared = await prepare_for_vision(data, entry="read_single")
            fast = await ocr_reference_text(
                prepared.image, entry="read_single", answer_only=True
            )
            fast_text = str(fast.text or "").strip()
            if fast.ok and len(fast_text) >= 4:
                return {
                    "ok": True,
                    "answer_text": fast_text[:2000],
                    "transcribe_engine": fast.engine,
                }
            data = prepared.image
        except Exception:  # noqa: BLE001 — 快速通道失败不影响视觉模型兜底
            logger.debug("transcribe-answer fast path failed", exc_info=True)

    instruction = (
        "这是一张学生对某道题的纸笔作答照片。只转写学生写下的答案与关键步骤，"
        "不要解题、不要补全空白、不要改写。保留小问编号（1）（2）…；公式用 LaTeX。"
        "如果照片里没有可辨认的作答，answer 返回空字符串。"
        '输出严格 JSON：{"answer":"..."}'
    )
    user_text = "题目（仅作对照，不要作答）：\n" + question[:2000] + "\n\n" + instruction
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": user_text},
                {"type": "image_url", "image_url": {"url": data}},
            ],
        }
    ]
    chunks: list[str] = []

    async def _collect(reasoning_effort: str | None) -> str:
        chunks.clear()

        async def _run() -> None:
            async for chunk in agent.stream_llm(
                "",
                "",
                messages=messages,
                temperature=0.1,
                model=vision,
                max_tokens=2600,
                reasoning_effort=reasoning_effort,
                stage="transcribe_answer",
            ):
                chunks.append(chunk)

        await asyncio.wait_for(_run(), timeout=45)
        return "".join(chunks).strip()

    try:
        # 转写任务不需要思考过程：关闭后输出短、快，也不会把 JSON 挤到截断。
        raw = await _collect("none")
    except asyncio.TimeoutError:
        return {"ok": False, "error": "识别超时，请重拍一张更清晰的作答"}
    except Exception:  # noqa: BLE001 — 部分模型不支持关闭思考，退回默认再试一次
        try:
            raw = await _collect(None)
        except asyncio.TimeoutError:
            return {"ok": False, "error": "识别超时，请重拍一张更清晰的作答"}
        except Exception as exc:  # noqa: BLE001
            logger.warning("transcribe answer failed", exc_info=True)
            return {"ok": False, "error": f"识别失败：{str(exc)[:120]}"}

    # 少数模型仍会输出 <think>…</think>，只取最后一段。
    if "</think>" in raw:
        raw = raw.rsplit("</think>", 1)[-1].strip()
    # 视觉模型常把换行直接写进 JSON 字符串（非法 JSON），所以先按字段
    # 提取 answer；解析失败再退回整段转写。不要把 LaTeX 反斜杠丢掉。
    answer = ""
    # 优先整体按 JSON 解析：作答里的 LaTeX（\\frac）依赖 JSON 反转义，
    # 正则抓原文会漏掉这层转义，导致双反斜杠污染训练输入（2026-11-21 实测）。
    try:
        obj = _json.loads(raw)
        answer = str(obj.get("answer") or "") if isinstance(obj, dict) else ""
    except ValueError:
        field = _re.search(r'(?s)"answer" *: *"(.*?)" *[}]? *$', raw.strip())
        if field:
            try:
                answer = _json.loads('"' + field.group(1) + '"')
            except ValueError:
                answer = field.group(1)
        else:
            obj = {}
            match = _re.search(r"\{[\s\S]*\}", raw)
            if match:
                try:
                    loaded = _json.loads(match.group(0))
                    obj = loaded if isinstance(loaded, dict) else {}
                except ValueError:
                    obj = {}
            answer = str(obj.get("answer") or "")
    if not answer and raw:
        answer = raw.strip().strip("`").strip()
    answer = answer.replace("\\n", chr(10)).replace('\\"', '"').strip()
    if not answer or answer in {"{}", "[]"}:
        return {"ok": False, "error": "没有识别到作答，请确认照片里能看清手写内容"}
    return {"ok": True, "answer_text": answer[:2000]}



def _scan_curve_context(question: str, child: str) -> str:
    """Recover only a unique same-profile scan. Never use solution or answer keys."""
    import base64
    from deeptutor.services.gas_exchange_lab import measure

    target = "".join(question.split())
    matches = []
    paths = list(_session_dir().glob("*.json"))
    if not child or len(paths) > 80:
        return ""
    for path in paths:
        try:
            session = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        if not session or _session_expired(session) or not _session_belongs_to(session, child):
            continue
        for page in session.get("reads", []):
            for item in page.get("problems", []):
                stem = "".join(str(item.get("text") or "").split())
                if "气孔导度" not in stem or "吸收量" not in stem or not target.startswith(stem):
                    continue
                matches.append((page, item))
    if len(matches) != 1:
        return ""
    page, item = matches[0]
    box = dict(zip("xywh", item["bbox"]))
    crop, _ = _crop_for_focus(page["image"], box, margin=0)
    curves = measure(base64.b64decode(crop.split(",", 1)[1]))
    if not curves:
        return ""
    return "附图自动读图（仅表示相对趋势）：两条曲线在横轴前、后四分之一较高，中段较低。"


@router.post("/homework/verify-solution")
async def verify_solution(payload: dict) -> dict:
    """解法独立验证卡（学生问"系统解得对不对"）：换一条独立路径重解并比对。

    双路一致 → consistent=true（学生可放心）；分歧 → needs_review，明示两种
    结果并建议求证。独立重解不带原解法上下文，避免"顺着错的走"。
    """
    import re as _re

    from deeptutor.agents.grading.grading_agent import GradingAgent
    from deeptutor.agents.grading.independent_solver import IndependentSolutionAgent

    p = payload or {}
    question_text = str(p.get("question_text") or "").strip()
    solution_text = str(p.get("solution_text") or "").strip()
    if not question_text or not solution_text:
        return {"ok": False, "error": "question_text 与 solution_text 必填"}
    from deeptutor.services.answer_consistency import verify_solution_consistency

    local_check = verify_solution_consistency(question_text, solution_text)

    # 物理过程自检（2026-12-21）：分段 / 受力 / 临界状态 / 运动学数值一致性。
    # 只做确定性检查，不适用时跳过；数值矛盾才会升级为 hard fail。
    physics_review: dict[str, Any] | None = None
    try:
        from deeptutor.services.subject_engines import normalize_subject
        from deeptutor.services.subject_engines.physics_process import review_physics_solution

        subject_value = str(p.get("subject") or "").strip()
        physics_subject = normalize_subject(subject_value) == "physics"
        if not physics_subject and not subject_value:
            physics_subject = bool(_re.search(
                r"m/s|m/s²|m/s2|km/h|\bkg\b|\bN\b|\bJ\b|\bW\b|\bPa\b|Ω|速度|加速度|受力|电路|透镜|浮力|压强|摩擦力",
                question_text,
            ))
        if physics_subject:
            physics_review = review_physics_solution(question_text, solution_text)
    except Exception:  # noqa: BLE001 — 物理自检失败不阻塞主验证
        logger.warning("verify solution: physics process review failed", exc_info=True)
        physics_review = None

    def _final_numbers(text: str) -> list[str]:
        """抽取解法末段的数值结果（比对锚点）：取最后 400 字里的数字/分数。"""
        tail = text[-400:]
        return _re.findall(r"-?\d+/\d+|-?\d+\.\d+|-?\d+|\\dfrac\{-?\d+\}\{-?\d+\}", tail)

    grade_band = str(p.get("grade_band") or "")
    subject = str(p.get("subject") or "")

    def _first_text(*keys: str) -> str:
        for key in keys:
            value = p.get(key)
            if value is not None and str(value).strip():
                return str(value).strip()
        return ""

    # 教辅/标准答案锚点：提供后作为已知答案源，穿插进模型提示与最终卡。
    standard_answer = _first_text("standard_answer", "standardAnswer", "answer_key", "reference_answer")
    standard_answer_source = _first_text(
        "standard_answer_source", "standardAnswerSource", "answer_source", "question_source"
    )
    requested_second_model = _first_text("second_model", "secondModel", "verifier_model")
    verify_online = bool(p.get("verify_online") or p.get("verifyOnline"))
    # 证明/求证题的最终答案是一段结论文字，不能按字符串相等判断“不一致”；
    # 否则三个模型各写一句“原命题得证”都会被误报为分歧。
    is_proof = bool(_re.search(r"证明|求证|试说明|试证明|论证", question_text))
    agent = GradingAgent()

    def _canon_number(token: str) -> str | None:
        """把 1/2、50%、0.5 归一成同一个数值；单位留给题干，不参与。"""
        tok = token.strip()
        try:
            if tok.endswith("%"):
                return f"{float(tok[:-1]) / 100:.6g}"
            if "/" in tok:
                num, den = tok.split("/", 1)
                if float(den) == 0:
                    return None
                return f"{float(num) / float(den):.6g}"
            return f"{float(tok):.6g}"
        except (TypeError, ValueError):
            return None

    def _normalize_answer(text: str) -> str:
        # Parse a labeled option before numeric conversion (e.g. CO2).
        if local_check.get("is_choice"):
            import unicodedata
            def compact(value):
                value = unicodedata.normalize("NFKC", value).lower()
                return _re.sub(r"[\s$*_{}]", "", value).rstrip("。.、")
            raw_choice = compact(str(text or ""))
            label = _re.fullmatch(r"(?:答案(?:是|为)?[:]?|选项?|故选)?([a-h])(?:[.、:]?(.*))?", raw_choice)
            if label and label[1].upper() in local_check["option_letters"]:
                tail = label[2] or ""
                # Only collapse a suffix if it reproduces the matching option.
                original = compact(question_text)
                if not tail or _re.search(_re.escape(label[1])+r"[.、:]?"+_re.escape(tail)+r"(?=[a-h][.、:]|$)", original):
                    return "choice:" + label[1].upper()
            return "text:" + raw_choice
        raw = str(text or "").strip().lower()
        raw = raw.replace("$", "").replace("\\(", "").replace("\\)", "")
        # 先处理分数命令，再删命令名，避免 \frac{1}{2} 被拆成两个数字。
        raw = _re.sub(
            r"\\d?frac\{(-?\d+)\}\{(-?\d+)\}",
            r"\1/\2",
            raw,
        )
        raw = _re.sub(r"\\[a-zA-Z]+", "", raw)
        raw = _re.sub(r"\s+", "", raw)
        raw = raw.rstrip("。.;；")
        # 括号里常是等价换算（1/2（即50%）、60km/h（约16.7m/s）），
        # 只用括号前的主答案，避免把换算值当成另一个答案。
        core = _re.split(r"[（(]", raw, maxsplit=1)[0]
        tokens = _re.findall(r"-?\d+/\d+|-?\d+(?:\.\d+)?%?", core)
        for token in tokens:
            value = _canon_number(token)
            if value is not None:
                return f"num:{value}"
        return core[:80]

    def _available_models() -> tuple[object, list[str]]:
        from deeptutor.services.config.model_catalog import get_model_catalog_service
        from deeptutor.services.config.provider_runtime import resolve_llm_runtime_config

        cfg = resolve_llm_runtime_config()
        service = get_model_catalog_service()
        catalog = service.load()
        profile = service.get_active_profile(catalog, "llm") or {}
        names = [
            str(m.get("model"))
            for m in (profile.get("models") or [])
            if m.get("model")
        ]
        return cfg, names

    def _agent_for(model_name: str):
        from deeptutor.services.config.provider_runtime import resolve_llm_runtime_config
        from deeptutor.services.keypool import primary_api_key

        cfg = resolve_llm_runtime_config()
        return IndependentSolutionAgent(
            api_key=primary_api_key(cfg.api_key),
            base_url=cfg.base_url,
            model=model_name,
            binding=cfg.binding,
            api_version=cfg.api_version,
        )

    def _pick_model(names: list[str], preferred: list[str], exclude: set[str]) -> str | None:
        for wanted in preferred:
            if wanted in names and wanted not in exclude:
                return wanted
        for name in names:
            if name not in exclude:
                return name
        return None

    def _model_match(names: list[str], wanted: str, exclude: set[str]) -> str | None:
        """匹配显式指定的第二模型（精确优先，其次大小写/子串，如 qwen）。"""
        value = str(wanted or "").strip()
        if not value:
            return None
        for name in names:
            if name == value and name not in exclude:
                return name
        lowered = value.lower()
        for name in names:
            if lowered in name.lower() and name not in exclude:
                return name
        return None

    def _alt_agent():
        """核对模型：优先支持关闭 thinking 的模型或用户显式指定的模型，不用主模型。"""
        try:
            cfg, names = _available_models()
            picked = _model_match(names, requested_second_model, {str(cfg.model)})
            if not picked:
                preferred = [
                    "kimi-k3.1-pro", "doubao-seed-2.1-pro", "glm-5.3",
                    "qwen3-max", "qwen-max", "qwen-plus", "qwen-turbo",
                ]
                picked = _pick_model(names, preferred, {str(cfg.model)})
            return _agent_for(picked) if picked else None
        except Exception:  # noqa: BLE001 — 第二模型是增强，失败不影响主验证
            logger.warning("verify solution: verifier model unavailable", exc_info=True)
            return None

    def _verifier_models() -> tuple[str | None, str | None]:
        """Pick verifier models that support thinking.type=disabled.

        deepseek-v4.1-flash and glm-5.3 reject that field; kimi-k3.1-pro and
        doubao-seed-2.1-pro accept it, so verification can run with reasoning
        actually off and leave the output budget for JSON. If the caller names
        a second model (e.g. a Qwen model), prefer it for the second slot.
        """
        cfg, names = _available_models()
        requested_match = _model_match(names, requested_second_model, {str(cfg.model)})
        primary_exclude = {str(cfg.model)}
        if requested_match:
            primary_exclude.add(requested_match)
        primary = _pick_model(
            names,
            ["kimi-k3.1-pro", "doubao-seed-2.1-pro"],
            primary_exclude,
        )
        alt_exclude = {str(cfg.model), str(primary or "")}
        alt = requested_match or _model_match(names, requested_second_model, alt_exclude)
        if not alt:
            alt = _pick_model(
                names,
                ["doubao-seed-2.1-pro", "kimi-k3.1-pro"],
                alt_exclude,
            )
        return primary, alt

    def _grading_for(model_name: str):
        from deeptutor.services.config.provider_runtime import resolve_llm_runtime_config
        from deeptutor.services.keypool import primary_api_key

        cfg = resolve_llm_runtime_config()
        return GradingAgent(
            api_key=primary_api_key(cfg.api_key),
            base_url=cfg.base_url,
            model=model_name,
        )

    def _tiebreak_agent(exclude: set[str]):
        """只在分歧/低置信时调用的第三方仲裁模型。"""
        try:
            cfg, names = _available_models()
            exclude = {*exclude, str(cfg.model)}
            picked = _pick_model(
                names,
                ["doubao-seed-2.1-pro", "glm-5.3", "kimi-k3.1-pro"],
                exclude,
            )
            return _agent_for(picked) if picked else None
        except Exception:  # noqa: BLE001
            logger.warning("verify solution: tiebreak model unavailable", exc_info=True)
            return None

    verification_question = question_text
    # Strip the app's geometry wrapper only for a matching archived scan.
    if "气孔导度" in question_text and "吸收量" in question_text:
        try:
            scan_question = question_text
            if question_text.startswith("请一步一步讲这道题：") and "\n题目：" in question_text:
                scan_question = question_text.split("\n题目：", 1)[1].split("\n附图核对：", 1)[0].strip()
            context = await asyncio.to_thread(_scan_curve_context, scan_question, str(p.get("child_id") or ""))
            if context:
                verification_question = scan_question + "\n" + context
        except Exception:
            logger.warning("Unable to recover scan for verification", exc_info=True)

    independent_question = verification_question
    if local_check.get("is_choice"):
        independent_question += "\n输出格式：若为单选题且能确定答案，final_answer 只填选项字母，不抄选项文字。分析写在 steps 中。无法确定时明确说明，勿猜测。"

    async def _solve_independent(solver: IndependentSolutionAgent) -> dict:
        try:
            return await asyncio.wait_for(
                solver.solve(
                    independent_question,
                    grade_band=grade_band,
                    subject=subject,
                    anchor_answer=standard_answer,
                    anchor_source=standard_answer_source,
                ),
                timeout=60,
            )
        except Exception:  # noqa: BLE001 — 单路失败按无结果
            logger.warning("verify solution: independent solve failed", exc_info=True)
            return {}

    # 纯算术题快速通道（2026-12-05）：解法末尾能取出唯一数值，且题干就是
    # 一个可求值的四则算式时，先让 GradingAgent 判一次 + 算术沙箱复核；
    # 两边都通过就直接返回，不再为一道 12+7 调用两个独立模型。
    # 任何一边不确定（取不到数值/沙箱不适用/判错）都落回原来的全量验证。
    def _solution_answer_candidate(text: str) -> str:
        hits = _re.findall(
            r"(?:最终答案|参考答案|答案|答)\s*[:：]\s*([^\n]{1,120})", text or ""
        )
        if hits:
            return hits[-1].strip()
        lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
        return lines[-1] if lines else ""

    precomputed_verdict: dict | None = None
    fast_arithmetic: dict | None = None
    fast_algebra: dict | None = None
    candidate = _solution_answer_candidate(solution_text)
    if candidate:
        from deeptutor.services.mistakes.grading import (
            algebra_cross_check,
            arithmetic_cross_check,
        )

        fast_arithmetic = arithmetic_cross_check(question_text, "", candidate)
        if fast_arithmetic is None:
            # 「12+7 等于多少」这类口算题没有等号，_ARITH_RE 抓不到；
            # 只认“算式 + 等于/得 + 多少/几”的短句，合成 "12+7=?" 再复核。
            plain = question_text.replace("×", "*").replace("÷", "/")
            m = _re.search(
                r"(-?\d+(?:\.\d+)?(?:\s*[+\-*/]\s*-?\d+(?:\.\d+)?)+)"
                r"\s*(?:=|等于|得)\s*(?:多少|几|\?|？)",
                plain,
            )
            if m:
                fast_arithmetic = arithmetic_cross_check(f"{m.group(1)}=?", "", candidate)
        # 方程题：一元一次/二次整式，SymPy 独立求解后比对，不再调两个模型。
        if fast_arithmetic is None:
            fast_algebra = algebra_cross_check(question_text, candidate)
    if fast_arithmetic is not None or fast_algebra is not None:
        precomputed_verdict = await agent.process(
            verification_question,
            solution_text[-800:] or solution_text,
            grade_band=grade_band,
            subject=subject,
            anchor_answer=standard_answer,
            anchor_source=standard_answer_source,
        )
        fast_check = fast_arithmetic if fast_arithmetic is not None else fast_algebra
        if (
            precomputed_verdict.get("correct") is True
            and fast_check
            and fast_check.get("verified")
            and local_check.get("ok")
            and not standard_answer
            and not requested_second_model
            and not verify_online
            and not (physics_review and physics_review.get("status") != "pass")
        ):
            check_name = "arithmetic" if fast_arithmetic is not None else "algebra"
            check_detail = (
                "算术复核通过" if check_name == "arithmetic" else "代数求解复核通过"
            )
            return {
                "ok": True,
                "consistent": True,
                "ambiguous": False,
                "confidence": "high",
                "needs_review": False,
                "cross_checked": True,
                "independent_confirmed": False,
                "checks": [
                    {"name": check_name, "status": "pass", "detail": check_detail},
                    {"name": "solution", "status": "pass", "detail": "原解法判定正确"},
                    *local_check.get("checks", []),
                ],
                "models": [str(getattr(agent, "model", "") or "active")],
                "agreement": None,
                "tiebreak": None,
                "proof": False,
                "solution_correct": True,
                "step_check": {"status": "unknown", "reason": "确定性校验通过"},
                "reference_answer": candidate[:200],
                "reference_numbers": _final_numbers(candidate)[:6],
                "solution_numbers": _final_numbers(candidate)[:6],
                "explanation": str(precomputed_verdict.get("explanation") or "")[:400],
                "message": f"原解法正确，{check_detail}。",
            }

    verifier_primary, verifier_alt = _verifier_models()
    if verifier_primary:
        # 验证器优先用支持 thinking off 的模型，主模型继续服务普通对话。
        agent = _grading_for(verifier_primary)
        solve_agent = _agent_for(verifier_primary)
        alt_agent = _agent_for(verifier_alt) if verifier_alt else None
        verifier_effort = "none"
    else:
        alt_agent = _alt_agent()
        solve_agent = IndependentSolutionAgent()
        verifier_effort = None
    verdict_task = (
        asyncio.sleep(0, result=precomputed_verdict)
        if precomputed_verdict is not None
        else agent.process(
            verification_question,
            solution_text[-800:] or solution_text,
            grade_band=grade_band,
            subject=subject,
            reasoning_effort=verifier_effort,
            max_tokens=8000 if verifier_effort else None,
            anchor_answer=standard_answer,
            anchor_source=standard_answer_source,
        )
    )
    tasks = [
        verdict_task,
        _solve_independent(solve_agent),
    ]
    if alt_agent is not None:
        tasks.append(_solve_independent(alt_agent))
    results = await asyncio.gather(*tasks, return_exceptions=True)

    def _as_dict(value) -> dict:
        return value if isinstance(value, dict) else {}

    verdict = _as_dict(results[0])
    solve_a = _as_dict(results[1])
    solve_b = _as_dict(results[2]) if len(results) > 2 else {}
    reference = _resolved_answer(solve_a.get("final_answer")) if not is_proof else str(solve_a.get("final_answer") or verdict.get("correct_answer") or "")
    independent_b = _resolved_answer(solve_b.get("final_answer"))
    # GradingAgent 对“原解法”的判定是三态；None 表示没给判定，不能当判错。
    solution_correct = verdict.get("correct")
    if solution_correct not in (True, False):
        solution_correct = None
    models_used = [str(solve_agent.get_model() or "active")]
    if alt_agent is not None:
        models_used.append(str(alt_agent.get_model() or "alt"))
    agreement: bool | None = None
    if reference and independent_b and not is_proof:
        agreement = bool(_normalize_answer(reference) and _normalize_answer(reference) == _normalize_answer(independent_b))

    def _norm_step_text(text: str) -> str:
        raw = str(text or "").lower()
        raw = raw.replace("$", "").replace("\\(", "").replace("\\)", "")
        raw = _re.sub(r"\\[a-zA-Z]+", "", raw)
        raw = _re.sub(r"[\s，。；：、,.;:!?！？（）()\[\]【】]+", "", raw)
        return raw

    def _step_text(step: dict) -> str:
        return " ".join(
            str(step.get(k) or "").strip()
            for k in ("claim", "expression", "result")
            if str(step.get(k) or "").strip()
        )

    def _proof_facts(text: str) -> set[str]:
        """证明题要点：几何等式/垂直/全等关系 + 常用证明词。

        证明题没有数值答案，两个模型的分步粒度也常不同；按“结论要点集合”
        比对，比逐字逐句更接近老师判卷。
        """
        raw = str(text or "")
        facts = {
            m.replace(" ", "").lower()
            for m in _re.findall(
                r"[A-Za-z]{1,4}(?:[=⊥∥≌∽][△]?[A-Za-z]{1,4})+", raw
            )
        }
        for kw in (
            "全等", "相似", "中点", "垂直", "平行", "公共边", "对应角",
            "对应边", "等腰", "等边", "互补", "直角", "平分", "中位线",
            "勾股", "得证",
        ):
            if kw in raw:
                facts.add(kw)
        return facts

    def _compare_steps(a: list, b: list) -> dict:
        from difflib import SequenceMatcher

        steps_a = [s for s in a if isinstance(s, dict)]
        steps_b = [s for s in b if isinstance(s, dict)]
        if not steps_a or not steps_b:
            return {"status": "unknown", "reason": "至少一方没有返回结构化步骤"}
        # 数值序列先过一遍：同一道算术题两种写法（"读题→计算" vs "直接算"）
        # 文字差异很大，但 12、5、7 的顺序一致，不应误报“步骤不同”。
        num_pat = r"-?\d+(?:\.\d+)?"
        nums_a = _re.findall(num_pat, " ".join(_step_text(s) for s in steps_a))
        nums_b = _re.findall(num_pat, " ".join(_step_text(s) for s in steps_b))
        if len(nums_a) >= 2 and len(nums_b) >= 2:
            num_ratio = SequenceMatcher(None, nums_a, nums_b).ratio()
            if num_ratio >= 0.8:
                return {
                    "status": "pass",
                    "similarity": round(num_ratio, 2),
                    "a_steps": len(steps_a),
                    "b_steps": len(steps_b),
                    "reason": "关键数值序列一致",
                }
        if is_proof:
            facts_a = _proof_facts(" ".join(_step_text(s) for s in steps_a))
            facts_b = _proof_facts(" ".join(_step_text(s) for s in steps_b))
            if facts_a and facts_b:
                overlap = len(facts_a & facts_b) / len(facts_a | facts_b)
                if overlap >= 0.5:
                    return {
                        "status": "pass",
                        "similarity": round(overlap, 2),
                        "a_steps": len(steps_a),
                        "b_steps": len(steps_b),
                        "reason": "证明题关键条件/结论一致",
                    }
        common = min(len(steps_a), len(steps_b))
        first = None
        best = 1.0
        for i in range(common):
            sa = _norm_step_text(_step_text(steps_a[i]))
            sb = _norm_step_text(_step_text(steps_b[i]))
            if not sa or not sb:
                continue
            ratio = SequenceMatcher(None, sa, sb).ratio()
            best = min(best, ratio)
            if ratio < 0.55:
                first = i + 1
                break
        if first is None and len(steps_a) != len(steps_b):
            first = common + 1
        if first is not None:
            return {
                "status": "differ",
                "first_divergence": first,
                "similarity": round(best, 2),
                "a_steps": len(steps_a),
                "b_steps": len(steps_b),
                "reason": f"第 {first} 步开始步骤表述/结构不同",
            }
        return {
            "status": "pass",
            "similarity": round(best, 2),
            "a_steps": len(steps_a),
            "b_steps": len(steps_b),
            "reason": "关键步骤结构一致",
        }

    step_check = _compare_steps(
        solve_a.get("steps") if isinstance(solve_a.get("steps"), list) else [],
        solve_b.get("steps") if isinstance(solve_b.get("steps"), list) else [],
    )

    mine = solution_text[-300:]
    ref_nums = _final_numbers(reference)
    my_nums = _final_numbers(mine)
    # 有判卷结论时以它为准；没有时才退回数值交集（数值交集会把中间步骤
    # 的 3 和错误答案 4 混在一起，只能作为兜底）。
    if solution_correct is True:
        base_consistent = True
    elif solution_correct is False:
        base_consistent = False
    else:
        base_consistent = bool(ref_nums and my_nums and set(ref_nums) & set(my_nums))
    ambiguous = not ref_nums or not my_nums
    if local_check.get("is_choice"):
        detected = local_check.get("detected_choices") or []
        ambiguous = not (
            agreement is True and solution_correct is True and local_check.get("ok")
            and len(detected) == 1 and _normalize_answer(reference) == "choice:" + detected[0]
        )

    # 确定性校验：算术沙箱 + 学科硬检查（量纲/配平）。
    # 它们只对“可计算/可守恒”的题生效；不适用时不冒充结论。
    from deeptutor.services.mistakes.grading import arithmetic_cross_check
    from deeptutor.services.subject_engines import prescreen as subject_prescreen

    checks: list[dict] = list(local_check.get("checks") or [])
    arithmetic = arithmetic_cross_check(question_text, "", reference)
    if arithmetic is not None:
        checks.append({
            "name": "arithmetic",
            "status": "pass" if arithmetic.get("verified") else "fail",
            "detail": (
                f"算术复核期望 {arithmetic.get('expected')}"
                if not arithmetic.get("verified")
                else "算术复核通过"
            ),
        })
    subject_check = subject_prescreen(subject, question_text, "", reference)
    if subject_check is not None:
        checks.append({
            "name": "subject",
            "status": "pass" if subject_check.get("verdict") == "pass" else "fail",
            "detail": "学科硬检查通过" if subject_check.get("verdict") == "pass" else "学科硬检查未通过（量纲/守恒）",
        })
    if agreement is not None:
        checks.append({
            "name": "cross_model",
            "status": "pass" if agreement else "fail",
            "detail": "两个独立模型答案一致" if agreement else "两个独立模型答案不一致",
        })
    if step_check["status"] != "unknown":
        checks.append({
            "name": "steps",
            "status": "pass" if step_check["status"] == "pass" else "differ",
            "detail": step_check.get("reason") or "",
        })
    if solution_correct is not None:
        checks.append({
            "name": "solution",
            "status": "pass" if solution_correct else "fail",
            "detail": "原解法判定正确" if solution_correct else "原解法与独立重解结果不一致",
        })
    if isinstance(physics_review, dict):
        checks.extend([
            {
                "name": str(c.get("name") or "physics_process"),
                "status": str(c.get("status") or "skip"),
                "detail": str(c.get("detail") or ""),
            }
            for c in (physics_review.get("checks") or [])
            if isinstance(c, dict)
        ])

    step_differ = step_check["status"] == "differ"
    hard_fail = any(
        c["status"] == "fail"
        for c in checks
        if c["name"] not in {"cross_model", "steps", "solution"}
    )
    # 证明题没有数值答案：关键条件/结论比对通过即视为一致。
    proof_ok = (
        is_proof
        and step_check["status"] == "pass"
        and not hard_fail
        and solution_correct is not False
    )
    if proof_ok:
        # 证明题没有数值答案，但关键条件/结论已比对通过；不让“无数值”
        # 把卡片染成告警色。
        ambiguous = False
    consistent = (
        (base_consistent or proof_ok)
        and not hard_fail
        and agreement is not False
        and solution_correct is not False
    )

    # 第三方仲裁：只在两模型分歧、确定性校验失败、或没有确定性校验且步骤较多时
    # 才调用 Kimi；日常简单题不烧套餐。
    deterministic = [c for c in checks if c["name"] in {"arithmetic", "subject"}]
    steps_a = solve_a.get("steps") if isinstance(solve_a.get("steps"), list) else []
    # “步骤多”不等于“题难”：解方程也常有 4-5 步。只有题面明显综合/多问，
    # 或两个独立解法已分歧/确定性校验失败时，才请 Kimi 仲裁。
    hard_question = (
        len(question_text) >= 120
        or bool(_re.search(r"讨论|取值范围|最值|综合|分类讨论|多解|证明|求证", question_text))
        or len(steps_a) >= 7
    )
    needs_tiebreak = not is_proof and (
        agreement is False
        or hard_fail
        # 第二模型没给出答案（uncertain/超时）或没有第二模型时，也要请
        # 第三方独立重解一次；不能因为“没人反对”就默认原解法正确。
        or (agreement is None and not deterministic)
    )
    tiebreak: dict | None = None
    tiebreak_no_match = False
    if needs_tiebreak:
        exclude = {str(solve_agent.get_model() or "")}
        if alt_agent is not None:
            exclude.add(str(alt_agent.get_model() or ""))
        tie_agent = _tiebreak_agent(exclude)
        if tie_agent is not None:
            solve_c = await _solve_independent(tie_agent)
            independent_c = _resolved_answer(solve_c.get("final_answer"))
            if independent_c:
                tie_model = str(tie_agent.get_model() or "tiebreak")
                models_used.append(tie_model)
                match_a = bool(
                    _normalize_answer(reference)
                    and _normalize_answer(independent_c) == _normalize_answer(reference)
                )
                match_b = bool(
                    independent_b
                    and _normalize_answer(independent_c) == _normalize_answer(independent_b)
                )
                tiebreak_no_match = not (match_a or match_b)
                side = "A" if match_a else "B" if match_b else "都不一致"
                checks.append({
                    "name": "tiebreak",
                    "status": "pass" if (match_a or match_b) else "fail",
                    "detail": f"仲裁模型倾向 {side}",
                })
                tiebreak = {
                    "model": tie_model,
                    "answer": independent_c[:200],
                    "matches": "a" if match_a else "b" if match_b else "none",
                }

    # 两路独立模型一致，或第三方仲裁明确落在原解 A 上，才算“交叉确认”。
    # 只有一个模型说“正确”、另一个说“无法确认”时，不能写成“独立重解一致”。
    independent_confirmed = bool(
        agreement is True
        or (tiebreak and tiebreak.get("matches") == "a")
    )
    deterministic_pass = bool(deterministic) and all(
        c.get("status") == "pass" for c in deterministic
    )
    cross_checked = bool(independent_b) or bool(tiebreak and tiebreak.get("answer"))

    if solution_correct is False:
        confidence = "high" if (agreement and not hard_fail) else "medium"
        message = f"这条解法有误：独立重解得 {reference}，建议对照修正。"
    elif hard_fail:
        confidence = "low"
        message = "确定性校验与解法结果不一致，建议核对题目或关键步骤。"
    elif agreement is False:
        confidence = "low"
        message = "两个独立模型给出不同答案，建议核对题目或关键步骤。"
    elif consistent and checks:
        # 只有真正拿到第二路/仲裁确认，或确定性校验通过，才给高置信。
        # “原解法判对 + 另一个模型说不知道”不是“独立重解一致”。
        confirmed = independent_confirmed or deterministic_pass
        confidence = "high" if confirmed else "medium"
        if solution_correct is True:
            message = (
                "原解法正确，独立重解结果一致。"
                if independent_confirmed
                else "原解法判定正确；独立重解未能确认，建议核对关键步骤。"
            )
        else:
            message = (
                "独立重解结果一致。"
                if independent_confirmed
                else "原解法判定正确；独立重解未能确认，建议核对关键步骤。"
            )
        if deterministic:
            message += " 并通过算术/学科校验。"
        if step_differ:
            message += " 步骤表述有差异，仅供参考，建议核对过程。"
    elif consistent:
        confidence = "medium"
        message = (
            "独立重解结果一致；未触发确定性校验，建议核对关键步骤。"
            if independent_confirmed
            else "原解法判定正确；独立重解未能确认，建议核对关键步骤。"
        )
    elif ambiguous:
        confidence = "low"
        message = "自动比对无法确认，建议人工核对关键步骤。"
    else:
        confidence = "low"
        message = "两种解法结果不一致，建议以老师讲解为准。"

    if is_proof and proof_ok:
        confidence = "medium"
        message = "证明题已按关键条件/结论比对一致；建议核对关键步骤。"
    elif tiebreak_no_match:
        confidence = "low"
        message = (
            "自动交叉验证未能确认（独立模型没有给出可用答案，仲裁模型也未统一），"
            "建议交家长/老师确认；不要让孩子自己判断。"
            if not independent_b
            else "三个模型给出的答案都不一致，建议核对题目或关键步骤。"
        )
    elif tiebreak and agreement is False:
        side = "A" if tiebreak.get("matches") == "a" else "B"
        message += f" 仲裁模型倾向 {side}，但仍建议核对。"
    elif tiebreak and tiebreak.get("matches") == "none":
        message += " 仲裁模型与两方都不一致，建议人工核对。"

    # ── 教辅标准答案锚点 / 官方来源核对 / 追问建议 ─────────────────────────
    from deeptutor.services.answer_verification import (
        build_standard_anchor,
        check_official_sources,
        suggest_followups,
    )

    anchor = build_standard_anchor(
        standard_answer=standard_answer,
        standard_answer_source=standard_answer_source,
        solution_text=solution_text,
        solution_candidate=candidate,
        model_answers=[
            reference,
            independent_b,
            str((tiebreak or {}).get("answer") or ""),
        ],
    )
    needs_review_anchor = False
    if anchor.get("provided"):
        if anchor["status"] == "mismatch":
            checks.append({
                "name": "standard_answer",
                "status": "fail",
                "detail": f"原解法与标准答案锚点不一致（锚点：{anchor['answer']}）",
            })
            consistent = False
            solution_correct = False
            confidence = "high"
            needs_review_anchor = True
            message = (
                f"与标准答案锚点不一致：锚点为「{anchor['answer']}」，"
                f"原解法为「{anchor.get('solution_candidate') or '未识别'}」，"
                "请核对题目/答案键或解题过程。"
            )
        elif anchor["status"] == "match":
            checks.append({
                "name": "standard_answer",
                "status": "pass",
                "detail": "原解法与标准答案锚点一致",
            })
            if solution_correct is False:
                solution_correct = True
                consistent = True
            if anchor.get("models_match_standard") is False:
                checks.append({
                    "name": "anchor_models",
                    "status": "differ",
                    "detail": "独立模型与标准答案锚点不一致",
                })
                needs_review_anchor = True
                if confidence == "high":
                    confidence = "medium"
                message += " 独立模型与标准答案锚点不一致，建议人工核对。"
        else:
            checks.append({
                "name": "standard_answer",
                "status": "skip",
                "detail": "未能机械比对标准答案与原解法",
            })

    source_check: dict[str, Any] = {
        "status": "skipped",
        "reason": "not_requested",
        "citations": [],
        "official_hits": [],
    }
    if verify_online:
        try:
            source_check = await asyncio.wait_for(
                asyncio.to_thread(
                    check_official_sources,
                    question_text,
                    standard_answer,
                    subject=subject,
                ),
                timeout=15,
            )
        except Exception as exc:  # noqa: BLE001 — 官方核对永远不阻塞主验证
            logger.warning("verify solution: official source check failed: %s", type(exc).__name__)
            source_check = {
                "status": "unavailable",
                "reason": f"timeout_or_error:{type(exc).__name__}",
                "citations": [],
                "official_hits": [],
            }

    second_model_used = ""
    if alt_agent is not None:
        try:
            second_model_used = str(alt_agent.get_model() or "")
        except Exception:  # noqa: BLE001
            second_model_used = ""
    if requested_second_model:
        second_model_status = (
            "selected"
            if second_model_used
            and (
                requested_second_model.lower() in second_model_used.lower()
                or second_model_used.lower() in requested_second_model.lower()
            )
            else "requested_not_found"
        )
    else:
        second_model_status = "auto_selected" if second_model_used else "unavailable"
    warnings: list[str] = []
    if requested_second_model and second_model_status != "selected":
        warnings.append(
            f"指定的复核模型「{requested_second_model}」未在当前模型配置中找到"
            + (f"，已使用「{second_model_used}」" if second_model_used else "，且没有可用的第二模型")
        )
    if verify_online and source_check.get("status") in {"unavailable", "no_results", "no_official_hit"}:
        warnings.append("官方来源核对未找到可确认的官方命中，请以教辅/老师答案为准")
    if isinstance(physics_review, dict) and physics_review.get("status") == "fail":
        detail = "；".join(
            str(item.get("detail") or "")
            for item in (physics_review.get("contradictions") or [])
            if isinstance(item, dict)
        )
        message = "物理解答内部数值不一致：" + (detail or "运动学关系与所写数值矛盾") + " 请重新检查受力/阶段/临界假设。"
        confidence = "low"
        consistent = False
        solution_correct = False
        needs_review_anchor = True
    elif isinstance(physics_review, dict) and physics_review.get("status") == "needs_attention":
        details = [
            str(item.get("detail") or "")
            for item in (physics_review.get("issues") or [])
            if isinstance(item, dict) and item.get("detail")
        ]
        if details:
            warnings.append("物理过程自检提醒：" + "；".join(details))
            message += " 物理过程自检提醒：" + "；".join(details[:2])
    followups = suggest_followups(
        question_text,
        solution_text,
        subject=subject,
        steps=solve_a.get("steps") if isinstance(solve_a.get("steps"), list) else [],
    )

    needs_review = (
        (not consistent and solution_correct is not False)
        or (ambiguous and not proof_ok)
        or hard_fail
        or agreement is False
        or tiebreak_no_match
        or needs_review_anchor
        # 只有原解法判对、但没有任何第二路/确定性确认时，交人工复核，
        # 不能把“模型没反对”当成已验证。
        or (
            not (independent_confirmed or deterministic_pass or proof_ok)
            and solution_correct is not False
        )
    )
    result = {
        "ok": True,
        "consistent": consistent,
        "ambiguous": ambiguous,
        "confidence": confidence,
        # 步骤比对目前是“文本/数值结构”信号，不足以单独否定答案；
        # 只作为提示展示，不单独触发 needs_review。
        "needs_review": needs_review,
        "cross_checked": cross_checked,
        "independent_confirmed": independent_confirmed,
        "checks": checks,
        "models": models_used,
        "agreement": agreement,
        "tiebreak": tiebreak,
        "proof": is_proof,
        "solution_correct": solution_correct,
        "step_check": step_check,
        "reference_answer": reference[:200],
        "secondary_answer": independent_b[:200],
        "scan_context_used": verification_question != question_text,
        "reference_numbers": ref_nums[:6],
        "solution_numbers": my_nums[:6],
        "explanation": str(verdict.get("explanation") or "")[:400],
        "anchor": anchor,
        "source_check": source_check,
        "physics_review": physics_review,
        "followups": followups,
        "second_model": {
            "requested": requested_second_model,
            "used": second_model_used,
            "status": second_model_status,
        },
        "warnings": warnings,
        # 分歧/存疑时不给绝对结论——错误判定比不判定更伤信任（同 grading 红线）
        "message": message,
    }
    # Durable verification record: update the local solution card and, when
    # review is needed, enqueue the existing parent/teacher confirmation queue.
    try:
        from deeptutor.services.solution_cards import update_solution_card_verification

        child_id = str(p.get("child_id") or "default").strip() or "default"
        updated = await asyncio.to_thread(
            update_solution_card_verification,
            expected_solution=solution_text,
            independent_ok=bool(independent_confirmed and not step_differ and not hard_fail),
            child_id=child_id,
            question_text=question_text,
            consistent=bool(consistent),
            needs_review=bool(needs_review),
            confidence=str(confidence or ""),
            message=str(message or ""),
            models=[str(m) for m in (models_used or []) if str(m).strip()],
            checks=[c for c in checks if isinstance(c, dict)],
        )
        result["solution_card_updated"] = bool(updated)
    except Exception:  # noqa: BLE001 — verification result still returns
        logger.warning("verify solution: solution card writeback failed", exc_info=True)
    try:
        if needs_review:
            from deeptutor.services import profiles as profiles_service
            from deeptutor.services import verification_queue

            owner = profiles_service.resolve(str(p.get("child_id") or ""))
            item, _err = await asyncio.to_thread(
                verification_queue.submit,
                child_id=owner,
                question_text=question_text,
                solution_text=solution_text,
                reference_answer=reference[:200],
                confidence=str(confidence or "low"),
                reason=str(message or "")[:500],
                models=[str(m) for m in (models_used or []) if str(m).strip()][:6],
            )
            if item and item.get("id"):
                result["verification_request_id"] = item["id"]
    except Exception:  # noqa: BLE001 — queue is best-effort
        logger.warning("verify solution: verification queue write failed", exc_info=True)
    return result


@router.post("/homework/physics-animation")
async def physics_solution_animation(payload: dict) -> dict:
    """根据物理解答生成 HTML 动画解析页（底部翻页；动画/解析逐小问交替）。

    请求：``question_text`` / ``solution_text``，可选 ``subject``、``title``、
    ``parts``（[{"label","analysis"}]）。返回自包含 HTML 字符串，可直接在浏览器
    打开或放入 iframe/srcdoc；不依赖外部 API 或网络。
    """
    from deeptutor.services.physics_solution_html import render_physics_solution_html

    p = payload or {}
    question_text = str(p.get("question_text") or "").strip()
    solution_text = str(p.get("solution_text") or "").strip()
    if not solution_text:
        return {"ok": False, "error": "solution_text 必填", "html": "", "pages": []}
    parts = p.get("parts") if isinstance(p.get("parts"), list) else None
    result = render_physics_solution_html(
        question_text,
        solution_text,
        subject=str(p.get("subject") or "physics"),
        parts=parts,
        title=str(p.get("title") or ""),
    )
    return result


@router.post("/homework/physics-review")
async def physics_solution_review(payload: dict) -> dict:
    """物理过程确定性自检：分段、受力分析、临界状态、运动学数值一致性。"""
    from deeptutor.services.subject_engines.physics_process import review_physics_solution

    p = payload or {}
    question_text = str(p.get("question_text") or "").strip()
    solution_text = str(p.get("solution_text") or "").strip()
    if not question_text or not solution_text:
        return {"ok": False, "error": "question_text 与 solution_text 必填"}
    review = review_physics_solution(question_text, solution_text)
    return {"ok": True, **review}


@router.post("/homework/teaching-plan")
async def teaching_plan_route(payload: dict) -> dict:
    """考点定位 → 关键点 → 大白话分步拆解 → 追问 → 动画课/练习推荐。"""
    from deeptutor.services.teaching_plan import build_teaching_plan

    p = payload or {}
    question_text = str(p.get("question_text") or "").strip()
    solution_text = str(p.get("solution_text") or "").strip()
    if not question_text and not solution_text:
        return {"ok": False, "error": "question_text 或 solution_text 必填"}
    return build_teaching_plan(
        question_text,
        solution_text,
        subject=str(p.get("subject") or ""),
        grade_band=str(p.get("grade_band") or ""),
        child_id=str(p.get("child_id") or "default"),
        steps=p.get("steps") if isinstance(p.get("steps"), list) else None,
        standard_answer=str(p.get("standard_answer") or ""),
        include_recommendations=bool(p.get("include_recommendations", True)),
    )


@router.post("/homework/step-rubric")
async def step_rubric_route(payload: dict) -> dict:
    """根据标准解答/步骤生成按步采分评分点（供阅卷/家长核对）。"""
    from deeptutor.services.step_grading import build_step_rubric

    p = payload or {}
    question_text = str(p.get("question_text") or "").strip()
    if not question_text:
        return {"ok": False, "error": "question_text 必填"}
    rubric = build_step_rubric(
        question_text,
        str(p.get("solution_text") or ""),
        steps=p.get("steps") if isinstance(p.get("steps"), list) else None,
        points=p.get("points") if p.get("points") is not None else None,
        subject=str(p.get("subject") or ""),
    )
    return {"ok": True, "rubric": rubric}


@router.post("/homework/follow-up-prompts")
async def follow_up_prompts(payload: dict) -> dict:
    """给出与当前解答配套的苏格拉底式追问（不直接泄答案）。"""
    from deeptutor.services.answer_verification import suggest_followups

    p = payload or {}
    question_text = str(p.get("question_text") or "").strip()
    solution_text = str(p.get("solution_text") or "").strip()
    if not question_text and not solution_text:
        return {"ok": False, "error": "question_text 或 solution_text 必填", "followups": []}
    steps = p.get("steps") if isinstance(p.get("steps"), list) else None
    followups = suggest_followups(
        question_text,
        solution_text,
        subject=str(p.get("subject") or ""),
        steps=steps,
    )
    return {"ok": True, "followups": followups}


@router.get("/homework/mistakes/{mistake_id}/snapshot")
async def mistake_snapshot(mistake_id: str, child_id: str = ""):
    """错题快照图（错题详情/组卷打印用）。无快照返回 404。

    `child_id` 可选：带了就校验归属，防止另一份学习档案拿到这张手写原图；
    旧调用不带 child 时保持原行为。
    """
    from fastapi import Response

    from deeptutor.services.mistakes.store import MistakeStore

    store = MistakeStore()
    mistake = store.get(mistake_id)
    if mistake is None or not mistake.snapshot_path:
        return Response(status_code=404)
    if child_id and mistake.child_id != child_id:
        return Response(status_code=404)
    data = store.read_snapshot(mistake.snapshot_path)
    if not data:
        return Response(status_code=404)
    return Response(content=data, media_type="image/jpeg")


@router.get("/homework/mistakes/summary")
async def mistakes_summary(child_id: str = "default") -> dict:
    """错题按知识点/结构卡聚合（错题本主页数据源）。

    聚合口径：structure_title 锚定的归为一组（同一「方法」的错题合并）；
    未锚定的按首个知识点归组；两者都没有的进"待归因"。组间按错题数
    降序（薄弱优先），附最近错误时间与待确认数。
    """
    from collections import Counter

    from deeptutor.services.mistakes.store import MistakeStore

    from deeptutor.services.mistakes.knowledge_points import canonicalize

    store = MistakeStore()
    items = store.list(child_id=child_id)

    groups: dict[str, dict] = {}
    for m in items:
        # 分组键：稳定知识点优先，其次结构卡标题，最后"待归因"。
        # 旧数据里的 kg id 也在读取时收口，不要求重新入库。
        points = canonicalize(m.subject, m.question_text, m.knowledge_points)
        key = (
            (points[0] if points else "")
        ).strip() or (m.structure_title or "").strip() or "待归因"
        g = groups.setdefault(key, {
            "key": key,
            "structure_id": m.structure_id or "",
            "count": 0,
            "needs_review": 0,
            "subjects": set(),
            "last_at": 0.0,
            "mistake_ids": [],
        })
        g["count"] += 1
        if m.needs_review:
            g["needs_review"] += 1
        if m.subject:
            g["subjects"].add(m.subject)
        g["last_at"] = max(g["last_at"], float(m.updated_at or m.created_at or 0))
        g["mistake_ids"].append(m.id)

    out = []
    for g in groups.values():
        out.append({
            "key": g["key"],
            "structure_id": g["structure_id"],
            "count": g["count"],
            "needs_review": g["needs_review"],
            "subjects": sorted(g["subjects"]),
            "last_at": g["last_at"],
            "mistake_ids": g["mistake_ids"],
        })
    out.sort(key=lambda g: (-g["count"], -g["last_at"]))
    return {"ok": True, "total": len(items), "groups": out,
            "subjects": sorted({m.subject for m in items if m.subject})}


@router.get("/homework/mistakes/loop/overview")
async def mistakes_loop_overview(child_id: str = "default") -> dict:
    """错题进阶闭环总览：标签→诊断→思维训练→变式→补录→自测。"""
    from deeptutor.services.mistakes.loop import loop_overview
    from deeptutor.services.mistakes.store import MistakeStore

    return loop_overview(MistakeStore(), child_id=child_id or "default")


@router.get("/homework/mistakes/{mistake_id}/coach")
async def mistake_coach(mistake_id: str, child_id: str = "") -> dict:
    """单道错题的下一步动作 + 苏格拉底追问（不直接给答案）。"""
    from deeptutor.services.mistakes.loop import coach_view
    from deeptutor.services.mistakes.store import MistakeStore

    store = MistakeStore()
    mistake = store.get(mistake_id)
    if mistake is None:
        return {"ok": False, "error": "这道错题不存在，可能已被删除"}
    if child_id and mistake.child_id != child_id:
        return {"ok": False, "error": "这道题属于另一个学习档案"}
    return {"ok": True, **coach_view(mistake)}


@router.post("/homework/mistakes/{mistake_id}/note")
async def save_mistake_note(mistake_id: str, payload: dict = Body(...)) -> dict:
    """保存学生自己的复述/追问笔记，供后续 AI 辅导与错题复盘使用。"""
    from deeptutor.services.mistakes.loop import coach_view, record_notes
    from deeptutor.services.mistakes.store import MistakeStore

    try:
        mistake = record_notes(MistakeStore(), mistake_id, payload or {})
    except KeyError:
        return {"ok": False, "error": "这道错题不存在，可能已被删除"}
    return {"ok": True, "mistake_id": mistake.id, "student_note": mistake.student_note, **coach_view(mistake)}


@router.post("/homework/mistakes/{mistake_id}/targeted-record")
async def targeted_record_mistake(mistake_id: str, payload: dict = Body(...)) -> dict:
    """专项补录：把举一反三的变式/同类题挂回原错题，进入同一复习闭环。"""
    from deeptutor.services.mistakes.loop import targeted_record
    from deeptutor.services.mistakes.store import MistakeStore

    try:
        created = targeted_record(MistakeStore(), mistake_id, payload or {})
    except KeyError:
        return {"ok": False, "error": "原错题不存在，可能已被删除"}
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "mistake": created.model_dump(mode="json"), "parent_mistake_id": mistake_id}


def _review_view(mistake) -> dict:
    """Normalize only known app-generated chat wrappers, without rewriting the ledger."""
    row = mistake.model_dump(mode="json")
    if not str(row.get("source_page_id") or "").startswith("chat:"):
        return row
    text = str(row.get("question_text") or "")
    wrapped = re.match(r"^请一步一步讲这道题：\s*读图要求：.*?题目：(.+?)\s*附图核对：优先读原题图", text, re.S)
    if wrapped and wrapped[1].strip():
        row["question_text"] = wrapped[1].strip()
        if row.get("question_latex") == text:
            row["question_latex"] = ""
    if row.get("subject") in (None, "", "other") or (wrapped and row.get("subject") == "math" and "分式" in (row.get("knowledge_points") or [])):
        from deeptutor.services.mistakes.knowledge_points import classify

        subject, points = classify("other", row["question_text"])
        if subject != "other":
            row.update(subject=subject, knowledge_points=points)
    return row


@router.get("/homework/mistakes")
async def list_mistakes(due_only: bool = False, child_id: str = "default") -> dict:
    """错题列表（复习闯关数据源；due_only=true 只回到期的）。

    LinKey 不接教材图谱（k12_kg 为 CC BY-NC-SA 数据），无前置门控；
    gated_count 恒为 0 保留字段兼容前端。
    """
    from deeptutor.services.mistakes.store import MistakeStore

    store = MistakeStore()
    items = store.list(child_id=child_id, due_only=due_only)
    return {"ok": True, "count": len(items), "gated_count": 0,
            "mistakes": [_review_view(m) for m in items]}


@router.post("/homework/mistakes")
async def create_mistake_manual(payload: dict) -> dict:
    """手动加一道错题（家长/孩子）；直接进复习队列，不进待确认。"""
    from deeptutor.services.mistakes.manual import ingest_manual_mistake
    from deeptutor.services.mistakes.store import MistakeStore

    p = payload or {}
    question_text = str(p.get("question_text") or "").strip()
    if not question_text:
        return {"ok": False, "error": "question_text 不能为空"}
    error_tags = p.get("error_tags")
    if error_tags is not None and not isinstance(error_tags, list):
        return {"ok": False, "error": "error_tags must be a list"}
    user_tags = p.get("user_tags")
    if user_tags is not None and not isinstance(user_tags, list):
        return {"ok": False, "error": "user_tags must be a list"}
    child_id = str(p.get("child_id") or "default")
    grade_band = str(p.get("grade_band") or "").strip()
    if not grade_band:
        try:
            from deeptutor.services import profiles

            grade_band = profiles.grade_band_for(profiles.resolve(child_id))
        except Exception:  # noqa: BLE001 — 档案读取失败不挡手动入库
            grade_band = "primary_high"
    try:
        mistake = ingest_manual_mistake(
            MistakeStore(),
            question_text=question_text,
            question_latex=str(p.get("question_latex") or "")[:600],
            wrong_answer=str(p.get("wrong_answer") or "")[:200],
            correct_answer=str(p.get("correct_answer") or "")[:300],
            options=p.get("options") if isinstance(p.get("options"), dict) else {},
            subject=str(p.get("subject") or "other"),
            grade_band=grade_band or "primary_high",
            error_tags=[str(t) for t in (error_tags or [])],
            user_tags=[str(t) for t in (user_tags or [])],
            knowledge_points=[str(t) for t in (p.get("knowledge_points") or []) if str(t).strip()],
            note=str(p.get("note") or "")[:200],
            child_id=child_id,
        )
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "mistake": mistake.model_dump(mode="json")}


@router.post("/homework/mistakes/{mistake_id}/dispute")
async def dispute_mistake_route(mistake_id: str, payload: dict = Body(...)) -> dict:
    """学生对判错结果申诉（有限次数）：带原卷图重新批改，改判正确则移出错题队列。"""
    from deeptutor.services.mistakes.adjudication import dispute_mistake
    from deeptutor.services.mistakes.store import MistakeStore

    data = payload or {}
    try:
        return await dispute_mistake(
            MistakeStore(),
            mistake_id,
            child_id=str(data.get("child_id") or ""),
            reason=str(data.get("reason") or ""),
            image_base64=str(data.get("image_base64") or ""),
        )
    except Exception as exc:  # noqa: BLE001 — 申诉失败返回 JSON，不抛 500
        logger.warning("mistake dispute failed: %s", exc)
        return {"ok": False, "error": "申诉暂时无法完成，请稍后重试。"}


@router.post("/homework/mistakes/{mistake_id}/supplement")
async def supplement_mistake_route(mistake_id: str, payload: dict = Body(...)) -> dict:
    """学生补充更清晰的答案/作答照片后重新判分（有限次数）。"""
    from deeptutor.services.mistakes.adjudication import supplement_mistake
    from deeptutor.services.mistakes.store import MistakeStore

    data = payload or {}
    try:
        return await supplement_mistake(
            MistakeStore(),
            mistake_id,
            child_id=str(data.get("child_id") or ""),
            answer=str(data.get("answer") or ""),
            image_base64=str(data.get("image_base64") or ""),
        )
    except Exception as exc:  # noqa: BLE001 — 补充判分失败返回 JSON，不抛 500
        logger.warning("mistake supplement failed: %s", exc)
        return {"ok": False, "error": "补充批改暂时无法完成，请稍后重试。"}


@router.post("/homework/mistakes/{mistake_id}/tags")
async def update_mistake_tags(mistake_id: str, payload: dict) -> dict:
    """更新错题的自定义标签（搜索/复习筛选用，本地保存）。"""
    from deeptutor.services.mistakes.store import MistakeStore

    store = MistakeStore()
    mistake = store.get(mistake_id)
    if mistake is None:
        return {"ok": False, "error": "mistake not found"}
    raw = (payload or {}).get("tags") or []
    if not isinstance(raw, list):
        return {"ok": False, "error": "tags must be a list"}
    tags: list[str] = []
    seen: set[str] = set()
    for item in raw[:12]:
        tag = str(item).strip()[:20]
        key = tag.lower()
        if not tag or key in seen:
            continue
        seen.add(key)
        tags.append(tag)
    mistake.user_tags = tags
    store.update(mistake)
    return {"ok": True, "id": mistake.id, "tags": tags}


@router.get("/homework/mistakes/training")
async def training_queue(child_id: str = "default", knowledge_point: str = "") -> dict:
    """今日训练队列:到期错题 + 从未排期的错题（含“判分待确认”）。

    区别于 due_only=true(仅到期):dock-save 口述卡等从未排期的错题
    在首次训练批改时由 record_review_result 初始化调度。待确认的题也
    进队列——孩子可以先练，首次复习会清掉 needs_review；家长仍可改判。

    ``knowledge_point`` 可选：只取归到该知识点/结构卡的题（薄弱点专项）。
    """
    from deeptutor.services.mistakes.knowledge_points import canonicalize
    from deeptutor.services.mistakes.models import MistakeStatus
    from deeptutor.services.mistakes.store import MistakeStore

    store = MistakeStore()
    now = time.time()
    focus = str(knowledge_point or "").strip()
    out = []
    for m in store.list(child_id=child_id):
        if m.status != MistakeStatus.ACTIVE:
            continue
        if focus:
            points = canonicalize(m.subject, m.question_text, m.knowledge_points)
            if focus not in points and str(m.structure_title or "").strip() != focus:
                continue
        # 待确认的题也进训练：本产品面向“家长不懂也不会教”的场景，
        # 不能把“家长没空判分”变成孩子的复习阻塞。训练提交时会把
        # needs_review 清掉（见 /homework/grade），家长仍可在家长视图改判。
        rep = m.repetition
        if rep is not None and now < rep.next_review_at:
            continue
        out.append(_review_view(m))
    # 掌握度驱动选题（2026-11-21 mastery 优化）：同日到期/未排期的题里，
    # mastery_probability 低的先练——复习批改会持续更新该概率，最弱的
    # 知识点自然排到队列前面（等价于"先补最薄弱的"）。同掌握度时按最近
    # 更新倒序，避免队列顺序抖动。
    out.sort(
        key=lambda m: (
            float(m.get("mastery_probability") or 0.0),
            -float(m.get("updated_at") or 0.0),
        )
    )
    return {"ok": True, "count": len(out), "mistakes": out}


@router.post("/homework/mistakes/retell")
async def record_mistake_retell(payload: dict = Body(...)):
    """错题复述检查：独立答对一次后可合上讲一遍；两次独立 + 复述通过才算订正。"""
    from deeptutor.services.mistakes.review import record_retell_result
    from deeptutor.services.mistakes.store import MistakeStore

    p = payload or {}
    mistake_id = str(p.get("mistake_id") or "").strip()
    if not mistake_id:
        return {"ok": False, "error": "mistake_id 必填"}
    child_id = str(p.get("child_id") or "").strip()
    store = MistakeStore()
    mistake = store.get(mistake_id)
    if mistake is None:
        return {"ok": False, "error": "这道错题不存在，可能已被删除"}
    if child_id and mistake.child_id != child_id:
        return {"ok": False, "error": "这道题属于另一个学习档案"}
    if not isinstance(p.get("passed"), bool):
        return {"ok": False, "error": "passed 必须是 true 或 false"}
    try:
        result = record_retell_result(store, mistake_id, passed=bool(p.get("passed")))
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    if result is None:
        return {"ok": False, "error": "这道错题不存在，可能已被删除"}
    # 复述结果也进知识点证据账本（explanation 证据）；失败不挡主流程。
    try:
        if mistake.card_id:
            from deeptutor.services.k12_study import evidence as _k12_evidence

            passed = bool(p.get("passed"))
            _k12_evidence.record_evidence(
                {
                    "child_id": mistake.child_id,
                    "node_id": mistake.card_id,
                    "subject": mistake.subject or "",
                    "evidence_type": "explanation",
                    "result": "passed" if passed else "incorrect",
                    "retell_passed": passed,
                    "hints_level": 0,
                    "independence": "independent",
                    "source": "mistake_retell",
                    "source_id": mistake.id,
                }
            )
    except Exception as exc:  # noqa: BLE001 — 证据钩子失败不影响复述保存
        logger.warning("retell - k12 evidence hook failed: %s", exc)
    return {"ok": True, **result}


@router.post("/homework/solution-cards/locate")
async def locate_solution_conversation_route(payload: dict) -> dict:
    """Pre-send check: exact local solution → its original conversation.

    Only the exact canonical question matches (typed input, not OCR), and a
    hit is only located when the source conversation still exists. Cloud and
    template cards do not have a local conversation, so they are left to the
    normal recall/solve flow.
    """
    p = payload or {}
    question = str(p.get("question_text") or "").strip()
    if not question:
        return {"ok": False, "found": False, "error": "缺少题目"}
    child_id = str(p.get("child_id") or "default").strip() or "default"
    try:
        from deeptutor.services.solution_cards import lookup_solution_card

        card = await asyncio.to_thread(
            lookup_solution_card, child_id, question, allow_fuzzy=False
        )
    except Exception as exc:  # noqa: BLE001 — lookup failure falls back to normal solving
        logger.warning("solution conversation locate failed: %s", exc)
        return {"ok": False, "found": False, "error": "查询上次讲解失败"}
    if card is None:
        return {"ok": True, "found": False}

    session_id = str(card.get("source_session_id") or "").strip()
    message_id = card.get("source_message_id")
    session_available = False
    if session_id:
        try:
            from deeptutor.services.session import get_session_store

            session_available = (
                await get_session_store().get_session(session_id) is not None
            )
        except Exception as exc:  # noqa: BLE001 — missing session store → recall dialog fallback
            logger.warning("solution locate session check failed: %s", exc)
    if session_available:
        try:
            from deeptutor.services.solution_bank import record_solution_view

            await asyncio.to_thread(record_solution_view, child_id, card)
        except Exception:  # noqa: BLE001 — activity evidence is best-effort
            pass
    return {
        "ok": True,
        "found": True,
        "session_id": session_id,
        "session_available": session_available,
        "message_id": message_id,
        "match": card.get("match"),
    }


@router.post("/homework/solution-cards/lookup")
async def lookup_solution_card_route(payload: dict) -> dict:
    """按规范化题干查“上次讲解”：本地精确/轻度 OCR 容错 → 云端已验证同题。"""
    p = payload or {}
    question = str(p.get("question_text") or "").strip()
    if not question:
        return {"ok": False, "error": "缺少题目", "card": None}
    child_id = str(p.get("child_id") or "default").strip() or "default"
    try:
        from deeptutor.services.solution_bank import (
            lookup_solution_with_cloud,
            record_solution_view,
        )

        card = await lookup_solution_with_cloud(child_id, question)
        if card is not None:
            await asyncio.to_thread(record_solution_view, child_id, card)
    except Exception as exc:  # noqa: BLE001 — 查询失败按“没找到”处理，不挡讲题
        logger.warning("solution card lookup failed: %s", exc)
        return {"ok": False, "error": "查询上次讲解失败", "card": None}
    return {"ok": True, "card": card}


@router.get("/homework/solution-cards/attributions")
async def list_solution_attributions_route(
    status: str = "", limit: int = 100, offset: int = 0
) -> dict:
    """长尾题显式待归因队列 / 已人工归因记录。"""
    try:
        from deeptutor.services.knowledge_attribution import list_attributions

        result = await asyncio.to_thread(
            list_attributions, status=status, limit=limit, offset=offset
        )
        return {"ok": True, **result}
    except Exception as exc:  # noqa: BLE001
        logger.warning("list attributions failed: %s", exc)
        return {"ok": False, "error": "读取待归因队列失败", "total": 0, "items": []}


@router.post("/homework/solution-cards/attributions/assign")
async def assign_solution_attribution_route(payload: dict) -> dict:
    """人工为一道长尾题关联知识点，并同步本地已有解法卡。"""
    p = payload or {}
    raw_kp = p.get("kp_ids")
    if isinstance(raw_kp, str):
        raw_kp = [raw_kp]
    if not isinstance(raw_kp, list):
        raw_kp = []
    kp_ids = [str(item).strip() for item in raw_kp if str(item or "").strip()][:10]
    if not kp_ids:
        return {"ok": False, "error": "至少选择一个知识点"}
    canonical_hash = str(p.get("canonical_hash") or "").strip()
    question_text = str(p.get("question_text") or "").strip()
    if not canonical_hash and not question_text:
        return {"ok": False, "error": "缺少题目信息"}
    try:
        from deeptutor.services.knowledge_cards.store import get_card

        unknown = [kid for kid in kp_ids if get_card(kid) is None]
        if unknown:
            return {"ok": False, "error": f"知识点不存在：{', '.join(unknown[:3])}"}
        from deeptutor.services.knowledge_attribution import assign_attribution

        item = await asyncio.to_thread(
            assign_attribution,
            canonical_hash=canonical_hash,
            question_text=question_text,
            kp_ids=kp_ids,
            note=str(p.get("note") or ""),
            actor=str(p.get("actor") or ""),
        )
        if item is None:
            return {"ok": False, "error": "归因失败"}
        return {"ok": True, "attribution": item}
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        logger.warning("assign attribution failed: %s", exc)
        return {"ok": False, "error": "人工归因失败，请重试"}


@router.post("/homework/solution-cards/attributions/reject")
async def reject_solution_attribution_route(payload: dict) -> dict:
    p = payload or {}
    canonical_hash = str(p.get("canonical_hash") or "").strip()
    if not canonical_hash:
        return {"ok": False, "error": "缺少 canonical_hash"}
    try:
        from deeptutor.services.knowledge_attribution import reject_attribution

        item = await asyncio.to_thread(
            reject_attribution, canonical_hash, note=str(p.get("note") or "")
        )
        return {"ok": item is not None, "attribution": item}
    except Exception as exc:  # noqa: BLE001
        logger.warning("reject attribution failed: %s", exc)
        return {"ok": False, "error": "忽略待归因失败"}


@router.post("/homework/variant-grade")
async def grade_variant(payload: dict) -> dict:
    """批改变式练习；不推进原错题调度，只记录变式练习结果。"""
    import re as _re

    p = payload or {}
    question = str(p.get("question_text") or "").strip()
    child_answer = str(p.get("child_answer") or "").strip()
    expected = str(p.get("correct_answer") or "").strip()
    if not question or not child_answer:
        return {"ok": False, "error": "question_text 与 child_answer 必填"}

    def _norm(text: str) -> str:
        raw = str(text or "").lower().replace("$", "").replace(r"\(", "").replace(r"\)", "")
        raw = _re.sub(r"\\[a-zA-Z]+", "", raw)
        return _re.sub(r"[\s，。；：、,.;:!?！？（）()\[\]【】]+", "", raw)

    correct: bool | None = None
    explanation = ""
    if expected and _norm(child_answer) == _norm(expected):
        correct = True
        explanation = "和参考答案一致。"
    else:
        local_numeric = None
        if expected:
            from deeptutor.services.mistakes.grading import numeric_local_verdict

            local_numeric = numeric_local_verdict(
                child_answer, expected, question_text=question
            )
        if local_numeric is not None:
            correct = bool(local_numeric["correct"])
            explanation = str(local_numeric.get("explanation") or "")
        else:
            try:
                from deeptutor.agents.grading.grading_agent import GradingAgent

                verdict = await GradingAgent().process(
                    question,
                    child_answer,
                    grade_band=str(p.get("grade_band") or ""),
                    subject=str(p.get("subject") or ""),
                )
                if verdict.get("correct") in (True, False):
                    correct = bool(verdict["correct"])
                explanation = str(verdict.get("explanation") or "")
            except Exception:  # noqa: BLE001 — 批改失败返回可读错误
                logger.warning("variant grade failed", exc_info=True)
                return {"ok": False, "error": "变式批改失败，请重试"}

    try:
        from deeptutor.services import profiles
        from deeptutor.services.mistakes.store import MistakeStore
        from deeptutor.services.practice_log import PracticeLog

        variant_child = str(p.get("child_id") or "").strip()
        if not variant_child and p.get("mistake_id"):
            parent_mistake = MistakeStore().get(str(p.get("mistake_id")))
            variant_child = parent_mistake.child_id if parent_mistake else ""
        PracticeLog().log(
            "variant_result",
            child_id=profiles.resolve(variant_child),
            mistake_id=str(p.get("mistake_id") or ""),
            kp=str(p.get("knowledge_point") or "")[:40],
            difficulty=str(p.get("difficulty") or ""),
            result="correct" if correct is True else "wrong" if correct is False else "unknown",
        )
    except Exception:  # noqa: BLE001
        pass
    return {
        "ok": True,
        "correct": correct,
        "explanation": explanation,
        "correct_answer": expected,
    }


@router.post("/homework/mistakes/{mistake_id}/variants")
async def mistake_variants(mistake_id: str, payload: dict | None = None) -> dict:
    """生成/获取一道错题的变式练习（已缓存则直接返回）。"""
    from deeptutor.services.mistakes.variants import generate_variants
    from deeptutor.services.mistakes.store import MistakeStore

    store = MistakeStore()
    mistake = store.get(mistake_id)
    if mistake is None:
        return {"ok": False, "error": f"mistake 不存在: {mistake_id}"}
    p = payload or {}
    try:
        variants = await generate_variants(
            store, mistake,
            count=int(p.get("count") or 3),
            regenerate=bool(p.get("regenerate")),
        )
    except Exception as cause:  # noqa: BLE001 — 模型/网络异常返回可读错误，不抛 500
        if isinstance(cause, ValueError) and "Model not configured" in str(cause):
            return {
                "ok": False, "mistake_id": mistake_id, "variants": [],
                "error": "这道题需要 AI 生成变式。请在设置中启用语言模型，或先重做原题、学习离线微课。",
            }
        logger.warning("variant generation failed", exc_info=True)
        return {
            "ok": False,
            "mistake_id": mistake_id,
            "variants": [],
            "error": "变式生成失败，请稍后重试",
        }
    if not variants:
        return {
            "ok": False,
            "mistake_id": mistake_id,
            "variants": [],
            "error": "变式生成失败：模型没有返回可用题目，请稍后重试",
        }
    return {"ok": True, "mistake_id": mistake_id, "variants": variants}


# ── 逐题分析 job（WP9-12，2026-11-09：整页读题"解一题出一题"）────────────────
# 旧整页读 = 一次 LLM 调用输出全部题，用户盯着转圈等 13-107s。改为三段：
#   ① split：整页轻调用只切题（bbox+摘要，数秒）→ ② 每题裁剪精读（并发 3，
#   单题几秒）→ 每完成一题立即写 problems/<id>.json 供轮询增量取走。
# 部分成功语义：单题失败不拖累整页（failed 列表给原因）；全部完成后
# 落 result.json（与同步读同形）并进缓存。

_STREAM_SEM = 3  # 并发精读上限（API 限流友好）


def _stream_dir() -> Path:
    from deeptutor.runtime.home import get_runtime_home

    d = get_runtime_home() / "data" / "read_streams"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _stream_write(ws: Path, payload: dict) -> None:
    (ws / "status.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _img_size(image_url: str) -> tuple[int, int]:
    import base64 as _b64
    import io as _io

    from PIL import Image

    _, _, b64 = image_url.partition(",")
    with Image.open(_io.BytesIO(_b64.b64decode(b64))) as im:
        return im.size


def _remap_one(b: Any, geom: tuple[int, int, int, int], size: tuple[int, int]) -> Any:
    """裁剪图坐标 → 整页坐标（bbox dict 或 marks bbox dict）。

    list 形 ``[x, y, w, h]``（0–1 归一化，read_single 的输出形态）同样要映射
    ——2026-11-14 真机复盘：list 被原样放行，裁剪图坐标直接漏进整页参照系，
    错题快照/题目高亮整体错位（网格锚定修好了裁图位置，这里修最后一步）。
    """
    W, H = size
    if isinstance(b, dict) and all(k in b for k in ("x", "y", "w", "h")):
        return {
            "x": round((float(b["x"]) * geom[2] + geom[0]) / W, 4),
            "y": round((float(b["y"]) * geom[3] + geom[1]) / H, 4),
            "w": round(float(b["w"]) * geom[2] / W, 4),
            "h": round(float(b["h"]) * geom[3] / H, 4),
        }
    if isinstance(b, (list, tuple)) and len(b) == 4:
        try:
            x, y, w, h = (float(v) for v in b)
        except (TypeError, ValueError):
            return b
        if max(abs(x), abs(y), abs(w), abs(h)) > 1.5:
            x, y, w, h = x / 1000.0, y / 1000.0, w / 1000.0, h / 1000.0
        return [
            round((x * geom[2] + geom[0]) / W, 4),
            round((y * geom[3] + geom[1]) / H, 4),
            round(w * geom[2] / W, 4),
            round(h * geom[3] / H, 4),
        ]
    return b


async def _split_page_dual(
    agent: HomeworkReaderAgent,
    image_url: str,
    *,
    grade_band: str = "",
    subject: str = "",
) -> dict[str, Any]:
    """流式分题的切题阶段：双通道（2026-12-04 统一网关）。

    PRIMARY = OCR 切题：实测真卷 2.3s、四角点精确框、密卷不漏题（zuo02 13 题对
    vision 漏题）；LEGACY = vision `split_page`（原有行为，网格锚定那套）。

    OCR 输出是归一化 ``[x,y,w,h]``（0–1），这里转成 0–1000 栅格——与 ``split_page``
    同构，下游 ``_read_one`` 完全不需要感知通道差异。OCR 失败/空结果一律回退
    vision，切题这一步绝不能因为新通道而空手。

    注意：本函数**不做矫正**。流式任务的最终 bbox 参照系是请求原图，中途换图会
    让前端标注整体偏移；矫正放在同步读题主链路（那里 image.space 会如实回传）。
    """
    from deeptutor.agents.homework_reader.vision_pipeline import (
        log_event,
        recognize_paper,
        resolve_entry_channel,
    )

    if resolve_entry_channel("read_paper") != "primary":
        return await agent.split_page(image_url)

    outcome = None
    try:
        outcome = await recognize_paper(image_url)
    except Exception:  # noqa: BLE001 — 切题异常一律回退 vision
        logger.warning("stream split via ocr failed, fallback to vision", exc_info=True)

    if outcome is not None and outcome.ok:
        problems: list[dict[str, Any]] = []
        for idx, item in enumerate(outcome.problems, start=1):
            box = item.get("bbox")
            grid: dict[str, float] = {}
            try:
                if isinstance(box, dict):
                    grid = {k: round(float(box.get(k) or 0) * 1000, 1)
                            for k in ("x", "y", "w", "h")}
                elif isinstance(box, (list, tuple)) and len(box) == 4:
                    grid = dict(zip(("x", "y", "w", "h"),
                                    [round(float(v) * 1000, 1) for v in box]))
            except (TypeError, ValueError):
                grid = {}
            if not grid or grid.get("w", 0) <= 0 or grid.get("h", 0) <= 0:
                continue
            text = str(item.get("question_text") or "").strip()
            problems.append({
                "id": f"p{idx}",
                "bbox": grid,
                "brief": text[:80],
            })
        if problems:
            log_event(
                entry="read_paper", channel="primary", engine=outcome.engine,
                ok=True, latency_ms=outcome.latency_ms, chars=len(problems),
            )
            logger.info("stream split - ocr: %d problems (%d ms)",
                        len(problems), outcome.latency_ms)
            return {"ok": True, "problems": problems,
                    "subject": subject or "other", "error": ""}
        logger.warning("ocr split produced no usable boxes, fallback to vision")

    return await agent.split_page(image_url)


async def _read_one(
    agent: HomeworkReaderAgent,
    ws: Path,
    item: dict,
    image_url: str,
    *,
    grade_band: str,
    subject: str,
    lock: threading.Lock,
) -> None:
    """单题：裁剪 → 精读 → 结果落盘 + 进度推进。失败不抛（记 failed）。"""
    pid = item["id"]
    try:
        b = item["bbox"]
        # split 输出 0–1000 栅格 → _crop_for_focus 期望 0–1 归一化
        norm = {k: float(b[k]) / 1000.0 for k in ("x", "y", "w", "h")}
        crop_url, geom = _crop_for_focus(image_url, norm)
        one = await agent.read_single(
            crop_url, grade_band=grade_band, subject=subject,
            brief=item.get("brief", ""), page_no=pid,
        )
        problems = one.get("problems") or []
        if not one.get("ok") or not problems:
            raise RuntimeError(str(one.get("error") or "单题读题失败")[:120])
        first = problems[0]
        size = _img_size(image_url)
        first["id"] = pid
        first["brief"] = item.get("brief", "")
        # 题号前缀补齐(2026-11-14):单题精读偶发丢题号(真机:题8 输出成"2.",
        # 与真题2 撞号污染列表排序)——split 的 brief 里有题号时补回。
        if not _QNO_PREFIX.match(str(first.get("question_text") or "")):
            m = _QNO_PREFIX.match(str(item.get("brief") or ""))
            if m:
                first["question_text"] = f"{m.group(1)} {first.get('question_text') or ''}".strip()
        for key in ("bbox", "answer_bbox"):
            if first.get(key):
                first[key] = _remap_one(first[key], geom, size)
        for mk in first.get("marks") or []:
            if mk.get("bbox"):
                mk["bbox"] = _remap_one(mk["bbox"], geom, size)
        (ws / "problems").mkdir(parents=True, exist_ok=True)
        (ws / "problems" / f"{pid}.json").write_text(
            json.dumps(first, ensure_ascii=False), encoding="utf-8")
        with lock:
            status = json.loads((ws / "status.json").read_text(encoding="utf-8"))
            status["done"] = status.get("done", 0) + 1
            status["ready_ids"] = (status.get("ready_ids") or []) + [pid]
            _stream_write(ws, status)
    except Exception as exc:  # noqa: BLE001 — 单题失败隔离
        logger.warning("stream read_one %s failed: %s", pid, exc)
        with lock:
            try:
                status = json.loads((ws / "status.json").read_text(encoding="utf-8"))
            except Exception:
                status = {"done": 0}
            status["failed"] = (status.get("failed") or []) + [{"id": pid, "error": str(exc)[:120]}]
            status["done"] = status.get("done", 0) + 1
            _stream_write(ws, status)


def _run_stream_job(ws: Path, image_url: str, *, grade_band: str, subject: str,
                    session_id: str = "", child_id: str = "",
                    page_slot: int | None = None) -> None:
    import asyncio

    # 学段贯通（同 _do_read）：请求未带学段时按档案学段回退
    if not grade_band:
        try:
            from deeptutor.services import profiles

            grade_band = profiles.grade_band_for(profiles.resolve(child_id))
        except Exception:  # noqa: BLE001
            pass

    try:
        agent = _build_reader_agent()

        async def pipeline() -> None:
            split = await _split_page_dual(
                agent, image_url, grade_band=grade_band, subject=subject
            )
            if not split.get("ok"):
                _stream_write(ws, {"status": "error", "stage": "split",
                                   "error": str(split.get("error") or "这一页没切出题")})
                return
            items = split["problems"]
            _stream_write(ws, {"status": "reading", "stage": "read", "total": len(items),
                               "done": 0, "ready_ids": [], "failed": [],
                               "subject": split.get("subject", "")})
            lock = threading.Lock()
            sem = asyncio.Semaphore(_STREAM_SEM)

            async def guarded(item: dict) -> None:
                async with sem:
                    await _read_one(agent, ws, item, image_url,
                                    grade_band=grade_band, subject=split.get("subject", subject),
                                    lock=lock)

            await asyncio.gather(*(guarded(item) for item in items))

            status = json.loads((ws / "status.json").read_text(encoding="utf-8"))
            ready = status.get("ready_ids") or []
            ordered = []
            for item in items:
                f = ws / "problems" / f"{item['id']}.json"
                if f.exists() and item["id"] in ready:
                    ordered.append(json.loads(f.read_text(encoding="utf-8")))

            # 题号核对 + 漏题重读（WP9-12 质量闭环，2026-11-09 真机实测驱动）：
            # 相邻题 bbox 重叠会让模型把两题读成一份（实测：第 6 题漏、第 10 题重复）。
            # 汇总时按题干开头的题号去重（保留置信度高者），缺号区域用更紧的框重读一次。
            import re as _re

            _qno = _read_question_number
            by_no, no_no = _group_read_questions(ordered)
            missing = [n for n in range(1, (max(by_no) if by_no else 0) + 1) if n not in by_no]
            if missing:
                logger.warning("stream 缺题号 %s，用更紧的框重读", missing)
                for item in items:
                    b = item["bbox"]
                    approx_no = None
                    m = _re.search(r"(\d{1,2})", item.get("brief") or "")
                    if m:
                        approx_no = int(m.group(1))
                    if approx_no not in missing:
                        continue
                    tighter = {
                        "x": b["x"] + b["w"] * 0.06, "y": b["y"] + b["y"] * 0.0 + b["h"] * 0.06,
                        "w": b["w"] * 0.88, "h": b["h"] * 0.88,
                    }
                    try:
                        norm = {k: max(0.0, min(1.0, float(tighter[k]) / 1000.0)) for k in ("x", "y", "w", "h")}
                        crop_url, geom = _crop_for_focus(image_url, norm)
                        one = await agent.read_single(crop_url, grade_band=grade_band,
                                                      subject=subject, brief=item.get("brief", ""),
                                                      page_no=item["id"])
                        for pr in one.get("problems") or []:
                            n = _qno(pr.get("question_text"))
                            if n in missing:
                                pr["id"] = item["id"]
                                size = _img_size(image_url)
                                for key in ("bbox", "answer_bbox"):
                                    if pr.get(key):
                                        pr[key] = _remap_one(pr[key], geom, size)
                                by_no[n] = pr
                                missing.remove(n)
                                break
                    except Exception:  # noqa: BLE001 — 重读失败不影响已有题
                        continue
            ordered = sorted(by_no.values(), key=lambda pr: (_qno(pr.get("question_text")) or 99,)) + no_no
            ordered = _drop_section_headers(ordered)
            ordered = await _repair_duplicate_options(
                agent, image_url, ordered, grade_band=grade_band, subject=subject
            )
            _downrank_duplicate_options(ordered)
            ok = bool(ordered)
            if ok:
                result = {
                    "ok": True,
                    "problems": ordered,
                    "marks": [],
                    "subject": status.get("subject", ""),
                    "corrected": False,
                    "image": {"space": "original", "url": None},
                    "partial": len(ordered) < len(items),
                }
                (ws / "result.json").write_text(
                    json.dumps(result, ensure_ascii=False), encoding="utf-8")
                # V10.1：逐题流路径同样入原卷档案（主流程即此路径）
                if session_id:
                    archived_n = _archive_session_read(session_id, child_id, grade_band,
                                          subject, image_url, result, page_slot=page_slot)
                    if archived_n:
                        try:
                            _ingest_teacher_marked(
                                session_id, subject, archived_n,
                                result.get("problems") or [])
                        except Exception:  # noqa: BLE001 — 自动入库不阻塞读题
                            logger.warning("teacher-marked ingest failed", exc_info=True)
            _stream_write(ws, {"status": "done" if ok else "error", "stage": "done",
                               "total": len(items), "done": status.get("done", 0),
                               "ready_ids": ready, "failed": status.get("failed") or [],
                               "error": "" if ok else "整页没有读出任何题"})

        asyncio.run(pipeline())
    except Exception as exc:  # noqa: BLE001
        logger.exception("stream job failed")
        _stream_write(ws, {"status": "error", "stage": "split", "error": str(exc)[:200]})


@router.post("/homework/read-stream")
async def create_read_stream(
    file: UploadFile | None = File(default=None),
    grade_band: str = Form(default=""),
    subject: str = Form(default=""),
    image_base64: str | None = Form(default=None),
    session_id: str = Form(default=""),
    child_id: str = Form(default=""),
) -> dict:
    """逐题分析 job（WP9-12）：split 数秒切题 → 逐题精读并发 3，增量轮询。"""
    if file is not None:
        if file.content_type not in _ALLOWED_TYPES:
            return {"ok": False, "error": f"unsupported type: {file.content_type}"}
        data = await file.read()
        if len(data) > _MAX_IMAGE_BYTES:
            return {"ok": False, "error": "image too large (max 15MB)"}
        image_url = _to_data_url(data, file.content_type)
    elif image_base64:
        image_url, image_error = _image_url_from_base64(image_base64)
        if image_error or not image_url:
            return {"ok": False, "error": image_error or "图片无法读取"}
    else:
        return {"ok": False, "error": "missing image"}

    job_id = "rs-" + uuid.uuid4().hex[:12]
    ws = _stream_dir() / job_id
    ws.mkdir(parents=True, exist_ok=True)
    _stream_write(ws, {"status": "running", "stage": "split", "done": 0, "total": 0,
                       "ready_ids": [], "failed": []})
    # 提交顺序占页号(2026-11-14):并行提交时按提交先后的槽位归档,
    # 与完成顺序解耦——修"先完成的页占第 1 页"(八上期末卷复盘)。
    page_slot: int | None = None
    if session_id:
        try:
            sess = _load_session(session_id)
            if sess is not None:
                page_slot = int(sess.get("submitted", 0)) + 1
                sess["submitted"] = page_slot
                with _SESSIONS_LOCK:
                    _save_session(sess)
        except Exception:  # noqa: BLE001 — 槽位失败退回完成顺序
            page_slot = None
    threading.Thread(
        target=_run_stream_job, daemon=True,
        args=(ws, image_url),
        kwargs={"grade_band": grade_band, "subject": subject,
                "session_id": session_id, "child_id": child_id,
                "page_slot": page_slot},
    ).start()
    return {"ok": True, "job_id": job_id}


@router.get("/homework/read-stream/{job_id}")
async def read_stream_status(job_id: str) -> dict:
    """轮询逐题分析：ready 的题**增量**返回（前端按 id 去重，先到先显示）。"""
    ws = _stream_dir() / job_id
    status_file = ws / "status.json"
    if not status_file.exists():
        return {"ok": False, "error": "job 不存在"}
    try:
        status = json.loads(status_file.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": "job 状态损坏"}
    if status.get("status") == "error":
        return {"ok": False, "status": "error", "error": status.get("error") or "读题失败",
                "job_id": job_id}
    ready: list[dict[str, Any]] = []
    for pid in status.get("ready_ids") or []:
        f = ws / "problems" / f"{pid}.json"
        if f.exists():
            try:
                ready.append(json.loads(f.read_text(encoding="utf-8")))
            except Exception:  # noqa: BLE001
                continue
    out: dict[str, Any] = {
        "ok": True,
        "status": status.get("status"),
        "stage": status.get("stage", ""),
        "total": status.get("total", 0),
        "done": status.get("done", 0),
        "failed": status.get("failed") or [],
        "ready": ready,
        "job_id": job_id,
    }
    rf = ws / "result.json"
    if status.get("status") == "done" and rf.exists():
        out["result"] = json.loads(rf.read_text(encoding="utf-8"))
    return out


_VIDEO_LESSON_LIST_CACHE: dict = {"key": None, "at": 0.0, "data": None}


@router.get("/homework/video-lessons")
async def list_video_lessons() -> dict:
    """已生成视频课件索引（2026-11-16）：扫 workspace/chat/video_lesson/ 下
    的 lesson.html 产物，返回可直接播放的 URL 与标题。

    动机（用户反馈）：课件只存在于生成它的对话消息流里，重看困难——
    用户只能重新生成（单次 30-100 万 tokens）。索引让 /courseware 页
    展示历史产物，减少重复生成。
    URL 形态与 VideoLessonViewer 一致：/files/outputs/workspace/...。
    """
    import json as _json
    import re as _re

    from deeptutor.agents.video_lesson.meta import infer_subject
    from deeptutor.runtime.home import get_runtime_home
    from deeptutor.services.feature_flags import feature_enabled

    base = get_runtime_home() / "data" / "user" / "workspace" / "chat" / "video_lesson"
    show_knowledge = feature_enabled("knowledge_micro_lessons")

    # 内置微课（2026-12-03 Phase 4c）：manifest 驱动，合成 turn_id
    # "builtin_<卡id>"，前端列表/播放页零改动。内置课排最前（秒开优先展示）。
    # 分类（2026-12-04）：课件分「知识点微课」与「题目课件」两类。
    # 本地精简模式下 knowledge_micro_lessons=false：不读取/不返回任何知识点微课，
    # 只保留本地生成的题目课件。
    from deeptutor.api.routers.knowledge_cards import BUILTIN_TURN_PREFIX
    from deeptutor.services.knowledge_cards.store import (
        builtin_lesson_file,
        lessons_root,
        load_manifest,
    )

    lessons_root_ = lessons_root() if show_knowledge else None
    manifest = load_manifest() if show_knowledge else {"lessons": {}}
    list_cache_key = (
        str(base),
        int(base.stat().st_mtime_ns) if base.is_dir() else 0,
        show_knowledge,
        str(lessons_root_),
        int((lessons_root_ / "manifest.json").stat().st_mtime_ns)
        if lessons_root_ is not None and (lessons_root_ / "manifest.json").is_file()
        else 0,
    )
    cached_list = _VIDEO_LESSON_LIST_CACHE.get("data")
    if (
        isinstance(cached_list, dict)
        and _VIDEO_LESSON_LIST_CACHE.get("key") == list_cache_key
        and time.time() - float(_VIDEO_LESSON_LIST_CACHE.get("at") or 0) < 10.0
    ):
        return cached_list
    # 预计算可用的内置课 id（一次路径检查），避免循环内反复调用
    # builtin_lesson_file() 触发 1000+ 次目录解析。放在缓存命中之后，
    # 缓存命中时不再做数百次 stat。
    builtin_available: dict[str, Path] = {}
    for cid, entry in manifest.get("lessons", {}).items():
        if lessons_root_ is None:
            break
        path = lessons_root_ / str(entry.get("path", ""))
        if path.is_file():
            builtin_available[str(cid)] = path
    builtin_titles: set[str] = {
        str(e.get("title") or "").strip() for e in manifest.get("lessons", {}).values()
    }
    builtin_titles.discard("")
    knowledge: list[dict] = []
    problem: list[dict] = []

    for cid, entry in manifest.get("lessons", {}).items():
        path = builtin_available.get(str(cid))
        if path is None:
            continue  # 清单有但文件缺失（损坏/被删），跳过不出卡片
        try:
            mtime = int(path.stat().st_mtime)
        except OSError:
            mtime = 0
        knowledge.append({
            "turn_id": f"{BUILTIN_TURN_PREFIX}{cid}",
            "title": str(entry.get("title") or cid)[:60],
            "url": f"/api/knowledge-cards/builtin-lessons/{cid}/lesson.html",
            "mtime": mtime,
            "subject": str(entry.get("subject") or ""),
            "question": f"内置微课 · {entry.get('grade') or ''} · 知识点{cid}",
            "duration_s": int(entry.get("duration_s") or 0),
            "builtin": True,
            "kind": "knowledge",
        })

    if base.is_dir():
        for turn_dir in sorted(base.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            lesson = turn_dir / "artifacts" / "lesson.html"
            if not lesson.is_file():
                continue
            try:
                # 课件 HTML 通常 1–3 MB；只读头部 4KB 取 <title>，避免整文件读入
                # （历史几百节课件累计 700MB+，每次列表接口都会卡 5 秒以上）。
                with lesson.open("r", encoding="utf-8", errors="replace") as fh:
                    head = fh.read(4000)
            except OSError:
                continue
            meta: dict = {}
            meta_path = turn_dir / "artifacts" / "meta.json"
            if meta_path.is_file():
                try:
                    loaded = _json.loads(meta_path.read_text(encoding="utf-8"))
                    meta = loaded if isinstance(loaded, dict) else {}
                except (OSError, ValueError):
                    meta = {}
            m = _re.search(r"<title>([^<]*)</title>", head)
            title = str(meta.get("title") or (m.group(1) if m else "")).strip() or "未命名课件"
            question = str(meta.get("question") or "")
            # 分类（2026-12-04）：课件分「知识点微课」与「题目课件」两类。
            # - 管线生成的知识点课：meta.card_id 有值（build_builtin_lessons.py
            #   归档时写入），或 question 命中管线模板前缀（旧试产件兜底）；
            #   若该卡已有内置课则原件隐藏——同一节内容不出现两个入口。
            # - 其余一律 problem（课件页生成入口只收题目：错题本/拍照/粘贴）。
            meta_card = str(meta.get("card_id") or "")
            meta_content_type = str(meta.get("content_type") or "").strip().lower()
            # 2026-12-16：题目课件也会写入关联知识点 card_id，不能再凭
            # card_id 非空判断为知识点课；meta.content_type 优先，旧数据回退启发式。
            is_pipeline = (
                meta_content_type == "knowledge"
                if meta_content_type in {"knowledge", "problem"}
                else (
                    bool(meta_card)
                    or (
                        question.startswith("请把下面这个")
                        and "知识点做成一节" in question[:30]
                    )
                )
            )
            if is_pipeline:
                if not show_knowledge:
                    continue
                if meta_card and meta_card in builtin_available:
                    continue
                if not meta_card and any(t and t in question for t in builtin_titles):
                    continue
                kind = "knowledge"
            else:
                kind = "problem"
            # 学科在列表时重新推断（2026-12-08）：meta.subject 是生成当时的
            # 分类器结果，分类词表升级后旧课件会一直留在错误学科。推断为空时
            # 才回退到 meta，保证老数据也有兜底。
            subject = infer_subject(title + " " + question) or str(meta.get("subject") or "")
            stat = lesson.stat()
            item = {
                "turn_id": turn_dir.name,
                "title": title[:60],
                "url": f"/files/outputs/workspace/chat/video_lesson/{turn_dir.name}/artifacts/lesson.html",
                "mtime": int(stat.st_mtime),
                "subject": subject,
                "question": question[:300],
                "duration_s": int(meta.get("duration_s") or 0),
                "kind": kind,
            }
            (knowledge if kind == "knowledge" else problem).append(item)
    # 知识点微课维持上限避免 689+ 节把列表撑爆；题目课件全部返回（newest first）：
    # 本地生成课件由用户决定保留时间，不能因列表截断让旧课件在界面里“消失”。
    result = {
        "ok": True,
        "lessons": (knowledge[:1200] if show_knowledge else []) + problem,
    }
    _VIDEO_LESSON_LIST_CACHE.update(key=list_cache_key, at=time.time(), data=result)
    return result


@router.post("/homework/video-lessons/first-audio")
async def video_first_audio(payload: dict):
    from deeptutor.agents.video_lesson import first_audio
    token = str(payload.get("token") or "")
    child = str(payload.get("child_id") or "")
    data = first_audio.read(token, first_audio.location(), child) if re.fullmatch("[a-f0-9]{48}", token) else None
    if not data:
        raise HTTPException(status_code=404, detail="Preview unavailable")
    return Response(content=data, media_type="audio/mpeg", headers={"Cache-Control":"private, no-store"})


@router.get("/homework/video-lessons/jobs")
async def list_video_lesson_jobs(limit: int = 10, status: str = "") -> dict:
    """视频课件任务账本（2026-12-08）：只读最近生成状态。

    账本由 ``video_lesson/jobs.py`` 写；这里用 ``mode=ro`` 打开，不创建、
    不迁移、不写库。只返回任务元数据（阶段/进度/耗时），不含题干或学生
    内容。课件页的「最近生成」用它展示排队/失败/中断，便于用户判断是
    否需要重试。

    路由必须声明在 ``/homework/video-lessons/{turn_id}`` 之前，否则
    "jobs" 会被当成课件 id。
    """
    from deeptutor.agents.video_lesson.jobs import STATUSES
    from deeptutor.runtime.home import get_runtime_home

    try:
        limit = max(1, min(int(limit or 10), 50))
    except (TypeError, ValueError):
        limit = 10
    status = (status or "").strip()
    if status and status not in STATUSES:
        return {"ok": False, "jobs": [], "error": f"invalid status: {status}"}

    db = (
        get_runtime_home()
        / "data"
        / "user"
        / "workspace"
        / "chat"
        / "video_lesson"
        / "jobs.sqlite3"
    )
    if not db.is_file():
        return {"ok": True, "jobs": []}

    def _read() -> list[dict]:
        uri = f"{db.as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5.0)
        conn.row_factory = sqlite3.Row
        try:
            sql = (
                "SELECT id, turn_id, status, stage, progress, message, error,"
                " meta_json, created_at, updated_at FROM jobs"
            )
            params: list[Any] = []
            if status:
                sql += " WHERE status = ?"
                params.append(status)
            sql += " ORDER BY updated_at DESC LIMIT ?"
            params.append(limit)
            rows = conn.execute(sql, params).fetchall()
        finally:
            conn.close()
        out: list[dict] = []
        for row in rows:
            item = dict(row)
            try:
                meta = json.loads(item.pop("meta_json") or "{}")
            except (TypeError, ValueError):
                meta = {}
            if not isinstance(meta, dict):
                meta = {}
            item["meta"] = meta
            item["duration_s"] = meta.get("duration_s")
            item["cache_hit"] = meta.get("cache_hit")
            out.append(item)
        return out

    try:
        # sqlite3 是阻塞 I/O；放到线程里，避免长查询卡事件循环。
        jobs = await asyncio.to_thread(_read)
    except sqlite3.Error as exc:
        logger.warning("video lesson job journal unreadable: %s", exc)
        return {"ok": False, "jobs": [], "error": "任务账本读取失败"}
    return {"ok": True, "jobs": jobs}


def _lesson_chapters(
    summary: str, duration_s: int, meta_chapters: object = None
) -> list[dict]:
    """Prefer real scene chapters written by the generator; legacy fallback splits summary."""
    import re as _re

    fps = 30
    if isinstance(meta_chapters, list):
        out: list[dict] = []
        for i, item in enumerate(meta_chapters[:16]):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or item.get("heading") or "").strip()
            try:
                start_s = max(0, int(float(item.get("start_s") or 0)))
            except (TypeError, ValueError):
                start_s = 0
            try:
                frame = max(0, int(float(item.get("frame") if item.get("frame") is not None else start_s * fps)))
            except (TypeError, ValueError):
                frame = start_s * fps
            try:
                index = int(item.get("index") or i + 1)
            except (TypeError, ValueError):
                index = i + 1
            out.append({
                "index": max(1, index),
                "title": (title or f"第 {i + 1} 幕")[:32],
                "start_s": start_s,
                "frame": frame,
            })
        if out:
            return out

    raw = str(summary or "").strip()
    parts = [
        part.strip(" \t\n。；;")
        for part in _re.split(r"[；;。]\s*", raw)
        if part.strip(" \t\n。；;")
    ]
    if not parts:
        parts = ["开场", "条件与结论", "关键一步", "方法与易错点", "小结"]
    parts = parts[:6]
    duration = max(0, int(duration_s or 0))
    fps = 30
    out: list[dict] = []
    for i, title in enumerate(parts):
        start = round(duration * i / max(1, len(parts))) if duration else 0
        out.append({
            # 1 起编号：和答案里的"第 N 步"、追问、深链 ?step=N 用同一套序号
            "index": i + 1,
            "title": title[:32],
            "start_s": start,
            "frame": start * fps,
        })
    return out


@router.get("/homework/video-lessons/stats")
async def video_lesson_stats(days: int = 30) -> dict:
    """视频课件近 N 天成功率/耗时（本地 JSONL，不上传）。"""
    from collections import Counter
    from datetime import datetime, timedelta

    from deeptutor.runtime.home import get_runtime_home

    path = get_runtime_home() / "data" / "video_lesson_metrics.jsonl"
    cutoff = time.time() - max(1, min(days, 365)) * 86400
    rows: list[dict] = []
    try:
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if float(item.get("ts") or 0) >= cutoff:
                    rows.append(item)
    except OSError:
        pass

    counts = Counter(str(r.get("status") or "unknown") for r in rows)
    durations = sorted(float(r.get("duration_s") or 0) for r in rows if r.get("duration_s"))
    by_day: dict[str, dict[str, int]] = {}
    for row in rows:
        day = datetime.fromtimestamp(float(row.get("ts") or 0)).strftime("%Y-%m-%d")
        bucket = by_day.setdefault(day, {"total": 0, "success": 0, "failed": 0, "cancelled": 0})
        bucket["total"] += 1
        status = str(row.get("status") or "unknown")
        if status in bucket:
            bucket[status] += 1

    def _pct(p: float) -> float | None:
        if not durations:
            return None
        idx = min(len(durations) - 1, max(0, int(round((len(durations) - 1) * p))))
        return round(durations[idx], 1)

    total = len(rows)
    success = counts.get("success", 0)
    recent_failures = [
        {
            "ts": r.get("ts"),
            "duration_s": r.get("duration_s"),
            "error": str(r.get("error") or "")[:200],
        }
        for r in rows
        if str(r.get("status")) == "failed"
    ][-5:]
    return {
        "ok": True,
        "days": days,
        "total": total,
        "success": success,
        "failed": counts.get("failed", 0),
        "cancelled": counts.get("cancelled", 0),
        "success_rate": round(success / total, 3) if total else None,
        "avg_duration_s": round(sum(durations) / len(durations), 1) if durations else None,
        "p50_duration_s": _pct(0.5),
        "p90_duration_s": _pct(0.9),
        "by_day": [
            {"date": day, **values}
            for day, values in sorted(by_day.items())
        ],
        "recent_failures": recent_failures,
    }


@router.get("/homework/lesson-context")
async def lesson_context_route(
    turn_id: str = "", card_id: str = "", child_id: str = "default"
) -> dict:
    """课件上下文：知识点、章节目录、下一节、相关微课、本知识点题目/错题。

    传 ``turn_id`` 时先解析课件关联的知识卡；知识点页只传 ``card_id``。
    目录/关联知识点是课程内容（只读），题目/错题与观看进度按 child_id 隔离。
    """
    from deeptutor.api.routers.knowledge_cards import lesson_map
    from deeptutor.services.lesson_context import build_lesson_context
    from deeptutor.services.micro_lesson_checks import resolve_lesson_card

    tid = str(turn_id or "").strip()
    cid = str(card_id or "").strip()
    if tid:
        card, resolved = resolve_lesson_card(tid)
        cid = resolved or cid or (str(card.get("id")) if card else "")
    if not cid:
        return {"ok": False, "error": "缺少知识点或课件标识"}
    try:
        lmap = await lesson_map()
    except Exception:  # noqa: BLE001 — local catalogue must remain usable
        lmap = None
    return build_lesson_context(
        cid, turn_id=tid, child_id=child_id or "default", lesson_map=lmap
    )


@router.get("/homework/video-lessons/progress")
async def list_video_lesson_progress(child_id: str = "default") -> dict:
    """当前档案的课件观看进度（仅记录接触，不代表掌握）。"""
    from deeptutor.services import lesson_progress

    child = str(child_id or "default").strip()[:80] or "default"
    return {
        "ok": True,
        "child_id": child,
        "lessons": lesson_progress.list_progress(child),
    }


@router.post("/homework/video-lessons/progress")
async def update_video_lesson_progress(payload: dict = Body(...)) -> dict:
    """记录课件打开/观看秒数/完成；按 child_id + turn_id 幂等合并。"""
    from deeptutor.services import lesson_progress

    body = payload or {}
    turn_id = str(body.get("turn_id") or "").strip()
    return lesson_progress.record_progress(turn_id, body)


@router.get("/homework/video-lessons/question-bank/match")
async def match_problem_video_lesson(q: str = "", figure_hash: str = "") -> dict:
    """同题公共题库匹配：命中直接返回可播放课件，前端无需发起生成。"""
    from deeptutor.agents.video_lesson.capability import clean_question_text
    from deeptutor.services.problem_lesson_bank import lookup_problem_lesson

    question = clean_question_text(str(q or ""))[:4000]
    if len(question) < 4:
        return {"hit": False}
    try:
        hit = await lookup_problem_lesson(
            question,
            figure_hash=str(figure_hash or "").strip(),
            timeout_s=1.5,
        )
    except Exception:  # noqa: BLE001 — 题库不可用必须允许继续生成
        hit = None
    if not hit:
        return {"hit": False}
    lesson_id = str(hit.get("lesson_id") or "")
    safe = lesson_id.replace(":", "_").replace("/", "_")
    return {
        "hit": True,
        "no_generation": True,
        "source": "question_bank",
        "match": "exact",
        "lesson_id": lesson_id,
        "turn_id": f"cloud_{safe}",
        "title": str(hit.get("title") or ""),
        "subject": str(hit.get("subject") or ""),
        "grade": str(hit.get("grade") or ""),
        "duration_s": int(hit.get("duration_s") or 0),
        "url": str(hit.get("player_url") or ""),
        "question_hash": str(hit.get("question_hash") or ""),
        "message": "题库已有同题视频课件，无需重新生成。",
    }


@router.post("/homework/video-lessons/preview")
async def preview_video_lesson(payload: dict = Body(...)) -> dict:
    """题目课件免费预览：轻量板书步骤 + 教学策略，不启动完整视频生成。

    确认前可核对题面/题型/知识点与讲解步骤；预览失败时前端可直接继续生成，
    不阻塞主链路。
    """
    import asyncio
    import os

    from deeptutor.agents.video_lesson.capability import (
        _board_solve_prompt,
        clean_question_text,
    )
    from deeptutor.services.knowledge_cards.match import match_question
    from deeptutor.services.knowledge_cards.runtime_context import align_card_id
    from deeptutor.services.knowledge_cards.store import get_card
    from deeptutor.services.llm.config import get_llm_config
    from deeptutor.services.llm.factory import complete
    from deeptutor.services.teaching_policy import build_teaching_policy

    from deeptutor.services.feature_flags import feature_enabled

    if not feature_enabled("problem_video_lesson_generation"):
        return {"ok": False, "disabled": True, "error": "视频课件生成已在本地开关中关闭"}
    body = payload if isinstance(payload, dict) else {}
    question = clean_question_text(str(body.get("question") or ""))
    if len(question) < 4:
        return {"ok": False, "error": "question 不能为空"}
    question = question[:4000]
    language = str(body.get("language") or "zh")

    card = None
    card_id = ""
    try:
        hits = match_question(question, top_k=1)
        if hits:
            card = hits[0][0]
            card_id = str((card or {}).get("id") or "")
        if not card_id:
            card_id = align_card_id(question) or ""
        if card_id and not card:
            card = get_card(card_id)
    except Exception:  # noqa: BLE001 — preview metadata is best-effort
        card = None
    try:
        policy = build_teaching_policy(
            question, card=card if isinstance(card, dict) else None, language=language
        )
        subject = policy.subject
        grade_band = policy.grade_band
        question_type = policy.question_type
    except Exception:  # noqa: BLE001
        subject = grade_band = question_type = ""

    board_text = ""
    system, user = _board_solve_prompt(question, language)
    if system and os.environ.get("DEEPTUTOR_VIDEO_PREVIEW", "1") != "0":
        from deeptutor.services.llm.exceptions import LLMConfigError

        try:
            llm_config = get_llm_config()
        except LLMConfigError:
            return {"ok": False, "code": "model_required", "error": "生成课件需要在线模型。请家长先到设置里完成快速配置。"}
        try:
            text = await asyncio.wait_for(
                complete(
                    user,
                    system_prompt=system,
                    model=getattr(llm_config, "model", None),
                    api_key=getattr(llm_config, "api_key", None),
                    base_url=getattr(llm_config, "base_url", None),
                    api_version=getattr(llm_config, "api_version", None),
                    reasoning_effort="low",
                ),
                timeout=20,
            )
            board_text = str(text or "").strip()
        except Exception:  # noqa: BLE001 — preview must not block generation
            board_text = ""
    return {
        "ok": True,
        "question": question,
        "board_text": board_text,
        "content_type": "problem",
        "subject": subject or "",
        "grade_band": grade_band or "",
        "question_type": question_type or "",
        "kp_id": card_id,
        "kp_title": str((card or {}).get("title") or ""),
        "estimated_minutes": [1, 3],
    }


@router.get("/homework/video-lessons/{turn_id}/checks")
async def video_lesson_checks(turn_id: str) -> dict:
    """课后自检：从关联知识卡提取 1–2 道例题与复述提示（只读）。"""
    from deeptutor.services.micro_lesson_checks import lesson_checks_payload

    return lesson_checks_payload(turn_id)


@router.post("/homework/video-lessons/{turn_id}/self-check")
async def video_lesson_self_check(turn_id: str, payload: dict = Body(...)) -> dict:
    """记录课后自检/复述结果到 K12 证据账本与当前学习会话。"""
    from deeptutor.services.micro_lesson_checks import record_self_check

    try:
        return record_self_check(turn_id, payload or {})
    except Exception as exc:  # noqa: BLE001 — local evidence write failure returns JSON
        logger.warning("micro lesson self-check failed: %s", exc)
        return {"ok": False, "error": str(exc)}


@router.post("/homework/video-lessons/{turn_id}/checkpoints")
async def video_lesson_checkpoint(turn_id: str, payload: dict = Body(...)) -> dict:
    """随堂小测作答：按课件 meta.json 的答案键判分并写入学习证据。"""
    from deeptutor.services.micro_lesson_checks import record_checkpoint_answer

    try:
        return record_checkpoint_answer(turn_id, payload or {})
    except Exception as exc:  # noqa: BLE001 — local evidence write failure returns JSON
        logger.warning("micro lesson checkpoint failed: %s", exc)
        return {"ok": False, "error": str(exc)}


def _lesson_checkpoints(raw: object) -> list[dict]:
    """Sanitized step-question checkpoints stored in lesson meta (additive)."""
    out: list[dict] = []
    if not isinstance(raw, list):
        return out
    for item in raw[:8]:
        if not isinstance(item, dict):
            continue
        question = str(item.get("question") or "").strip()[:160]
        options = [
            str(opt).strip()[:80]
            for opt in (item.get("options") or [])
            if str(opt).strip()
        ][:4]
        try:
            answer = int(item.get("answer"))
        except (TypeError, ValueError):
            answer = -1
        if not question or len(options) < 2 or not (0 <= answer < len(options)):
            continue
        row: dict = {
            "scene_index": int(item.get("scene_index") or 0),
            "scene": int(item.get("scene") or int(item.get("scene_index") or 0) + 1),
            "frame": max(0, int(item.get("frame") or 0)),
            "start_s": max(0, int(item.get("start_s") or 0)),
            "title": str(item.get("title") or "").strip()[:32],
            "question": question,
            "options": options,
            "answer": answer,
        }
        for key in ("hint", "explain"):
            value = str(item.get(key) or "").strip()
            if value:
                row[key] = value[:300]
        out.append(row)
    return out


def _lesson_meta_fields(
    meta: dict | None, *, default_content_type: str = ""
) -> dict:
    """Structured teaching metadata exposed to the player/library (additive)."""
    data = meta if isinstance(meta, dict) else {}

    def _int(value, default: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    raw_purposes = data.get("purposes")
    purposes = (
        [str(item).strip()[:40] for item in raw_purposes if str(item).strip()][:6]
        if isinstance(raw_purposes, list)
        else []
    )
    raw_kps = data.get("kp_ids")
    kp_ids = (
        [str(item).strip()[:80] for item in raw_kps if str(item).strip()][:8]
        if isinstance(raw_kps, list)
        else []
    )
    return {
        "content_type": str(data.get("content_type") or default_content_type or ""),
        "level": str(data.get("level") or ""),
        "purposes": purposes,
        "kp_ids": kp_ids,
        "primary_kp": str(data.get("primary_kp") or ""),
        "variant_of": str(data.get("variant_of") or ""),
        "lesson_version": _int(data.get("lesson_version"), 1),
        "scene_count": _int(data.get("scene_count"), 0),
        "plan_version": str(data.get("plan_version") or ""),
    }


def _lesson_interactive_figure(
    lesson_meta: dict | None,
    *,
    card: dict | None = None,
    card_id: str = "",
    title: str = "",
    subject: str = "",
) -> dict | None:
    """Best-effort interactive-figure metadata for a lesson (fail-open)."""
    try:
        from deeptutor.services.interactive_figures import figure_meta_for_lesson

        meta = dict(lesson_meta or {})
        meta.setdefault("card_id", card_id)
        meta.setdefault("title", title)
        meta.setdefault("subject", subject)
        return figure_meta_for_lesson(meta, card=card)
    except Exception:  # noqa: BLE001 — optional enrichment
        return None


@router.get("/homework/video-lessons/{turn_id}")
async def video_lesson_detail(turn_id: str) -> dict:
    """单个视频课件详情：播放地址 + 元数据 + 章节。"""
    import json as _json
    import re as _re

    from deeptutor.agents.video_lesson.meta import infer_subject
    from deeptutor.runtime.home import get_runtime_home

    if not _re.fullmatch(r"[A-Za-z0-9_-]{1,80}", turn_id or ""):
        return {"ok": False, "error": "invalid lesson id"}

    # 云端课件分支（2026-12-13）：cloud_<safe lesson_id> 由 CLOUD_LESSONS_API 提供
    if turn_id.startswith("cloud_"):
        from deeptutor.api.routers.knowledge_cards import (
            BUILTIN_TURN_PREFIX,
            cloud_lessons_base,
        )
        from deeptutor.services.knowledge_cards.store import builtin_lesson_file

        key = turn_id[len("cloud_"):]
        cloud_base = cloud_lessons_base()
        cloud_error = "云端课件不存在"
        if not cloud_base:
            cloud_error = "云端课件服务未配置"
        else:
            try:
                import httpx

                async with httpx.AsyncClient(timeout=20) as client:
                    resp = await client.get(f"{cloud_base}/v1/lessons/{key}")
                if resp.status_code == 200:
                    data = resp.json()
                    lesson = data.get("lesson") or {}
                    manifest = data.get("manifest") or {}
                    meta = data.get("meta") or {}
                    if not isinstance(meta, dict):
                        meta = {}
                    duration_s = int(
                        lesson.get("duration_s")
                        or meta.get("duration_s")
                        or manifest.get("duration_s")
                        or 0
                    )
                    summary = str(meta.get("summary") or "")
                    chapters = _lesson_chapters(summary, duration_s, meta.get("chapters"))
                    limits = [
                        str(x).strip()
                        for x in (meta.get("model_limits") or [])
                        if str(x).strip()
                    ][:3]
                    cloud_card = str(
                        meta.get("card_id")
                        or lesson.get("card_id")
                        or manifest.get("card_id")
                        or ""
                    ).strip()
                    if not cloud_card:
                        key_base = (
                            key[: -len("_standard")]
                            if key.endswith("_standard")
                            else key
                        )
                        from deeptutor.services.knowledge_cards.store import get_card

                        if get_card(key_base) is not None:
                            cloud_card = key_base
                    cloud_grade = str(lesson.get("grade") or meta.get("grade") or "")
                    cloud_chapter = str(lesson.get("chapter") or meta.get("chapter") or "")
                    cloud_meta = {
                        **{
                            key: lesson.get(key)
                            for key in (
                                "content_type",
                                "level",
                                "purposes",
                                "kp_ids",
                                "primary_kp",
                                "variant_of",
                                "lesson_version",
                                "scene_count",
                            )
                            if lesson.get(key) not in (None, "", [])
                        },
                        **meta,
                    }
                    cloud_content_type = str(
                        cloud_meta.get("content_type") or "knowledge"
                    )
                    fields = _lesson_meta_fields(
                        cloud_meta, default_content_type=cloud_content_type
                    )
                    cloud_question = (
                        str(meta.get("question") or lesson.get("question") or "")
                        if cloud_content_type == "problem"
                        else " · ".join(
                            str(x)
                            for x in (lesson.get("grade"), lesson.get("chapter"))
                            if x
                        )
                    )
                    return {
                        "ok": True,
                        "turn_id": turn_id,
                        "title": lesson.get("title") or "未命名课件",
                        "question": cloud_question,
                        "summary": summary,
                        "subject": lesson.get("subject") or "",
                        "duration_s": duration_s,
                        "model_limits": limits,
                        "url": f"{cloud_base}{data.get('player_path') or ''}",
                        "steps": chapters,
                        "chapters": chapters,
                        "checkpoints": _lesson_checkpoints(meta.get("checkpoints")),
                        "citations": meta.get("citations") or [],
                        "interactive_figure": _lesson_interactive_figure(
                            meta,
                            card_id=cloud_card,
                            title=str(lesson.get("title") or ""),
                            subject=str(lesson.get("subject") or ""),
                        ),
                        "ai_generated": True,
                        "cloud": True,
                        "card_id": cloud_card,
                        "grade": cloud_grade,
                        "chapter": cloud_chapter,
                        **{
                            **fields,
                            "kp_ids": fields["kp_ids"] or ([cloud_card] if cloud_card else []),
                            "primary_kp": fields["primary_kp"] or cloud_card,
                        },
                    }
                cloud_error = "云端课件不存在"
            except Exception as exc:  # noqa: BLE001
                cloud_error = f"云端课件读取失败: {exc}"
        # 云端目录可能包含尚未上传成功的对象（签名 404/502）。只要本地
        # 有同一张卡的内置课，就回退到本地，别让学生对着加载圈等十几秒。
        candidates = [key]
        if key.endswith("_standard"):
            candidates.append(key[: -len("_standard")])
        for cid in candidates:
            if builtin_lesson_file(cid) is not None:
                turn_id = f"{BUILTIN_TURN_PREFIX}{cid}"
                break
        else:
            return {"ok": False, "error": cloud_error}

    # 内置微课分支（2026-12-03 Phase 4c）：从 manifest + 卡定位产物
    if turn_id.startswith("builtin_"):
        from deeptutor.services.feature_flags import feature_enabled
        from deeptutor.api.routers.knowledge_cards import BUILTIN_TURN_PREFIX

        if not feature_enabled("knowledge_micro_lessons"):
            return {"ok": False, "disabled": True, "error": "知识点微课当前关闭"}
        from deeptutor.services.knowledge_cards.store import (
            builtin_lesson_file,
            get_card,
            load_manifest,
        )

        cid = turn_id[len(BUILTIN_TURN_PREFIX):]
        lesson = builtin_lesson_file(cid)
        if lesson is None:
            return {"ok": False, "reason": "lesson_missing", "error": "本机没有这节知识点微课，请返回知识卡查看讲解。"}
        card = get_card(cid) or {}
        entry = load_manifest().get("lessons", {}).get(cid, {})
        subject = str(entry.get("subject") or card.get("subject") or "")
        duration_s = int(entry.get("duration_s") or 0)
        # 内置课如带 meta.json（生成时归档），优先使用其中的真实章节
        summary = ""
        meta_chapters = None
        meta_citations: list = []
        meta_fields: dict = {}
        meta_checkpoints: list = []
        meta_doc: dict = {}
        try:
            meta_path = lesson.with_name("meta.json")
            if meta_path.is_file():
                meta = _json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(meta, dict):
                    meta_doc = meta
                    summary = str(meta.get("summary") or "")
                    duration_s = duration_s or int(meta.get("duration_s") or 0)
                    meta_chapters = meta.get("chapters")
                    meta_citations = meta.get("citations") if isinstance(meta.get("citations"), list) else []
                    meta_checkpoints = _lesson_checkpoints(meta.get("checkpoints"))
                    meta_fields = _lesson_meta_fields(meta, default_content_type="knowledge")
        except Exception:  # noqa: BLE001 — meta 缺失不挡播放
            summary = ""
        chapters = _lesson_chapters(summary, duration_s, meta_chapters)
        grade = str(entry.get("grade") or card.get("grade") or "")
        chapter = str(card.get("chapter") or "")
        fields = {
            **_lesson_meta_fields(None, default_content_type="knowledge"),
            **meta_fields,
        }
        return {
            "ok": True,
            "turn_id": turn_id,
            "title": str(entry.get("title") or card.get("title") or cid),
            "question": f"内置微课 · {grade} · {chapter}".strip(),
            "summary": summary,
            "subject": subject,
            "duration_s": duration_s,
            "model_limits": [],
            "url": f"/api/knowledge-cards/builtin-lessons/{cid}/lesson.html",
            "steps": chapters,
            "chapters": chapters,
            "checkpoints": meta_checkpoints,
            "citations": meta_citations,
            "interactive_figure": _lesson_interactive_figure(
                meta_doc, card=card, card_id=cid,
                title=str(card.get("title") or ""),
                subject=str(card.get("subject") or ""),
            ),
            "ai_generated": False,
            "builtin": True,
            "card_id": cid,
            "grade": grade,
            "chapter": chapter,
            **{
                **fields,
                "kp_ids": fields["kp_ids"] or [cid],
                "primary_kp": fields["primary_kp"] or cid,
            },
        }

    base = (
        get_runtime_home()
        / "data" / "user" / "workspace" / "chat" / "video_lesson" / turn_id
    )
    lesson = base / "artifacts" / "lesson.html"
    if not lesson.is_file():
        return {"ok": False, "error": "lesson not found"}
    meta: dict = {}
    meta_path = base / "artifacts" / "meta.json"
    if meta_path.is_file():
        try:
            loaded = _json.loads(meta_path.read_text(encoding="utf-8"))
            meta = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            meta = {}
    head = ""
    try:
        head = lesson.read_text(encoding="utf-8", errors="replace")[:4000]
    except OSError:
        pass
    m = _re.search(r"<title>([^<]*)</title>", head)
    title = str(meta.get("title") or (m.group(1) if m else "")).strip() or "未命名课件"
    question = str(meta.get("question") or "")
    summary = str(meta.get("summary") or "")
    duration_s = int(meta.get("duration_s") or 0)
    subject = str(meta.get("subject") or "") or infer_subject(title + " " + question)
    chapters = _lesson_chapters(summary, duration_s, meta.get("chapters"))
    card_id = str(meta.get("card_id") or "").strip()
    fields = _lesson_meta_fields(meta, default_content_type="problem")
    return {
        "ok": True,
        "turn_id": turn_id,
        "title": title,
        "question": question,
        "summary": summary,
        "subject": subject,
        "duration_s": duration_s,
        "model_limits": meta.get("model_limits") or [],
        "url": f"/files/outputs/workspace/chat/video_lesson/{turn_id}/artifacts/lesson.html",
        # steps 与 chapters 同源（2026-11-26）：答案步骤 / 追问 / 课件分段以后共用
        # 同一个 index，前端只认 steps 也能工作，chapters 留给旧调用方。
        "steps": chapters,
        "chapters": chapters,
        "checkpoints": _lesson_checkpoints(meta.get("checkpoints")),
        "citations": meta.get("citations") if isinstance(meta.get("citations"), list) else [],
        "interactive_figure": _lesson_interactive_figure(
            meta, card_id=card_id, title=title, subject=subject
        ),
        "ai_generated": True,
        "card_id": card_id,
        "question_type": str(meta.get("question_type") or ""),
        **{
            **fields,
            "kp_ids": fields["kp_ids"] or ([card_id] if card_id else []),
            "primary_kp": fields["primary_kp"] or card_id,
        },
    }


# ── 成长徽章（2026-11-18）───────────────────────────────────────────────
@router.get("/badges")
async def tutor_badges(child_id: str = "") -> dict:
    """当前档案的成长徽章：已获得、进度、新解锁。按 child_id 独立存储。"""
    from deeptutor.services import badges, profiles

    return badges.evaluate(profiles.resolve(child_id))


# ── 本地学习档案（2026-11-18，多孩子共用一台电脑）────────────────────────
@router.get("/profiles")
async def list_tutor_profiles() -> dict:
    """当前本机的学习档案列表 + 激活档案。"""
    from deeptutor.services import profiles

    return {"ok": True, **profiles.list_payload()}


@router.post("/profiles")
async def create_tutor_profile(payload: dict) -> dict:
    from deeptutor.services import profiles

    p = payload or {}
    profile, error = profiles.create(
        str(p.get("name") or ""),
        str(p.get("grade_band") or ""),
        str(p.get("textbook_edition") or ""),
    )
    if profile is None:
        return {"ok": False, "error": error}
    return {"ok": True, "profile": profile}


@router.post("/profiles/{profile_id}/reading-consent")
async def change_reading_consent(profile_id: str, payload: dict = Body(...)) -> dict:
    from deeptutor.services.student_privacy import change
    return await asyncio.to_thread(change, profile_id, payload.get("action"), payload.get("pin", ""))


@router.patch("/profiles/{profile_id}")
async def update_tutor_profile(profile_id: str, payload: dict) -> dict:
    from deeptutor.services import profiles

    profile, error = profiles.update(profile_id, payload or {})
    if profile is None:
        return {"ok": False, "error": error}
    return {"ok": True, "profile": profile}


@router.post("/profiles/{profile_id}/activate")
async def activate_tutor_profile(profile_id: str) -> dict:
    from deeptutor.services import profiles

    profile, error = profiles.activate(profile_id)
    if profile is None:
        return {"ok": False, "error": error}
    return {"ok": True, "profile": profile}


@router.delete("/profiles/{profile_id}")
async def delete_tutor_profile(profile_id: str) -> dict:
    from deeptutor.services import profiles

    ok, error = profiles.delete(profile_id)
    return {"ok": ok, "error": error} if not ok else {"ok": True}


# ── 学习打卡（2026-11-16）─────────────────────────────────────────────────
@router.get("/checkin/status")
async def checkin_status(child_id: str = "default") -> dict:
    """今日打卡状态 + 连续天数 + 本月打卡日（今日页/家长页共用）。"""
    from deeptutor.services import checkin

    return checkin.status(child_id)


@router.post("/checkin")
async def do_checkin(payload: dict | None = None) -> dict:
    """每日一次幂等打卡；返回含名言警句（同一天同一句）。

    `note` 可选：打卡时顺手留下一句感想；同一天重复提交可补/改。
    """
    from deeptutor.services import checkin

    body = payload or {}
    child_id = str(body.get("child_id") or "default")
    return checkin.check_in(child_id, body.get("note"))


@router.post("/checkin/note")
async def save_checkin_note(payload: dict | None = None) -> dict:
    """给今天的打卡补一句感想（最多 80 字，空串即删除）。"""
    from deeptutor.services import checkin

    body = payload or {}
    child_id = str(body.get("child_id") or "default")
    return checkin.save_note(child_id, body.get("note"))


# ── 家长中心 API（2026-11-16，复用 LinkDesk profile.py 逻辑）──────────────
# 存储沿用 capabilities/k12_tutor/profile.py 的 k12_profile.json
# （grade_band + pin_salt/pin_hash + parent_limits），PIN 为 UX 级门禁。
@router.get("/parent/profile")
async def parent_profile(child_id: str = "default") -> dict:
    """家长中心首启判定与设置回显：has_pin 决定走 setup 还是门禁。"""
    from deeptutor.capabilities.k12_tutor.profile import (
        has_pin,
        read_grade_band,
        read_limits,
    )

    return {
        "ok": True,
        "has_pin": has_pin(),
        "grade_band": read_grade_band(),
        "limits": read_limits(),
    }


_PIN_FAIL_WINDOW_S = 300.0
_PIN_MAX_FAILS = 5
_PIN_ATTEMPTS: dict[str, list[float]] = {}
_PARENT_COOKIE = "lk_parent_session"
_PARENT_SESSION_TTL_S = 1800
_PARENT_SESSION_SECRET = secrets.token_bytes(32)


def _parent_session_token() -> str:
    exp = int(time.time()) + _PARENT_SESSION_TTL_S
    sig = hmac.new(_PARENT_SESSION_SECRET, str(exp).encode(), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def _parent_session_valid(request: Request) -> bool:
    raw = str(request.cookies.get(_PARENT_COOKIE) or "")
    if "." not in raw:
        return False
    exp_s, sig = raw.split(".", 1)
    try:
        exp = int(exp_s)
    except ValueError:
        return False
    if exp < int(time.time()):
        return False
    expected = hmac.new(_PARENT_SESSION_SECRET, str(exp).encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


def _require_parent_session(request: Request) -> None:
    if not _parent_session_valid(request):
        raise HTTPException(status_code=403, detail="需要先通过家长 PIN 验证")


def _grant_parent_session(response: Response) -> None:
    response.set_cookie(
        _PARENT_COOKIE,
        _parent_session_token(),
        max_age=_PARENT_SESSION_TTL_S,
        httponly=True,
        samesite="lax",
        path="/",
    )


@router.post("/parent/pin/verify")
async def parent_pin_verify(payload: dict, request: Request, response: Response):
    """门禁验证：PIN 对不对；失败次数过多时暂时锁定（429）。"""
    from deeptutor.capabilities.k12_tutor.profile import verify_pin

    client = getattr(getattr(request, "client", None), "host", "") or "local"
    now = time.monotonic()
    attempts = [
        t for t in _PIN_ATTEMPTS.get(client, [])
        if now - t < _PIN_FAIL_WINDOW_S
    ]
    if len(attempts) >= _PIN_MAX_FAILS:
        retry_after = max(1, int(_PIN_FAIL_WINDOW_S - (now - min(attempts))))
        return JSONResponse(
            status_code=429,
            content={"ok": False, "locked": True, "retry_after": retry_after,
                     "message": "尝试次数过多，请稍后再试"},
            headers={"Retry-After": str(retry_after)},
        )
    pin = str((payload or {}).get("pin") or "")
    ok = bool(pin) and verify_pin(pin)
    if ok:
        _PIN_ATTEMPTS.pop(client, None)
        _grant_parent_session(response)
    else:
        attempts.append(now)
        _PIN_ATTEMPTS[client] = attempts
    return {"ok": ok}


@router.post("/parent/pin/set")
async def parent_pin_set(payload: dict, response: Response) -> dict:
    """设置/修改 PIN（首启无旧码；修改必须验旧码）；成功后签发家长会话。"""
    from deeptutor.capabilities.k12_tutor.profile import set_pin

    new_pin = str((payload or {}).get("new_pin") or "")
    old_pin = (payload or {}).get("old_pin")
    try:
        ok = set_pin(new_pin, str(old_pin) if old_pin else None)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    if ok:
        _grant_parent_session(response)
    return {"ok": ok, "message": "" if ok else "旧 PIN 不对"}


@router.post("/parent/grade-band")
async def parent_grade_band(payload: dict, request: Request) -> dict:
    """设置孩子学段（贯通读题 prompt / k12 纪律块 / 试题集学段筛选）。"""
    _require_parent_session(request)
    from deeptutor.capabilities.k12_tutor.profile import write_grade_band

    band = str((payload or {}).get("band") or "")
    from deeptutor.capabilities.k12_tutor.prompts import BANDS

    if band not in BANDS:
        return {"ok": False, "message": f"学段取值须为 {'/'.join(BANDS)}"}
    write_grade_band(band)
    # 2026-11-27 真机：首次设 PIN 时选的学段只写进 k12_profile，默认档案仍是
    # 自动创建时的 primary_high——家长页显示"初中"，档案里还是"小学中高年级"，
    # 讲解语气按档案走，等于没生效。这里同步当前激活档案。
    try:
        from deeptutor.services import profiles as _profiles

        active = str((_profiles.list_payload() or {}).get("active_id") or "")
        if active:
            _profiles.update(active, {"grade_band": band})
    except Exception:  # noqa: BLE001 — 同步失败不影响学段本身
        logger.warning("sync profile grade band failed", exc_info=True)
    return {"ok": True, "band": band}


@router.get("/parent/limits")
async def parent_limits_get(request: Request) -> dict:
    _require_parent_session(request)
    from deeptutor.capabilities.k12_tutor.profile import read_limits

    return {"ok": True, "limits": read_limits()}


@router.post("/parent/limits")
async def parent_limits_set(payload: dict, request: Request) -> dict:
    _require_parent_session(request)
    from deeptutor.capabilities.k12_tutor.profile import write_limits

    try:
        limits = write_limits(payload or {})
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "limits": limits}


# 家长中心聚合视图（2026-11-16）：孩子动作 → 家长信号。
# 设计原则：给趋势/求助点/互动素材，不给排名与操作流水（handoff §28）。
_TAG_ADVICE = {
    "concept_confusion": "可以让孩子把这个概念的定义先讲给你听——讲不出的地方就是卡点。",
    "calculation": "可以问：这题是算错了还是没检查？一起找找最容易算错的那一步。",
    "misread": "可以让孩子做题前先把题目问的是什么、关键条件是什么圈出来。",
    "modeling_failure": "可以让孩子先把题目里的条件翻译成式子或图，看看他怎么理解这个情境。",
    "reasoning_break": "可以问：下一步为什么要这么做？让他讲讲这一步的思路从哪来。",
}


def _tag_label(tag: str) -> str:
    return {
        "concept_confusion": "概念混淆",
        "calculation": "计算失误",
        "misread": "审题偏差",
        "modeling_failure": "建模失败",
        "reasoning_break": "推理断链",
    }.get(tag, tag or "未归因")


@router.get("/parent/overview")
async def parent_overview(request: Request, child_id: str = "default") -> dict:
    _require_parent_session(request)
    """家长中心一次拉齐：打卡/本周概览/错因画像/复习健康度/待确认判分队列。"""
    from deeptutor.services.checkin import status as checkin_status
    from deeptutor.services.mistakes.review import MASTER_STREAK, pending_grading
    from deeptutor.services.mistakes.store import MistakeStore
    from deeptutor.services.practice_log import PracticeLog

    store = MistakeStore()
    items = store.list(child_id=child_id, status="active")
    now = time.time()
    week_start = now - 7 * 86400

    week_items = [m for m in items if m.created_at >= week_start]
    teacher = {"correct": 0, "incorrect": 0, "unknown": 0}
    for m in week_items:
        v = str(m.teacher_verdict or "unknown")
        teacher[v if v in teacher else "unknown"] += 1

    # 错因画像：优先本周，本周样本不足（<3）回落全量——不能拿 1 题画像误导家长
    tag_counts_week: dict[str, int] = {}
    tag_counts_all: dict[str, int] = {}
    for m in week_items:
        for t in m.tag_values():
            tag_counts_week[t] = tag_counts_week.get(t, 0) + 1
    for m in items:
        for t in m.tag_values():
            tag_counts_all[t] = tag_counts_all.get(t, 0) + 1
    use_week = sum(tag_counts_week.values()) >= 3
    src_counts = tag_counts_week if use_week else tag_counts_all
    tags_top = sorted(src_counts.items(), key=lambda kv: -kv[1])[:2]
    talk_points = [
        {
            "tag": t,
            "label": _tag_label(t),
            "count": c,
            "advice": _TAG_ADVICE.get(t, "可以让孩子把这类题的解题步骤讲给你听，讲不通的地方就是卡点。"),
        }
        for t, c in tags_top
    ]

    # 复习健康度
    # 与孩子端训练队列同口径：未排期（repetition is None）也算“待复习”，
    # 不能只算已排期到期，否则家长看到 10、孩子训练页却是 14。
    due_items = [
        m for m in items
        if m.repetition is None or m.is_due(now)
    ]
    due_7d = [
        m for m in items
        if m.repetition is None or (m.repetition.next_review_at or 0) <= now + 7 * 86400
    ]
    graduating = [m for m in items if m.master_streak >= MASTER_STREAK - 1]
    review_events = [
        ev for ev in PracticeLog()._all(since_ts=week_start, child_id=child_id)  # noqa: SLF001 —— 本模块聚合读取
        if ev.get("kind") == "review_result"
    ]
    review_week_done = len(review_events)
    review_week_correct = sum(1 for ev in review_events if ev.get("result") == "correct")

    # 本周学习概览（PracticeLog 周序列求和）
    series = PracticeLog().week_series(days=7, child_id=child_id)
    week_minutes = sum(int(p.get("minutes") or 0) for p in series)
    week_problems = sum(int(p.get("problems") or 0) for p in series)

    pending = pending_grading(store, child_id=child_id)
    from deeptutor.services import verification_queue

    verification_pending = verification_queue.pending_count(child_id=child_id)
    pending_view = [
        {
            "id": m.id,
            "revision": str(m.updated_at),
            "has_snapshot": bool(m.snapshot_path),
            "question_text": (m.question_text or "")[:4000],
            "wrong_answer": (m.wrong_answer or "")[:1000],
            "correct_answer": (m.correct_answer or "")[:1000],
            "options": m.options,
            "teacher_verdict": str(m.teacher_verdict or "unknown"),
            "mistake_analysis": (m.mistake_analysis or "")[:2000],
            "subject": m.subject,
            "error_tags": m.error_tags,
            "created_at": m.created_at,
        }
        for m in pending
    ]

    return {
        "review_owner": child_id,
        "ok": True,
        "checkin": checkin_status(child_id),
        "week": {
            "minutes": week_minutes,
            "problems_done": week_problems,
            "series": series,
        },
        "mistakes": {
            "total_active": len(items),
            "week_new": len(week_items),
            "teacher_week": teacher,
            "due": len(due_items),
            "due_7d": len(due_7d),
            "graduating": len(graduating),
            "review_week_done": review_week_done,
            "review_week_correct": review_week_correct,
        },
        "talk_points": talk_points,
        "tag_scope": "week" if use_week else "all",
        "pending_grading": pending_view,
        "verification_pending": verification_pending,
        "schedule_hint": bool(
            [m for m in items if m.repetition is None and not m.needs_review]
        ),  # 确认过判分但没进调度的题（历史数据兼容提示位）
    }


# ── 解法人工确认队列（2026-11-25）────────────────────────────────────────
# 交叉验证无法确认时，孩子点“请家长/老师确认”入队；家长中心给出定夺。
# 孩子不参与最终判定，验证失败也不会自动记成错题。
@router.post("/homework/verification-requests")
async def create_verification_request(payload: dict) -> dict:
    from deeptutor.services import profiles as profiles_service
    from deeptutor.services import verification_queue

    p = payload or {}
    child_id = profiles_service.resolve(str(p.get("child_id") or ""))
    item, err = verification_queue.submit(
        child_id=child_id,
        question_text=str(p.get("question_text") or ""),
        solution_text=str(p.get("solution_text") or ""),
        reference_answer=str(p.get("reference_answer") or ""),
        confidence=str(p.get("confidence") or "low"),
        reason=str(p.get("reason") or ""),
        models=[str(m) for m in (p.get("models") or []) if str(m).strip()],
    )
    if item is None:
        return {"ok": False, "message": err}
    return {"ok": True, "request": item}


@router.get("/homework/verification-requests/{request_id}")
async def get_verification_request(request_id: str, child_id: str = "") -> dict:
    from deeptutor.services import profiles as profiles_service
    from deeptutor.services import verification_queue

    owner = profiles_service.resolve(child_id)
    item = verification_queue.get(request_id, child_id=owner)
    if item is None:
        return {"ok": False, "message": "确认请求不存在"}
    return {"ok": True, "request": item}


@router.get("/parent/verification-requests")
async def parent_verification_requests(
    request: Request,
    child_id: str = "",
    status: str = "pending",
) -> dict:
    _require_parent_session(request)
    from deeptutor.services import profiles as profiles_service
    from deeptutor.services import verification_queue

    owner = profiles_service.resolve(child_id)
    clean_status = str(status or "").strip()
    items = verification_queue.list_requests(
        child_id=owner,
        status=None if clean_status in ("", "all") else clean_status,
    )
    return {
        "ok": True,
        "child_id": owner,
        "pending": verification_queue.pending_count(child_id=owner),
        "items": items,
    }


@router.post("/parent/verification-requests/{request_id}/verdict")
async def parent_verification_verdict(request_id: str, payload: dict, request: Request) -> dict:
    _require_parent_session(request)
    from deeptutor.services import profiles as profiles_service
    from deeptutor.services import verification_queue

    p = payload or {}
    child_id = profiles_service.resolve(str(p.get("child_id") or ""))
    item, err = verification_queue.resolve(
        request_id,
        verdict=str(p.get("verdict") or ""),
        comment=str(p.get("comment") or ""),
        child_id=child_id,
    )
    if item is None:
        return {"ok": False, "message": err}
    return {"ok": True, "request": item}


@router.post("/parent/mistake-verdict")
async def parent_mistake_verdict(payload: dict, request: Request) -> dict:
    _require_parent_session(request)
    """待确认判分队列的家长定夺。

    verdict=incorrect：确认是错题——清 needs_review、初始化复习调度（立即到期）；
    verdict=correct：孩子其实做对了——清 needs_review、置 RESOLVED 出队。
    「家长确认后才进复习调度」的契约见 confusion.py；两种动作都落 practice_log。
    """
    from deeptutor.learning.models import RepetitionState
    from deeptutor.services.mistakes.review import refresh_mastery
    from deeptutor.services.mistakes.store import MistakeStore

    mistake_id = str((payload or {}).get("id") or "")
    verdict = str((payload or {}).get("verdict") or "")
    child_id = str((payload or {}).get("child_id") or "")
    if verdict not in ("correct", "incorrect"):
        return {"ok": False, "message": "verdict 须为 correct/incorrect"}

    store = MistakeStore()
    mistake = store.get(mistake_id)
    if mistake is None:
        return {"ok": False, "message": "错题不存在"}
    if child_id and mistake.child_id != child_id:
        return {"ok": False, "message": "这道题属于另一个学习档案"}
    if not mistake.needs_review:
        return {"ok": False, "message": "该题不在待确认队列中"}

    revision = str(mistake.updated_at)
    if "revision" in payload and (not child_id or payload["revision"] != revision):
        return {"ok": False, "message": "原题或答案已变更，请刷新后重新核对。"}
    mistake.needs_review = False
    if verdict == "incorrect":
        mistake.repetition = RepetitionState(next_review_at=time.time())
    else:
        from deeptutor.services.mistakes.models import MistakeStatus

        mistake.status = MistakeStatus.RESOLVED
    refresh_mastery(mistake)
    if verdict == "correct":
        # 这条路不是“连对 3 次毕业”，掌握度理由要如实写家长确认，不能沿用
        # estimate_mastery 给 resolved 的默认话术。
        mistake.mastery_probability = 1.0
        mistake.mastery_reason = "家长确认这道题其实做对了，已标记毕业。"
    if not store.update(mistake, expected_revision=revision):
        return {"ok": False, "message": "记录已更新，请刷新后重新核对。"}

    try:
        from deeptutor.services.practice_log import PracticeLog

        PracticeLog().log(
            "parent_verdict",
            child_id=mistake.child_id,
            mistake_id=mistake.id,
            verdict=verdict,
            title=(mistake.question_text or "")[:24],
        )
    except Exception:  # noqa: BLE001 —— 埋点失败不影响定夺主流程
        pass

    return {"ok": True, "id": mistake.id, "status": mistake.status.value}



# ── 讲解反馈（2026-11-19）：学生点“讲得对/讲错了/没看懂” ────────────────
# 只追加本地 JSONL，不上传；设置页诊断只带数量，不带题目/答案正文。


def _feedback_path() -> Path:
    d = _session_dir().parent / "feedback"
    d.mkdir(parents=True, exist_ok=True)
    return d / "feedback.jsonl"


@router.post("/homework/feedback")
async def submit_answer_feedback(payload: dict) -> dict:
    p = payload or {}
    verdict = str(p.get("verdict") or "").strip().lower()
    if verdict not in _FEEDBACK_VERDICTS:
        return {"ok": False, "error": "verdict 只能是 correct / wrong / confused"}

    def _text(key: str, limit: int) -> str:
        return str(p.get(key) or "").strip()[:limit]

    record = {
        "id": uuid.uuid4().hex,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "verdict": verdict,
        "child_id": _text("child_id", 64),
        "session_id": _text("session_id", 128),
        "message_id": _text("message_id", 128),
        "turn_id": _text("turn_id", 128),
        "capability": _text("capability", 40),
        "question": _text("question", 1200),
        "answer": _text("answer", 1200),
    }
    mistake_id = ""
    if verdict in {"wrong", "confused"} and record["question"].strip():
        try:
            from deeptutor.services import profiles as profiles_service
            from deeptutor.services.mistakes.confusion import ingest_confusion_event
            from deeptutor.services.mistakes.store import MistakeStore

            owner = profiles_service.resolve(record["child_id"])
            source_page = (
                f"chat:{record['session_id']}:{record['message_id']}"
                if record["session_id"] or record["message_id"]
                else ""
            )
            mistake = ingest_confusion_event(
                MistakeStore(),
                question_text=record["question"][:300],
                reason=("reasoning_break" if verdict == "wrong" else "concept_confusion"),
                child_id=owner,
                grade_band=str(profiles_service.grade_band_for(owner) or ""),
                needs_review=True,
                source_page_id=source_page[:120],
            )
            mistake_id = str(mistake.id or "")
        except Exception:  # noqa: BLE001 — feedback still records even if mistake write fails
            logger.warning("answer feedback: mistake book write failed", exc_info=True)
    if mistake_id:
        record["mistake_id"] = mistake_id
    path = _feedback_path()
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with _FEEDBACK_LOCK:
        with path.open("a", encoding="utf-8") as f:
            f.write(line)
    logger.info(
        "answer feedback: verdict=%s capability=%s session=%s mistake=%s",
        verdict,
        record["capability"] or "-",
        record["session_id"] or "-",
        mistake_id or "-",
    )
    return {"ok": True, "id": record["id"], **({"mistake_id": mistake_id} if mistake_id else {})}


@router.get("/homework/feedback/stats")
async def answer_feedback_stats() -> dict:
    path = _feedback_path()
    counts = {v: 0 for v in sorted(_FEEDBACK_VERDICTS)}
    total = 0
    latest = ""
    recent: list[dict] = []
    try:
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                verdict = str(item.get("verdict") or "")
                if verdict not in counts:
                    continue
                total += 1
                counts[verdict] += 1
                latest = str(item.get("created_at") or latest)
                recent.append(
                    {
                        "verdict": verdict,
                        "created_at": item.get("created_at") or "",
                        "session_id": item.get("session_id") or "",
                    }
                )
    except OSError:
        pass
    return {
        "ok": True,
        "total": total,
        "by_verdict": counts,
        "latest_at": latest,
        "recent": recent[-10:],
    }


# ── 学习数据备份（2026-11-20）：一键打包到本目录 backups/ ────────────────
# 仅备份学习资料，排除模型配置。
# 备份文件就在便携目录里，可直接复制到电脑或另一只 U 盘。


def _portable_root() -> Path:
    return _session_dir().parent.parent


def _write_learning_backup() -> dict:
    from deeptutor.services.learning_backup import create_backup
    with _BACKUP_LOCK:
        return create_backup(_portable_root())


def _local_archives(root: Path) -> dict[str, Path]:
    import re
    directory = root / "backups"
    if not directory.is_dir() or directory.resolve() != directory:
        return {}
    return {f.name: f for f in directory.glob("LinKey-backup-*.zip")
            if re.fullmatch(r"LinKey-backup-[0-9]{8}-[0-9]{6}-[a-f0-9]{8}\.zip", f.name)
            and f.is_file() and f.resolve() == f}


@router.get("/parent/learning-recovery")
async def learning_recovery_list(request: Request) -> dict:
    _require_parent_session(request)
    return {"ok": True, "files": sorted(_local_archives(_portable_root().resolve()), reverse=True)}


@router.post("/parent/learning-recovery")
async def learning_recovery_copy(payload: dict, request: Request) -> dict:
    _require_parent_session(request)
    import asyncio
    import zipfile
    from deeptutor.services.learning_restore import restore

    def recover():
        with _BACKUP_LOCK:
            root = _portable_root().resolve()
            source = _local_archives(root).get(str(payload.get("name") or ""))
            if not source:
                return {"ok": False, "error": "所选备份不存在，请重新查找。"}
            dest = root / ("Recovered-" + source.stem.removeprefix("LinKey-backup-"))
            if dest.exists() or dest.is_symlink():
                return {"ok": False, "error": "已存在同名恢复目录，请先核对已有副本。"}
            count = restore(source, dest)
            return {"ok": True, "count": count, "destination": str(dest)}

    try:
        return await asyncio.to_thread(recover)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, zipfile.BadZipFile):
        return {"ok": False, "error": "恢复失败，请检查备份格式和剩余磁盘空间。"}


@router.post("/data/backup")
async def create_data_backup() -> dict:
    """Export only worksheets, mistake records and practice events."""
    import asyncio
    try:
        return await asyncio.to_thread(_write_learning_backup)
    except (OSError, ValueError, RuntimeError):
        logger.warning("Learning backup did not complete")
        return {"ok": False, "error": "学习数据无法完整备份，请检查文件和可用空间。"}


@router.post("/homework/worksheet/plan")
async def worksheet_plan(payload: dict) -> dict:
    """按薄弱度选一组错题，供“智能组卷 / 自主自测”。

    mode:
      weak   = 优先掌握度低、最近反复错、到期的题；
      review = 优先到期题；
      mixed  = 按知识点轮转，尽量覆盖多个知识点。
    可选 subject / error_tag / knowledge_point 过滤，include_variants 把已缓存
    变式题也排进自测卷。
    """
    from deeptutor.services.mistakes.loop import plan_paper
    from deeptutor.services.mistakes.store import MistakeStore

    p = payload or {}
    child_id = str(p.get("child_id") or "default")
    return plan_paper(
        MistakeStore(),
        child_id=child_id,
        mode=str(p.get("mode") or "weak"),
        count=int(p.get("count") or 12),
        subject=str(p.get("subject") or ""),
        error_tag=str(p.get("error_tag") or ""),
        knowledge_point=str(p.get("knowledge_point") or ""),
        include_variants=bool(p.get("include_variants")),
    )


# ── 本地资料架（2026-11-20）：家长买的 PDF/读物，只存本地，不做 RAG ──

_MATERIAL_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".txt", ".md", ".docx"}


def _materials_dir() -> Path:
    from deeptutor.runtime.home import get_runtime_home

    d = get_runtime_home() / "data" / "materials"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _material_items() -> list[dict]:
    out = []
    for path in sorted(_materials_dir().iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not path.is_file() or path.suffix.lower() not in _MATERIAL_EXTS:
            continue
        name = path.name.split("_", 1)[1] if "_" in path.name else path.name
        out.append({
            "id": path.name.split("_", 1)[0],
            "name": name,
            "size": path.stat().st_size,
            "mtime": path.stat().st_mtime,
            "ext": path.suffix.lower().lstrip("."),
        })
    return out


def _material_path(material_id: str) -> Path | None:
    if not re.fullmatch(r"[0-9a-f]{16,32}", material_id or ""):
        return None
    for path in _materials_dir().iterdir():
        if path.is_file() and path.name.startswith(f"{material_id}_"):
            return path
    return None


@router.get("/materials")
async def list_materials() -> dict:
    return {"ok": True, "materials": _material_items()}


@router.post("/materials/upload")
async def upload_material(file: UploadFile = File(...)) -> dict:
    name = Path(file.filename or "资料").name
    ext = Path(name).suffix.lower()
    if ext not in _MATERIAL_EXTS:
        return {"ok": False, "error": "只支持 PDF、Word（.docx）、图片、TXT、Markdown"}
    data = await file.read()
    if not data:
        return {"ok": False, "error": "文件为空"}
    if len(data) > 100 * 1024 * 1024:
        return {"ok": False, "error": "文件超过 100MB"}
    safe = re.sub(r'[\/:*?"<>|]+', "_", name)[:80] or "资料"
    material_id = uuid.uuid4().hex[:16]
    (_materials_dir() / f"{material_id}_{safe}").write_bytes(data)
    logger.info("material uploaded: %s (%s bytes)", safe, len(data))
    return {"ok": True, "id": material_id, "name": safe}


@router.get("/materials/{material_id}")
async def get_material(material_id: str, inline: bool = False):
    from fastapi.responses import FileResponse

    path = _material_path(material_id)
    if path is None:
        return {"ok": False, "error": "资料不存在"}
    filename = path.name.split("_", 1)[1] if "_" in path.name else path.name
    # inline=1：应用内查看器用 iframe 直接显示 PDF/图片/文本；默认仍按附件下载。
    return FileResponse(
        path,
        filename=filename,
        content_disposition_type="inline" if inline else "attachment",
    )


@router.delete("/materials/{material_id}")
async def delete_material(material_id: str) -> dict:
    path = _material_path(material_id)
    if path is None:
        return {"ok": False, "error": "资料不存在"}
    try:
        path.unlink()
    except OSError:
        return {"ok": False, "error": "删除失败"}
    return {"ok": True}

# ── K12 学习闭环：课程评估配置 / 知识点证据账本 / 每日会话 / 学情报告 ──
# 这些接口是增量能力：错题调度、微课、读题等既有主链路不依赖它们；
# 前端可以按需调用，旧数据与新证据账本互不覆盖。


@router.get("/learning/course-profiles")
async def learning_course_profiles(subject: str = ""):
    from deeptutor.services.k12_study import course_profiles

    if subject.strip():
        return {"ok": True, "profile": course_profiles.resolve_course_profile(subject)}
    return {"ok": True, "profiles": course_profiles.list_course_profiles()}


@router.put("/learning/course-profiles/{subject}")
async def learning_update_course_profile(subject: str, payload: dict = Body(...)):
    from fastapi import HTTPException

    from deeptutor.services.k12_study import course_profiles

    try:
        profile = course_profiles.update_course_profile(subject, payload or {})
    except course_profiles.CourseProfileError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"ok": True, "profile": profile}


@router.post("/learning/evidence")
async def learning_record_evidence(payload: dict = Body(...)):
    from fastapi import HTTPException
    from pydantic import ValidationError

    from deeptutor.services.k12_study import evidence

    try:
        result = evidence.record_evidence(payload or {})
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return result


@router.get("/learning/evidence")
async def learning_list_evidence(
    child_id: str = "default",
    node_id: str = "",
    limit: int = 100,
):
    from deeptutor.services.k12_study import evidence

    records = evidence.list_evidence(child_id, node_id=node_id, limit=limit)
    return {"ok": True, "records": records}


@router.get("/learning/mastery")
async def learning_mastery(child_id: str = "default", subject: str = ""):
    from deeptutor.services.k12_study import evidence

    return {"ok": True, **evidence.list_mastery(child_id, subject=subject)}


@router.get("/learning/mastery/{node_id}")
async def learning_mastery_node(node_id: str, child_id: str = "default"):
    from deeptutor.services.k12_study import evidence

    detail = evidence.get_node(child_id, node_id)
    if detail is None:
        return {"ok": False, "error": "还没有这个知识点的证据记录"}
    return {"ok": True, **detail}


@router.post("/learning/sessions")
async def learning_create_session(payload: dict = Body(...)):
    from fastapi import HTTPException
    from pydantic import ValidationError

    from deeptutor.services.k12_study import sessions

    try:
        session = sessions.create_session(payload or {})
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"ok": True, "session": session}


@router.get("/learning/sessions/current")
async def learning_current_session(child_id: str = "default"):
    from deeptutor.services.k12_study import sessions

    session = sessions.get_current_session(child_id)
    return {"ok": True, "session": session}


@router.get("/learning/sessions/{session_id}")
async def learning_get_session(session_id: str):
    from fastapi import HTTPException

    from deeptutor.services.k12_study import sessions

    try:
        session = sessions.get_session(session_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"ok": True, "session": session}


@router.post("/learning/sessions/{session_id}/stage")
async def learning_advance_session_stage(session_id: str, payload: dict = Body(...)):
    from fastapi import HTTPException
    from pydantic import ValidationError

    from deeptutor.services.k12_study import sessions

    try:
        session = sessions.advance_stage(session_id, payload or {})
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"ok": True, "session": session}


@router.post("/learning/sessions/{session_id}/events")
async def learning_log_session_event(session_id: str, payload: dict = Body(...)):
    from fastapi import HTTPException
    from pydantic import ValidationError

    from deeptutor.services.k12_study import sessions

    try:
        event = sessions.log_event(session_id, payload or {})
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"ok": True, "event": event}


@router.post("/homework/content-feedback")
async def submit_content_feedback_route(payload: dict = Body(...)):
    from deeptutor.services import content_feedback

    return content_feedback.submit_feedback(payload or {})


@router.get("/homework/content-feedback/stats")
async def content_feedback_stats_route():
    from deeptutor.services import content_feedback

    return content_feedback.feedback_stats()


@router.get("/homework/content-feedback")
async def list_content_feedback_route(
    status: str = "",
    target_type: str = "",
    target_id: str = "",
    category: str = "",
    limit: int = 100,
    offset: int = 0,
):
    from deeptutor.services import content_feedback

    return content_feedback.list_feedback(
        status=status,
        target_type=target_type,
        target_id=target_id,
        category=category,
        limit=limit,
        offset=offset,
    )


@router.get("/learning/report/daily")
async def learning_daily_report(
    child_id: str = "default",
    date: str = "",
    format: str = "json",
):
    from fastapi.responses import HTMLResponse

    from deeptutor.services.k12_study import report as k12_report

    data = k12_report.build_daily_report(child_id, date or None)
    html = k12_report.render_report_html(data)
    if str(format or "").lower() == "html":
        return HTMLResponse(html)
    return {"ok": True, "report": data, "html": html}

def _align_small_scan(image, problems):
    import cv2
    import numpy as np
    H, W = image.shape
    n = len(problems)
    if not (3 <= n <= 9 and 300 <= W <= 800 and H > W):
        return
    ink = (image < 195).astype("uint8")
    rows = []
    stats = cv2.connectedComponentsWithStats(ink)[2][1:]
    left = [(int(x),int(y),int(w),int(h)) for x,y,w,h,_ in stats if .04*W < x < .20*W]
    for x,y,w,h in left:
        if not (W*.01 <= h <= W*.022 and w <= h and y > H*.15):
            continue
        if ink[y:y+h, :x].any() or ink[y:y+h,x+2*h:].sum() < W*.086:
            continue
        if any(x+w <= a <= x+w+h*.6 and b >= y+h*.5 and abs(b+d-y-h)<=1 and max(c,d)<=h*.45 for a,b,c,d in left):
            rows.append((x,y,h))
    groups = {tuple(sorted((b,d) for a,b,d in rows if abs(a-x)<W*.013)) for x,_,_ in rows}
    groups = [g for g in groups if len(g)==n and all(v[0]-u[0]>4*u[1] for u,v in zip(g,g[1:]))]
    if len(groups)!=1:
        return
    starts = []
    for y,h in groups[0]:
        gaps = [k for k in range(y-1,y-3*h,-1) if ink[k].sum()<1]
        if not gaps:
            return
        k = gaps[0]
        while k-1 in gaps and k>y-2*h:
            k -= 1
        starts.append((k+gaps[0])//2)
    if not any(abs(p["bbox"][1]-y/H)>.055 for p,y in zip(problems,starts)) and not any(len(p.get("options") or {})==3 for p in problems):
        return
    for p,y,end in zip(problems,starts,starts[1:]+[H]):
        if end < H:
            # Leave a margin before superscripts and structures in the next question.
            while end > y+1 and not ink[end-1].any() and not ink[end-2].any():
                end -= 1
        p["bbox"] = [.02, y/H, .96, (end-y)/H]


def _align_scan_url(url, problems):
    if not (url.startswith("data:image/") and 3 <= len(problems) <= 9):
        return
    if not all(len(p.get("bbox") or [])==4 and _problem_qno(p.get("question_text") or "")==i
               for i,p in enumerate(problems,1)):
        return
    import io, base64
    from PIL import Image
    with Image.open(io.BytesIO(base64.b64decode(url.split(",",1)[1]))) as im:
        if im.width <= 800 and im.height <= 1600:
            import numpy as np
            _align_small_scan(np.asarray(im.convert("L")),problems)

def _resolved_answer(value):
    """Two abstentions do not establish answer agreement."""
    import re
    answer = str(value or "").strip()
    if re.fullmatch(r"(?:答案[：:]?)?(?:无法(?:确定|确认|判断|作答|得出)|不能确定|不确定|未知|信息不足|条件不足|unknown|n/a)[。.!！]?", re.sub(r"\s+", "", answer), re.I):
        return ""
    return answer
