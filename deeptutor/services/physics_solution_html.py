"""Physics solution → self-contained HTML animation deck.

The deck alternates per sub-question:

    Q1 animation → Q1 analysis → Q2 animation → Q2 analysis → ...

Every page has a persistent bottom pager (prev / next / page pills), so the
learner can compare the dynamic physical process with the symbolic derivation
section by section. The HTML is dependency-free (inline CSS + JS + SVG) and
works when opened directly, inside an iframe/srcdoc, or served as an artifact.
"""

from __future__ import annotations

import html as _html
import json
import re
from typing import Any

_SUBQ_RE = re.compile(
    r"(?m)^\s*(?:第\s*([0-9一二三四五六七八九十]+)\s*(?:小问|问|部分)|[（(]\s*([0-9一二三四五六七八九十]+)\s*[）)]|([①②③④⑤⑥⑦⑧⑨]))\s*"
)
_SENTENCE_RE = re.compile(r"(?<=[。！？；;!?])|\n+")
_FORMULA_RE = re.compile(
    r"[A-Za-z\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff_^{}]*\s*[=＝]\s*[^，。；;\n]{1,36}"
    r"|-?\d+(?:\.\d+)?\s*(?:m/s|m/s²|m/s2|km/h|m|cm|kg|N|J|W|Pa|Ω|V|A|s|℃|°C|rad/s)"
)
_CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _cn_to_int(token: str) -> int:
    if token.isdigit():
        return int(token)
    if token in _CN_NUM:
        return _CN_NUM[token]
    if token.startswith("十") and len(token) == 2 and token[1] in _CN_NUM:
        return 10 + _CN_NUM[token[1]]
    if len(token) == 2 and token[0] in _CN_NUM and token[1] == "十":
        return _CN_NUM[token[0]] * 10
    return 1


def split_subquestions(solution_text: str) -> list[dict[str, str]]:
    """Split a multi-part solution by (1)/(2)/第1问/① markers.

    Numbered solution steps like ``1. ...`` are intentionally *not* treated as
    sub-questions (they are steps inside one part). If no sub-question marker
    exists, the whole solution is one part.
    """
    text = str(solution_text or "").replace("\r\n", "\n").strip()
    if not text:
        return []
    matches = list(_SUBQ_RE.finditer(text))
    if not matches:
        return [{"label": "完整解答", "text": text}]
    parts: list[dict[str, str]] = []
    for idx, match in enumerate(matches):
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        token = next((g for g in match.groups() if g), str(idx + 1))
        label = f"第{token}小问" if not token.isdigit() else f"第{token}小问"
        if body:
            parts.append({"label": label, "text": body})
    if not parts:
        return [{"label": "完整解答", "text": text}]
    return parts


def _split_sentences(text: str, limit: int = 5) -> list[str]:
    rows: list[str] = []
    for piece in _SENTENCE_RE.split(str(text or "")):
        cleaned = re.sub(r"\s+", " ", piece).strip()
        if len(cleaned) < 3:
            continue
        rows.append(cleaned[:160])
        if len(rows) >= limit:
            break
    return rows


def _scene_kind(text: str) -> str:
    raw = str(text or "")
    if any(word in raw for word in ("电路", "电流", "电压", "电阻", "串联", "并联", "欧姆")):
        return "circuit"
    if any(word in raw for word in ("透镜", "折射", "反射", "光路", "焦距", "成像", "光线")):
        return "optics"
    if any(word in raw for word in ("波", "波长", "频率", "振幅", "声")):
        return "wave"
    if any(word in raw for word in ("受力", "摩擦力", "拉力", "重力", "支持力", "合力", "浮力", "压强", "杠杆", "滑轮")):
        return "force"
    if any(word in raw for word in ("圆周", "转动", "向心", "角速度")):
        return "motion"
    if any(word in raw for word in ("速度", "位移", "路程", "时间", "加速度", "匀加速", "匀减速", "匀速", "运动", "轨迹", "自由落体", "抛出", "碰撞")):
        return "motion"
    return "generic"


def _motion_phase_state(text: str, index: int, total: int) -> dict[str, Any]:
    raw = str(text or "")
    if any(word in raw for word in ("减速", "减速运动", "制动", "刹车")):
        trend = "decelerate"
    elif any(word in raw for word in ("加速", "匀加速", "自由落体", "越来越快")):
        trend = "accelerate"
    elif any(word in raw for word in ("静止", "平衡", "不动")):
        trend = "rest"
    else:
        trend = "uniform"
    progress = (index + 1) / max(1, total)
    return {
        "label": f"阶段 {index + 1}",
        "text": str(text or ""),
        "x": round(0.12 + 0.74 * progress, 3),
        "trend": trend,
    }


def build_scene(analysis_text: str, *, question_text: str = "", label: str = "") -> dict[str, Any]:
    """Build a lightweight deterministic animation scene from one sub-answer."""
    sentences = _split_sentences(analysis_text, limit=4)
    if not sentences:
        sentences = [str(analysis_text or "").strip()[:120] or "按题意分析运动过程"]
    phases = [_motion_phase_state(sentence, idx, len(sentences)) for idx, sentence in enumerate(sentences)]
    kind = _scene_kind(f"{question_text} {analysis_text}")
    highlights: list[str] = []
    for match in _FORMULA_RE.finditer(str(analysis_text or "")):
        value = re.sub(r"\s+", " ", match.group(0)).strip()
        if value and value not in highlights:
            highlights.append(value[:42])
        if len(highlights) >= 4:
            break
    if not highlights:
        highlights = [f"{label or '本小问'}：{sentences[0][:36]}"]
    return {
        "kind": kind,
        "title": label or "物理过程动画",
        "phases": phases,
        "highlights": highlights,
        "duration_ms": max(1600, min(5200, len(phases) * 1150)),
    }


def build_deck(
    question_text: str,
    solution_text: str,
    *,
    subject: str = "physics",
    parts: list[dict[str, Any]] | None = None,
    title: str = "",
) -> dict[str, Any]:
    """Create the structured deck used by the HTML renderer/tests."""
    question = str(question_text or "").strip()
    solution = str(solution_text or "").strip()
    if not solution:
        return {"ok": False, "error": "solution_text 不能为空", "parts": [], "pages": []}

    clean_parts: list[dict[str, str]] = []
    if isinstance(parts, list) and parts:
        for index, part in enumerate(parts, start=1):
            if not isinstance(part, dict):
                continue
            body = str(part.get("analysis") or part.get("solution") or part.get("text") or "").strip()
            if not body:
                continue
            clean_parts.append({
                "label": str(part.get("label") or part.get("title") or f"第{index}小问").strip(),
                "text": body,
            })
    if not clean_parts:
        clean_parts = split_subquestions(solution)
    if not clean_parts:
        clean_parts = [{"label": "完整解答", "text": solution}]

    deck_parts: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    for index, part in enumerate(clean_parts, start=1):
        label = part["label"] or f"第{index}小问"
        scene = build_scene(part["text"], question_text=question, label=label)
        item = {
            "index": index,
            "label": label,
            "analysis": part["text"],
            "scene": scene,
        }
        deck_parts.append(item)
        pages.append({
            "index": len(pages) + 1,
            "part_index": index,
            "part_label": label,
            "type": "animation",
            "title": f"{label} · 动画",
            "scene": scene,
        })
        pages.append({
            "index": len(pages) + 1,
            "part_index": index,
            "part_label": label,
            "type": "analysis",
            "title": f"{label} · 解析",
            "analysis": part["text"],
            "highlights": scene["highlights"],
            "scene_kind": scene["kind"],
        })
    return {
        "ok": True,
        "title": str(title or "物理过程动画解析").strip()[:80],
        "subject": str(subject or "physics"),
        "question_text": question,
        "parts": deck_parts,
        "pages": pages,
    }


def _json_for_script(data: Any) -> str:
    raw = json.dumps(data, ensure_ascii=False)
    return raw.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def render_html(deck: dict[str, Any]) -> str:
    """Render a dependency-free, keyboard-accessible HTML deck."""
    if not deck.get("ok"):
        return f"<!DOCTYPE html><html lang=\"zh-CN\"><meta charset=\"utf-8\"><body><p>{_html.escape(str(deck.get('error') or '生成失败'))}</p></body></html>"
    payload = {
        "title": deck.get("title") or "物理过程动画解析",
        "subject": deck.get("subject") or "physics",
        "question": deck.get("question_text") or "",
        "parts": deck.get("parts") or [],
        "pages": deck.get("pages") or [],
    }
    title = _html.escape(str(payload["title"]))
    question_html = _html.escape(str(payload["question"]))[:1200]
    data_json = _json_for_script(payload)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  :root {{ color-scheme: light; --ink:#1e2a36; --muted:#5f7182; --line:#dbe5ee; --bg:#f4f8fb; --card:#ffffff; --blue:#1565c0; --teal:#0f766e; --amber:#b45309; --shadow:0 12px 30px rgba(21,55,90,.10); }}
  * {{ box-sizing: border-box; }}
  html, body {{ margin:0; padding:0; background:linear-gradient(160deg,#eef6fb,#f8fbfd 55%,#eef7f3); color:var(--ink); font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; }}
  body {{ min-height:100vh; display:flex; flex-direction:column; }}
  .topbar {{ padding:16px 22px 10px; display:flex; align-items:flex-start; gap:12px; justify-content:space-between; }}
  .eyebrow {{ margin:0 0 4px; color:var(--teal); font-size:12px; font-weight:700; letter-spacing:.08em; }}
  h1 {{ margin:0; font-size:20px; line-height:1.35; }}
  .question {{ margin:8px 0 0; color:var(--muted); font-size:13px; line-height:1.65; max-width:90ch; white-space:pre-wrap; }}
  .hint {{ flex:0 0 auto; border:1px solid var(--line); background:#fff; border-radius:999px; padding:6px 10px; font-size:11px; color:var(--muted); white-space:nowrap; }}
  .stage-wrap {{ flex:1; display:flex; align-items:stretch; justify-content:center; padding:8px 16px 0; min-height:0; }}
  #stage {{ width:min(1040px,100%); min-height:360px; border:1px solid var(--line); border-radius:22px; background:var(--card); box-shadow:var(--shadow); padding:18px 20px; display:flex; flex-direction:column; }}
  .slide-head {{ display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:12px; }}
  .pill {{ display:inline-flex; align-items:center; gap:5px; border-radius:999px; padding:5px 10px; font-size:12px; font-weight:650; background:#e8f1fb; color:var(--blue); }}
  .pill.analysis {{ background:#e8f6f2; color:var(--teal); }}
  .slide-title {{ margin:0; font-size:16px; }}
  .slide-body {{ flex:1; display:flex; flex-direction:column; min-height:0; }}
  .anim-box {{ position:relative; border-radius:16px; background:linear-gradient(180deg,#f8fbff,#eef6f5); border:1px solid #e2ebf2; padding:10px 12px 8px; overflow:hidden; }}
  .anim-svg {{ width:100%; height:auto; display:block; max-height:300px; }}
  .phase-caption {{ margin:6px 2px 0; font-size:13px; color:var(--ink); line-height:1.55; min-height:36px; }}
  .readouts {{ display:flex; flex-wrap:wrap; gap:6px; margin-top:8px; }}
  .readout {{ font:12px/1.3 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; background:#fff; border:1px solid #d9e6ee; border-radius:8px; padding:5px 8px; color:#23415a; }}
  .controls {{ display:flex; gap:8px; flex-wrap:wrap; margin-top:10px; }}
  button {{ font:inherit; cursor:pointer; border:1px solid var(--line); background:#fff; color:var(--ink); border-radius:10px; padding:8px 12px; font-size:13px; }}
  button:hover {{ border-color:#9bbbd5; }}
  button:disabled {{ opacity:.4; cursor:not-allowed; }}
  .btn-primary {{ background:var(--blue); color:#fff; border-color:var(--blue); }}
  .analysis-box {{ display:flex; flex-direction:column; gap:10px; overflow:auto; }}
  .analysis-text {{ margin:0; white-space:pre-wrap; line-height:1.85; font-size:14.5px; background:#fbfdff; border:1px solid #e2ebf2; border-radius:14px; padding:13px 15px; }}
  .highlight-row {{ display:flex; flex-wrap:wrap; gap:7px; }}
  .highlight {{ background:#fff7e7; border:1px solid #f1d59a; color:#7a4a05; border-radius:9px; padding:6px 9px; font-size:12.5px; }}
  .correspondence {{ font-size:12px; color:var(--muted); }}
  .pager {{ width:min(1040px,100%); margin:0 auto; padding:12px 16px 16px; display:flex; align-items:center; gap:10px; flex-wrap:wrap; }}
  .pager-nav {{ display:flex; gap:7px; align-items:center; }}
  .pager-pills {{ flex:1; display:flex; gap:6px; overflow-x:auto; padding:2px 0; min-width:200px; }}
  .page-pill {{ flex:0 0 auto; border-radius:999px; padding:6px 10px; font-size:11.5px; border:1px solid var(--line); background:#fff; color:var(--muted); white-space:nowrap; }}
  .page-pill.anim {{ border-color:#c7ddf2; }}
  .page-pill.an {{ border-color:#c6e7dc; }}
  .page-pill[aria-current="true"] {{ background:#173b5e; color:#fff; border-color:#173b5e; }}
  .pager-status {{ font-size:12px; color:var(--muted); white-space:nowrap; }}
  @media (max-width:640px) {{ .topbar {{ padding:12px 14px 8px; }} .hint {{ display:none; }} .stage-wrap {{ padding:6px 10px 0; }} #stage {{ padding:14px; border-radius:16px; }} .pager {{ padding:10px; }} }}
  @media print {{ .pager, .controls, .hint {{ display:none !important; }} body {{ background:#fff; }} #stage {{ box-shadow:none; }} }}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <p class="eyebrow">LinkTutor · 物理过程动画解析</p>
    <h1>{title}</h1>
    {f'<p class="question">{question_html}</p>' if question_html else ''}
  </div>
  <span class="hint">← → 翻页 · 动画与解析逐段对照</span>
</header>
<div class="stage-wrap"><main id="stage" aria-live="polite"></main></div>
<nav id="pager" class="pager" aria-label="解析分页导航">
  <div class="pager-nav">
    <button type="button" id="prev-btn" aria-label="上一页">‹ 上一页</button>
    <button type="button" id="next-btn" class="btn-primary" aria-label="下一页">下一页 ›</button>
  </div>
  <div class="pager-pills" id="pager-pills"></div>
  <span class="pager-status" id="pager-status"></span>
</nav>
<script id="lesson-data" type="application/json">{data_json}</script>
<script>
(function () {{
  const DATA = JSON.parse(document.getElementById('lesson-data').textContent || '{{}}');
  const stage = document.getElementById('stage');
  const pills = document.getElementById('pager-pills');
  const status = document.getElementById('pager-status');
  const prevBtn = document.getElementById('prev-btn');
  const nextBtn = document.getElementById('next-btn');
  const pages = Array.isArray(DATA.pages) ? DATA.pages : [];
  let current = 0;
  let raf = 0;
  let playing = false;
  let phaseIndex = 0;
  let phaseStart = 0;
  let phaseDuration = 1050;

  function esc(s) {{ return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c])); }}

  function renderPills() {{
    pills.innerHTML = '';
    pages.forEach((page, idx) => {{
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'page-pill ' + (page.type === 'animation' ? 'anim' : 'an');
      b.textContent = (idx + 1) + '. ' + (page.type === 'animation' ? '动画' : '解析') + ' · ' + page.part_label;
      b.setAttribute('aria-current', idx === current ? 'true' : 'false');
      b.addEventListener('click', () => go(idx));
      pills.appendChild(b);
    }});
  }}

  function drawScene(scene, phaseIdx, progress) {{
    const kind = scene.kind || 'motion';
    const phase = scene.phases[Math.min(phaseIdx, scene.phases.length - 1)] || {{}};
    const p = Math.max(0, Math.min(1, progress));
    const x = 60 + 740 * (0.18 + 0.64 * p);
    const accent = kind === 'optics' ? '#0f766e' : kind === 'circuit' ? '#b45309' : '#1565c0';
    let body = '';
    if (kind === 'circuit') {{
      body = `<rect x="110" y="88" width="640" height="150" rx="26" fill="#fff8ef" stroke="#d9b48a" stroke-width="3"/>
        <path d="M110 163 H310 M490 163 H750" stroke="#b45309" stroke-width="4" stroke-linecap="round" stroke-dasharray="${{Math.max(4, 18 * p + 6)}} 10"/>
        <circle cx="310" cy="163" r="27" fill="#fff" stroke="#b45309" stroke-width="4"/><text x="310" y="169" text-anchor="middle" font-size="18" fill="#8a4b08">R</text>
        <rect x="430" y="133" width="60" height="60" rx="11" fill="#fff" stroke="#1565c0" stroke-width="4"/><text x="460" y="170" text-anchor="middle" font-size="17" fill="#1565c0">V</text>
        <circle cx="640" cy="163" r="18" fill="${{accent}}" opacity="${{0.35 + 0.65 * p}}"/>`;
    }} else if (kind === 'optics') {{
      body = `<line x1="70" y1="170" x2="770" y2="170" stroke="#8aa4b8" stroke-width="2" stroke-dasharray="7 7"/>
        <ellipse cx="420" cy="170" rx="24" ry="72" fill="#e8f7f3" stroke="#0f766e" stroke-width="3"/>
        <path d="M90 90 L420 170 L700 238" fill="none" stroke="#1565c0" stroke-width="4" stroke-dasharray="${{Math.max(6, 20 * p + 8)}} 12"/>
        <path d="M90 238 L420 170 L700 108" fill="none" stroke="#0f766e" stroke-width="4" stroke-dasharray="${{Math.max(6, 24 * p + 8)}} 12"/>
        <text x="430" y="43" text-anchor="middle" font-size="15" fill="#0f766e">光路（动画示意）</text>`;
    }} else {{
      body = `<line x1="70" y1="225" x2="770" y2="225" stroke="#9fb4c7" stroke-width="3" stroke-linecap="round"/>
        <line x1="70" y1="225" x2="${{Math.min(770, 70 + 700 * (0.18 + 0.64 * p))}}" y2="225" stroke="${{accent}}" stroke-width="6" stroke-linecap="round"/>
        <circle cx="${{x}}" cy="185" r="25" fill="${{accent}}" opacity="0.92"/>
        <path d="M${{x - 26}} 172 L${{x - 48}} 158 M${{x - 26}} 198 L${{x - 48}} 212" stroke="${{accent}}" stroke-width="4" stroke-linecap="round" opacity="0.55"/>
        <text x="${{x}}" y="139" text-anchor="middle" font-size="15" fill="#23415a">物体</text>
        <text x="74" y="264" font-size="13" fill="#5f7182">起点</text><text x="742" y="264" text-anchor="end" font-size="13" fill="#5f7182">终点</text>`;
    }}
    return `<svg class="anim-svg" viewBox="0 0 840 300" role="img" aria-label="物理过程动画">
      <defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="#b45309"/></marker></defs>
      <rect x="1" y="1" width="838" height="298" rx="18" fill="#fff"/>
      <text x="24" y="30" font-size="13" font-weight="700" fill="#5f7182">${{esc(scene.title || '物理过程')}} · ${{esc(kind)}}</text>
      ${{body}}
    </svg>
    <p class="phase-caption"><strong>${{esc(phase.label || '阶段')}}</strong>：${{esc(phase.text || '')}}</p>
    <div class="readouts">${{(scene.highlights || []).map(h => `<span class="readout">${{esc(h)}}</span>`).join('')}}</div>`;
  }}

  function renderAnimation(page) {{
    const scene = page.scene || {{phases: [], highlights: []}};
    stage.innerHTML = `<div class="slide-head"><span class="pill">动画 · ${{esc(page.part_label)}}</span><h2 class="slide-title">${{esc(page.title)}}</h2></div>
      <div class="slide-body"><div class="anim-box" id="anim-box">${{drawScene(scene, 0, 0)}}</div>
      <div class="controls"><button type="button" id="play-btn" class="btn-primary">▶ 播放</button><button type="button" id="replay-btn">↻ 重播</button><span class="correspondence">看完动画后点右下角「下一页」看这一段解析。</span></div></div>`;
    const box = document.getElementById('anim-box');
    const playBtn = document.getElementById('play-btn');
    const replayBtn = document.getElementById('replay-btn');
    playing = false;
    phaseIndex = 0;
    phaseStart = 0;
    const total = Math.max(1, scene.phases.length);
    const update = (p) => {{ box.innerHTML = drawScene(scene, Math.floor(p * total), (p * total) % 1); }};
    const tick = (ts) => {{
      if (!playing) return;
      if (!phaseStart) phaseStart = ts - (phaseIndex * phaseDuration) % (total * phaseDuration);
      const elapsed = ts - phaseStart;
      const totalMs = total * phaseDuration;
      const p = Math.min(1, elapsed / totalMs);
      update(p);
      if (elapsed >= totalMs) {{ playing = false; playBtn.textContent = '▶ 播放'; return; }}
      raf = requestAnimationFrame(tick);
    }};
    playBtn.addEventListener('click', () => {{
      if (playing) {{ playing = false; cancelAnimationFrame(raf); playBtn.textContent = '▶ 播放'; return; }}
      playing = true; phaseStart = 0; playBtn.textContent = '⏸ 暂停'; raf = requestAnimationFrame(tick);
    }});
    replayBtn.addEventListener('click', () => {{
      cancelAnimationFrame(raf); phaseStart = 0; phaseIndex = 0; update(0); playing = false; playBtn.textContent = '▶ 播放';
    }});
  }}

  function renderAnalysis(page) {{
    stage.innerHTML = `<div class="slide-head"><span class="pill analysis">解析 · ${{esc(page.part_label)}}</span><h2 class="slide-title">${{esc(page.title)}}</h2></div>
      <div class="slide-body analysis-box">
        <div class="highlight-row">${{(page.highlights || []).map(h => `<span class="highlight">${{esc(h)}}</span>`).join('')}}</div>
        <p class="analysis-text">${{esc(page.analysis || '')}}</p>
        <p class="correspondence">对应上一页动画：${{esc(page.scene_kind || 'motion')}} 过程；可返回上一页重看动画，再对照这里的推导。</p>
      </div>`;
  }}

  function render() {{
    cancelAnimationFrame(raf); playing = false;
    const page = pages[current];
    if (!page) return;
    if (page.type === 'animation') renderAnimation(page); else renderAnalysis(page);
    renderPills();
    status.textContent = `${{current + 1}} / ${{pages.length}} 页`;
    prevBtn.disabled = current === 0;
    nextBtn.disabled = current === pages.length - 1;
    nextBtn.textContent = current === pages.length - 1 ? '已到最后一页' : '下一页 ›';
    stage.scrollIntoView({{ block: 'nearest' }});
  }}

  function go(index) {{
    current = Math.max(0, Math.min(pages.length - 1, index));
    render();
  }}

  prevBtn.addEventListener('click', () => go(current - 1));
  nextBtn.addEventListener('click', () => go(current + 1));
  document.addEventListener('keydown', (e) => {{
    if (e.key === 'ArrowLeft') go(current - 1);
    if (e.key === 'ArrowRight') go(current + 1);
  }});
  render();
}})();
</script>
</body>
</html>"""


def render_physics_solution_html(
    question_text: str,
    solution_text: str,
    *,
    subject: str = "physics",
    parts: list[dict[str, Any]] | None = None,
    title: str = "",
) -> dict[str, Any]:
    deck = build_deck(question_text, solution_text, subject=subject, parts=parts, title=title)
    if not deck.get("ok"):
        return {"ok": False, "error": deck.get("error") or "生成失败", "html": "", "pages": []}
    return {
        "ok": True,
        "html": render_html(deck),
        "pages": len(deck["pages"]),
        "parts_count": len(deck["parts"]),
        "title": deck["title"],
        "page_order": [page["type"] for page in deck["pages"]],
    }


__all__ = [
    "build_deck",
    "build_scene",
    "render_html",
    "render_physics_solution_html",
    "split_subquestions",
]
