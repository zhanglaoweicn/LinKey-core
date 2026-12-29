"""LinKey video lesson runtime: install once, compile per lesson, wrap in a page.

The model writes ``Lesson.tsx`` against the shipped kit (``remotion/kit.tsx``).
``build.mjs`` compiles it with esbuild, renders sample frames in a
WebAssembly JavaScript sandbox, and bundles it with the LinKey player.
The page this module writes is self-contained: the learner's browser plays the
composition live, so no video file is ever encoded on the server.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from html import escape
import json
import os
from pathlib import Path
import shutil

from deeptutor.services.path_service import get_path_service
from deeptutor.services.sandbox.backends import RestrictedSubprocessBackend
from deeptutor.services.sandbox.spec import ExecRequest, ExecResult, ResourceLimits

ASSETS_DIR = Path(__file__).resolve().parent / "remotion"
KIT_FILES = ("kit.tsx", "scene_spec.tsx", "figures.tsx", "china_outline.json", "voice.ts")
BUILD_TIMEOUT_S = 600
INSTALL_TIMEOUT_S = 900
RENDER_TIMEOUT_S = 180

_install_lock = asyncio.Lock()


class VideoLessonRuntimeError(RuntimeError):
    """The Node toolchain for video lessons is missing or could not be installed."""


@dataclass
class BuildResult:
    ok: bool
    stage: str
    errors: list[str] = field(default_factory=list)
    frames: list[dict] = field(default_factory=list)
    scenes: list[dict] = field(default_factory=list)


def runtime_dir() -> Path:
    """Where the npm packages live; ``DEEPTUTOR_REMOTION_RUNTIME`` overrides the default."""
    override = os.environ.get("DEEPTUTOR_REMOTION_RUNTIME", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return get_path_service().get_runtime_state_dir() / "remotion"


def _node() -> str:
    node = shutil.which("node")
    if not node:
        raise VideoLessonRuntimeError(
            "Video lessons need Node.js 22+ on the server (the `node` command was not found)."
        )
    return node


def _installed(root: Path) -> bool:
    manifest = json.loads((ASSETS_DIR / "package.json").read_text(encoding="utf-8"))
    for name, version in manifest["dependencies"].items():
        pkg = root / "node_modules" / name / "package.json"
        if not pkg.is_file():
            return False
        if json.loads(pkg.read_text(encoding="utf-8")).get("version") != version:
            return False
    return True


async def _run_tool(
    argv: list[str], *, timeout: int, cwd: Path | None = None, env: dict[str, str] | None = None
) -> ExecResult:
    """Run trusted tooling with bounded output and cancellation of its process tree.

    Model code runs inside WebAssembly, never in the host JavaScript context.
    This subprocess owns the trusted compiler and the Wasm interpreter.
    """
    return await RestrictedSubprocessBackend(inherit_virtualenv=False).exec(
        ExecRequest.of_argv(
            argv,
            workdir=str(cwd) if cwd else "",
            env=env or {},
            limits=ResourceLimits(timeout_s=timeout, max_output_chars=64_000),
        )
    )


def _require_success(result: ExecResult, action: str) -> None:
    if not result.ok or result.exit_code != 0:
        detail = result.error or result.stderr or result.stdout
        if result.timed_out:
            detail = "timed out"
        raise VideoLessonRuntimeError(f"{action} failed: {detail[-1500:]}")


async def ensure_runtime() -> Path:
    """Prepare pinned tooling and the isolated renderer; never fall back to host execution."""
    _node()
    root = runtime_dir()
    async with _install_lock:
        if not _installed(root):
            # Public Windows builds leave licensing and installation to the user.
            import sys
            if (Path(sys.executable).parent.parent / "base.json").is_file():
                raise VideoLessonRuntimeError(
                    "内置课件工具不完整。请使用 LinKey 完整安装包修复。"
                )
            npm = shutil.which("npm")
            if not npm:
                raise VideoLessonRuntimeError("Video lessons need npm to install the lesson compiler.")
            root.mkdir(parents=True, exist_ok=True)
            for name in ("package.json", "package-lock.json"):
                shutil.copy(ASSETS_DIR / name, root / name)
            result = await _run_tool(
                [npm, "ci", "--no-audit", "--no-fund", "--omit=dev"],
                timeout=INSTALL_TIMEOUT_S,
                cwd=root,
            )
            _require_success(result, "Installing lesson tools")
            if not _installed(root):
                raise VideoLessonRuntimeError(
                    "Installed lesson tools do not match the manifest."
                )
    return root


def prepare_workdir(work_dir: Path, code: str, voice: str | None = None) -> Path:
    """Write the lesson next to a fresh copy of the kit and return the lesson path.

    ``voice`` is the generated ``voice.ts`` module; without it the kit's empty default is used.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    for name in KIT_FILES:
        shutil.copy(ASSETS_DIR / name, work_dir / name)
    if voice is not None:
        (work_dir / "voice.ts").write_text(voice, encoding="utf-8")
    lesson = work_dir / "Lesson.tsx"
    lesson.write_text(code, encoding="utf-8")
    return lesson


#: Fixed entry for scene-spec lessons. The model only writes lesson-spec.json;
#: this file and scene_spec.tsx are trusted, shipped code.
SPEC_LESSON = """import spec from "./lesson-spec.json";
import {buildScenes, SpecLesson} from "./scene_spec";
import {lessonLength} from "./kit";
const scenes = buildScenes(spec);
export const LESSON = {fps: 30, width: 1920, height: 1080, durationInFrames: lessonLength(scenes)};
export const Lesson = () => <SpecLesson spec={spec} />;
"""


def prepare_workdir_spec(
    work_dir: Path, spec: dict[str, object], voice: str | None = None
) -> Path:
    """Write a scene-spec lesson next to the trusted kit + fixed renderer."""
    work_dir.mkdir(parents=True, exist_ok=True)
    for name in KIT_FILES:
        shutil.copy(ASSETS_DIR / name, work_dir / name)
    if voice is not None:
        (work_dir / "voice.ts").write_text(voice, encoding="utf-8")
    (work_dir / "lesson-spec.json").write_text(
        json.dumps(spec, ensure_ascii=False), encoding="utf-8"
    )
    lesson = work_dir / "Lesson.tsx"
    lesson.write_text(SPEC_LESSON, encoding="utf-8")
    return lesson


async def build_lesson(
    lesson: Path, bundle: Path, timeout_s: float | None = None
) -> BuildResult:
    """Compile the lesson and validate it through the deployment-independent JS sandbox."""
    root = await ensure_runtime()
    result = await _run_tool(
        [_node(), str(ASSETS_DIR / "build.mjs"), str(lesson), str(bundle)],
        timeout=min(BUILD_TIMEOUT_S, timeout_s) if timeout_s else BUILD_TIMEOUT_S,
        env={
            "DEEPTUTOR_REMOTION_RUNTIME": str(root),
            "DEEPTUTOR_RENDER_TIMEOUT_MS": str(RENDER_TIMEOUT_S * 1000),
        },
    )
    if result.timed_out:
        return BuildResult(False, "timeout", [f"build did not finish within {BUILD_TIMEOUT_S}s"])
    lines = result.stdout.strip().splitlines()
    try:
        data = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError):
        return BuildResult(False, "build", [(result.error or result.stderr or "no output")[-1500:]])
    return BuildResult(
        ok=bool(data.get("ok")) and result.ok and result.exit_code == 0,
        stage=str(data.get("stage", "")),
        errors=[str(e) for e in data.get("errors") or []],
        frames=list(data.get("frames") or []),
        scenes=list(data.get("scenes") or []),
    )


PAGE = """<!doctype html>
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
/* 片头标题卡（2026-11-17）：播放器初始是白屏，学生不知道这段讲什么。
   覆盖在播放器上，pointer-events 穿透——第一次点击既开始播放又淡出这张卡。 */
#lk-intro {{
  position: absolute; top: 0; left: 50%; transform: translateX(-50%);
  width: 100%; max-width: 1280px; aspect-ratio: 16 / 9; z-index: 10;
  display: flex; flex-direction: column; justify-content: center; align-items: center;
  padding: 0 72px; text-align: center; background: #fdfcf9; pointer-events: none;
  transition: opacity .45s ease; border-bottom: 1px solid #e6decc;
}}
#lk-intro.is-hidden {{ opacity: 0; visibility: hidden }}
/* 标题锚在卡片正中；kicker / 播放提示绝对定位挂在上下，不参与居中计算 */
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
/* 讲解边界（2026-11-23）：本题做了哪些理想化，写在播放器下方，不像弹窗打扰观看 */
#lk-limits {{
  max-width: 1280px; margin: 10px auto 28px; padding: 0 10px;
  font: 400 13px/1.7 Geist, system-ui, sans-serif; color: #8a857e;
  display: flex; flex-wrap: wrap; gap: 4px 10px; align-items: baseline;
}}
#lk-limits b {{ font-weight: 600; color: #6f6a63 }}
#lk-limits ul {{ margin: 0; padding: 0; list-style: none; display: flex; flex-wrap: wrap; gap: 4px 10px }}
#lk-limits li::before {{ content: "·"; margin-right: 6px; color: #b0501e }}
/* AI 生成内容标识（导出长图/分享也要保留这条声明） */
#lk-ai-note {{
  max-width: 1280px; margin: 0 auto 26px; padding: 0 10px;
  font: 400 12px/1.6 Geist, system-ui, sans-serif; color: #a39a8e;
  display: flex; justify-content: flex-end;
}}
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
<div id="lk-ai-note" role="note">{ai_note}</div>
<script>
(function () {{
  var intro = document.getElementById('lk-intro');
  if (!intro) return;
  // 逐帧检查/截图模式（?frame=N）不要这张卡挡住画面
  if (location.search.indexOf('frame=') >= 0 || location.search.indexOf('intro=0') >= 0{review_intro_guard}) {{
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
{checkpoint_snippet}
<script>{bundle}</script>
{review_snippet}
{board_snippet}
{finish_snippet}
</body>
</html>
"""


def _safe_json_for_script(value: object) -> str:
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def _checkpoint_snippet(
    checkpoints: list[dict[str, Any]] | None,
    turn_id: str,
    *,
    is_zh: bool,
    review_guard: str = "",
    timings: list | None = None,
) -> str:
    """Auto-pause overlay for scene checkpoints inside the generated lesson page.

    The player page is self-contained; opening it in the web app still lets the
    learner answer step questions before continuing. Server-side answer keys
    are included for local grading, but the page only posts the selected index
    to the backend (which re-grades against meta.json and records evidence).
    """
    clean: list[dict[str, Any]] = []
    for item in checkpoints or []:
        if not isinstance(item, dict) or item.get("labTopic"):
            continue
        options = [
            str(opt).strip()
            for opt in (item.get("options") or [])
            if str(opt).strip()
        ][:4]
        try:
            answer = int(item.get("answer"))
            frame = max(0, int(item.get("frame") or 0))
            scene_index = int(item.get("scene_index") or 0)
        except (TypeError, ValueError):
            continue
        question = str(item.get("question") or "").strip()[:160]
        if not question or len(options) < 2 or not (0 <= answer < len(options)):
            continue
        feedback_raw = item.get("option_feedback")
        option_feedback: list[str] = []
        if isinstance(feedback_raw, list):
            option_feedback = [
                str(value or "").strip()[:160]
                for value in feedback_raw[: len(options)]
            ]
            while len(option_feedback) < len(options):
                option_feedback.append("")
        end_frame = frame
        if timings and 0 <= scene_index < len(timings):
            timing = timings[scene_index]
            frame = int(timing["start"])
            end_frame = frame + max(0, int(timing["duration"]) - 12)
        clean.append(
            {
                "scene_index": scene_index,
                "scene": int(item.get("scene") or scene_index + 1),
                "frame": frame,
                "end_frame": end_frame,
                "question": question,
                "options": options,
                "answer": answer,
                "hint": str(item.get("hint") or "").strip()[:200],
                "explain": str(item.get("explain") or "").strip()[:300],
                "option_feedback": option_feedback,
            }
        )
    if not clean:
        return ""
    labels = {
        "title": "随堂小测" if is_zh else "Quick check",
        "step": "第 {n} 步" if is_zh else "Step {n}",
        "correct": "回答正确。" if is_zh else "Correct.",
        "wrong": "再想想：正确答案是 {letter}。" if is_zh else "Not quite. The answer is {letter}.",
        "hint": "提示" if is_zh else "Hint",
        "showHint": "看提示" if is_zh else "Show hint",
        "continue": "继续播放" if is_zh else "Continue",
        "skip": "暂时跳过" if is_zh else "Skip",
        "replay": "回看本节再试" if is_zh else "Replay and retry",
        "retry": "再试一次" if is_zh else "Retry",
        "reveal": "查看解析" if is_zh else "Show solution",
        "tryAgain": "再想一想。" if is_zh else "Try again.",
        "recorded": "已记录学习进度" if is_zh else "Recorded",
    }
    return f"""
<style>
#lk-cp-overlay {{ position: fixed; inset: 0; z-index: 2147483646; display: flex; align-items: center; justify-content: center; padding: 20px; background: rgba(28,24,22,0.45); }}
#lk-cp-overlay[hidden] {{ display: none; }}
.lk-cp-card {{ width: min(640px, 94vw); max-height: 90vh; overflow: auto; background: #fdfcf9; color: #1c1816; border: 1px solid #e6decc; border-radius: 16px; padding: 22px 24px; box-shadow: 0 24px 60px rgba(28,24,22,0.28); font: 400 15px/1.6 Geist, "PingFang SC", "Microsoft YaHei", system-ui, sans-serif; }}
.lk-cp-top {{ display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 12px; letter-spacing: .08em; color: #b0501e; font-weight: 600; }}
.lk-cp-card h3 {{ margin: 10px 0 0; font: 600 20px/1.45 Lora, "Songti SC", serif; }}
.lk-cp-options {{ margin-top: 14px; display: flex; flex-direction: column; gap: 8px; }}
.lk-cp-option {{ display: flex; gap: 10px; align-items: flex-start; width: 100%; text-align: left; padding: 10px 12px; border: 1px solid #e6decc; border-radius: 10px; background: #fff; color: #1c1816; font: inherit; cursor: pointer; }}
.lk-cp-option:disabled {{ cursor: default; }}
.lk-cp-option.is-right {{ border-color: rgba(47,143,91,.6); background: rgba(47,143,91,.08); }}
.lk-cp-option.is-wrong {{ border-color: rgba(194,59,46,.5); background: rgba(194,59,46,.07); }}
.lk-cp-option.is-dim {{ opacity: .65; }}
.lk-cp-letter {{ flex: none; width: 20px; height: 20px; border-radius: 10px; border: 1px solid #e6decc; display: inline-grid; place-items: center; font-size: 11px; font-weight: 600; }}
.lk-cp-feedback {{ margin-top: 12px; padding: 10px 12px; border-radius: 10px; font-size: 13px; line-height: 1.65; }}
.lk-cp-feedback.right {{ background: rgba(47,143,91,.1); color: #236b44; }}
.lk-cp-feedback.wrong {{ background: rgba(194,59,46,.08); color: #8d2d23; }}
.lk-cp-hint {{ margin-top: 10px; padding: 8px 12px; border-radius: 8px; background: rgba(221,154,46,.1); color: #8a6a24; font-size: 12.5px; }}
.lk-cp-actions {{ margin-top: 14px; display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }}
.lk-cp-continue {{ background: #b0501e; color: #fff; border: 0; border-radius: 999px; padding: 8px 18px; font: 500 13px/1.4 inherit; cursor: pointer; }}
.lk-cp-skip {{ background: none; border: 0; color: #8a857e; font: 400 12px/1.4 inherit; cursor: pointer; }}
</style>
<div id="lk-cp-overlay" hidden role="dialog" aria-modal="true"></div>
<script>
(function () {{
  window.__LK_CHECKPOINTS__ = {_safe_json_for_script(clean)};
  window.__LK_LESSON_ID__ = {_safe_json_for_script(turn_id or "")};
  window.__LK_CP_UI__ = {_safe_json_for_script(labels)};
}})();
(function () {{
  var cps = window.__LK_CHECKPOINTS__ || [];
  if (!cps.length) return;
  if (location.search.indexOf('intro=0') >= 0{review_guard}) return;
  var armed = location.search.indexOf('frame=') < 0;
  var attempts = Object.create(null);
  var previousFrame = -1;
  var UI = window.__LK_CP_UI__ || {{}};
  var overlay = document.getElementById('lk-cp-overlay');
  if (!overlay) return;
  var passed = {{}};
  var active = null;
  function el(tag, cls, text) {{
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }}
  function letter(i) {{ return String.fromCharCode(65 + i); }}
  function closeAndPlay() {{
    overlay.hidden = true;
    overlay.textContent = '';
    active = null;
    var p = window.__lkPlayerRef;
    if (p) {{ try {{ p.play(); }} catch (e) {{}} }}
  }}
  function openCheckpoint(cp) {{
    active = cp;
    var p = window.__lkPlayerRef;
    if (p) {{ try {{ p.pause(); }} catch (e) {{}} }}
    overlay.textContent = '';
    var card = el('div', 'lk-cp-card');
    var top = el('div', 'lk-cp-top');
    top.appendChild(el('span', '', UI.title || 'Quick check'));
    top.appendChild(el('span', '', String(UI.step || 'Step {{n}}').replace('{{n}}', String(cp.scene || (cp.scene_index + 1)))));
    card.appendChild(top);
    card.appendChild(el('h3', '', cp.question));
    var options = el('div', 'lk-cp-options');
    var answered = false;
    var hintEl = null;
    var feedback = null;
    var buttons = [];
    for (var i = 0; i < cp.options.length; i++) {{
      (function () {{
        var idx = i;
        var btn = el('button', 'lk-cp-option');
        btn.type = 'button';
        btn.appendChild(el('span', 'lk-cp-letter', letter(idx)));
        btn.appendChild(el('span', '', cp.options[idx]));
        btn.addEventListener('click', function () {{
          if (answered) return;
          answered = true;
          var correct = idx === Number(cp.answer);
          var key = String(cp.scene_index);
          attempts[key] = (attempts[key] || 0) + 1;
          var guided = !correct && attempts[key] === 1 && cp.end_frame > cp.frame;
          for (var j = 0; j < buttons.length; j++) {{
            buttons[j].disabled = true;
            if (!guided && j === Number(cp.answer)) buttons[j].classList.add('is-right');
            else if (j === idx) buttons[j].classList.add('is-wrong');
            else buttons[j].classList.add('is-dim');
          }}
          feedback = el('div', 'lk-cp-feedback ' + (correct ? 'right' : 'wrong'));
          var why = !correct && cp.option_feedback ? String(cp.option_feedback[idx] || '').trim() : '';
          feedback.textContent = correct
            ? (UI.correct || 'Correct.') + (cp.explain ? ' ' + cp.explain : '')
            : ((UI.wrong || 'Not quite. The answer is {{letter}}.').replace('{{letter}}', letter(Number(cp.answer)))
              + (why ? ' ' + why : '') + (cp.explain ? ' ' + cp.explain : ''));
          var fullExplanation = feedback.textContent;
          skip.hidden = true;
          if (guided) {{
            feedback.textContent = UI.tryAgain + ' ' + (why || cp.hint || '');
            var reveal = el('button', 'lk-cp-skip', UI.reveal);
            reveal.onclick = function () {{
              feedback.textContent = fullExplanation;
              buttons[cp.answer].classList.remove('is-dim');
              buttons[cp.answer].classList.add('is-right');
              reveal.remove();
            }};
            actions.appendChild(reveal);
            var retry = el('button', 'lk-cp-skip', UI.retry);
            retry.onclick = function () {{ openCheckpoint(cp); }};
            actions.prepend(retry);
          }}
          if (!correct && cp.end_frame > cp.frame) {{
            var replay = el('button', 'lk-cp-continue', UI.replay);
            replay.onclick = function () {{
              var player = window.__lkPlayerRef;
              if (!player) return;
              player.pause();
              player.seekTo(cp.frame);
              previousFrame = cp.frame;
              delete passed[key];
              closeAndPlay();
            }};
            actions.prepend(replay);
          }}
          card.insertBefore(feedback, actions);
          feedback.scrollIntoView({{block:'nearest'}});
          var id = window.__LK_LESSON_ID__ || '';
          if (window.parent !== window && attempts[key] <= 2 && location.pathname.includes('/files/outputs/workspace/chat/video_lesson/')) {{
            window.parent.postMessage({{
              type: 'lk:checkpoint', scene_index: Number(cp.scene_index),
              selected: idx, attempt: attempts[key],
              hint_used: !!(hintEl && hintEl.style.display !== 'none')
            }}, location.origin);
          }} else if (window.parent === window && location.protocol !== 'file:' && id && window.fetch && attempts[key] === 1) {{
            try {{
              fetch('/api/homework/video-lessons/' + encodeURIComponent(id) + '/checkpoints', {{
                method: 'POST',
                headers: {{'Content-Type': 'application/json'}},
                body: JSON.stringify({{
                  scene_index: Number(cp.scene_index),
                  selected: idx,
                  hint_used: !!(hintEl && hintEl.style.display !== 'none'),
                  child_id: window.__LK_CHILD_ID__ || 'default'
                }})
              }}).catch(function () {{}});
            }} catch (e) {{}}
          }}
        }});
        buttons.push(btn);
        options.appendChild(btn);
      }})();
    }}
    card.appendChild(options);
    if (cp.hint) {{
      hintEl = el('div', 'lk-cp-hint', cp.hint);
      hintEl.style.display = 'none';
      var hintBtn = el('button', 'lk-cp-skip', UI.showHint || 'Show hint');
      hintBtn.type = 'button';
      hintBtn.addEventListener('click', function () {{
        hintEl.style.display = 'block';
        hintBtn.style.display = 'none';
      }});
      card.appendChild(hintBtn);
      card.appendChild(hintEl);
    }}
    var actions = el('div', 'lk-cp-actions');
    var cont = el('button', 'lk-cp-continue', UI.continue || 'Continue');
    cont.type = 'button';
    cont.addEventListener('click', closeAndPlay);
    var skip = el('button', 'lk-cp-skip', UI.skip || 'Skip');
    skip.type = 'button';
    skip.addEventListener('click', closeAndPlay);
    actions.appendChild(cont);
    actions.appendChild(skip);
    card.appendChild(actions);
    overlay.appendChild(card);
    overlay.hidden = false;
  }}
  function onFrame(event) {{
    if (active || !armed) return;
    var detail = event && event.detail ? event.detail : {{}};
    var frame = Number(detail.frame);
    if (!isFinite(frame)) return;
    var before = previousFrame;
    previousFrame = frame;
    for (var i = 0; i < cps.length; i++) {{
      var cp = cps[i];
      var key = String(cp.scene_index);
      if (passed[key]) continue;
      var target = cp.end_frame;
      if ((frame >= target - 1 && frame <= target + 8) ||
          (before >= 0 && before < target && frame >= target && frame - before <= 30)) {{
        passed[key] = true;
        openCheckpoint(cp);
        return;
      }}
    }}
  }}
  function bind() {{
    var p = window.__lkPlayerRef;
    if (!p) {{ window.setTimeout(bind, 50); return; }}
    if (p.__lkCheckpointBound) return;
    p.__lkCheckpointBound = true;
    p.addEventListener('play', function () {{ armed = true; }});
    p.addEventListener('frameupdate', onFrame);
  }}
  bind();
}})();
</script>
"""


def _review_snippet(
    title: str,
    turn_id: str,
    *,
    is_zh: bool,
) -> str:
    """Teacher review mode injected into the generated lesson page.

    Activated with ``?review=1`` (the player page forwards ``review=1`` to the
    iframe). Comments stay in localStorage and can be copied or downloaded as
    JSON for a teacher/agent review loop, mirroring fframes' live-review flow.
    """
    labels = {
        "title": "审课批注" if is_zh else "Review annotations",
        "frame": "当前帧" if is_zh else "Frame",
        "placeholder": "写下这一帧的问题或修改建议…" if is_zh else "Comment on this frame…",
        "add": "添加批注" if is_zh else "Add comment",
        "copy": "复制 JSON" if is_zh else "Copy JSON",
        "export": "导出 JSON" if is_zh else "Export JSON",
        "clear": "清空" if is_zh else "Clear",
        "empty": "还没有批注。暂停到需要修改的画面后添加。" if is_zh else "No comments yet. Pause on a frame and add one.",
        "emptyNote": "批注只保存在本机浏览器。" if is_zh else "Comments stay in this browser.",
        "copied": "已复制" if is_zh else "Copied",
        "saved": "已保存到本机" if is_zh else "Saved locally",
        "confirmClear": "再点一次清空" if is_zh else "Click again to clear",
    }
    config = _safe_json_for_script(
        {
            "lessonId": str(turn_id or ""),
            "title": str(title or ""),
            "labels": labels,
        }
    )
    return f"""
<style>
#lk-review-panel {{
  position: fixed; right: 18px; bottom: 18px; z-index: 2147483645;
  width: min(360px, calc(100vw - 36px)); max-height: min(70vh, 620px); overflow: auto;
  background: #fdfcf9; color: #1c1816; border: 1px solid #e6decc; border-radius: 14px;
  padding: 14px 16px; box-shadow: 0 18px 50px rgba(28,24,22,.28);
  font: 400 13px/1.55 Geist, "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
}}
#lk-review-panel[hidden] {{ display: none; }}
.lk-rv-top {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; font-weight: 600; color: #b0501e; letter-spacing: .04em; }}
.lk-rv-frame {{ font: 500 11.5px/1.4 "Geist Mono", ui-monospace, monospace; color: #6d645a; }}
#lk-review-input {{
  width: 100%; min-height: 72px; resize: vertical; margin-top: 10px; padding: 9px 10px;
  border: 1px solid #e6decc; border-radius: 8px; background: #fff; color: #1c1816;
  font: inherit;
}}
.lk-rv-actions {{ display: flex; flex-wrap: wrap; gap: 7px; margin-top: 8px; }}
.lk-rv-btn {{
  border: 1px solid #e6decc; background: #fff; color: #3b3430; border-radius: 999px;
  padding: 5px 11px; font: 500 11.5px/1.4 inherit; cursor: pointer;
}}
.lk-rv-btn.primary {{ background: #b0501e; border-color: #b0501e; color: #fff; }}
.lk-rv-list {{ list-style: none; margin: 12px 0 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }}
.lk-rv-item {{ border: 1px solid #e6decc; border-radius: 8px; padding: 8px 9px; background: #fff; }}
.lk-rv-item button.lk-rv-jump {{ border: 0; background: none; padding: 0; margin: 0 0 3px; cursor: pointer; color: #b0501e; font: 500 11px/1.4 "Geist Mono", ui-monospace, monospace; }}
.lk-rv-item p {{ margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; }}
.lk-rv-item .lk-rv-del {{ float: right; border: 0; background: none; color: #a39a8e; cursor: pointer; font-size: 12px; }}
.lk-rv-empty {{ margin-top: 10px; color: #8a857e; font-size: 12px; }}
.lk-rv-note {{ margin-top: 8px; color: #a39a8e; font-size: 11px; }}
</style>
<div id="lk-review-panel" hidden role="region" aria-label="review">
  <div class="lk-rv-top"><span id="lk-rv-title"></span><span id="lk-rv-frame" class="lk-rv-frame"></span></div>
  <textarea id="lk-review-input"></textarea>
  <div class="lk-rv-actions">
    <button id="lk-rv-add" class="lk-rv-btn primary" type="button"></button>
    <button id="lk-rv-copy" class="lk-rv-btn" type="button"></button>
    <button id="lk-rv-export" class="lk-rv-btn" type="button"></button>
    <button id="lk-rv-clear" class="lk-rv-btn" type="button"></button>
  </div>
  <ul id="lk-rv-list" class="lk-rv-list"></ul>
  <div id="lk-rv-empty" class="lk-rv-empty"></div>
  <div class="lk-rv-note" id="lk-rv-note"></div>
</div>
<script>
(function () {{
  if (new URLSearchParams(location.search).get('review') !== '1') return;
  var CFG = {config};
  var L = CFG.labels || {{}};
  var storageKey = 'lk-review:' + (CFG.lessonId || CFG.title || location.pathname);
  var panel = document.getElementById('lk-review-panel');
  if (!panel) return;
  panel.hidden = false;
  document.getElementById('lk-rv-title').textContent = L.title || 'Review';
  document.getElementById('lk-rv-add').textContent = L.add || 'Add';
  document.getElementById('lk-rv-copy').textContent = L.copy || 'Copy';
  document.getElementById('lk-rv-export').textContent = L.export || 'Export';
  document.getElementById('lk-rv-clear').textContent = L.clear || 'Clear';
  document.getElementById('lk-rv-empty').textContent = L.empty || '';
  document.getElementById('lk-rv-note').textContent = L.emptyNote || '';
  var input = document.getElementById('lk-review-input');
  input.placeholder = L.placeholder || '';
  var frameEl = document.getElementById('lk-rv-frame');
  var listEl = document.getElementById('lk-rv-list');
  var items = [];
  try {{ items = JSON.parse(localStorage.getItem(storageKey) || '[]'); if (!Array.isArray(items)) items = []; }} catch (e) {{ items = []; }}
  function player() {{ return window.__lkPlayerRef || null; }}
  function fmt(t) {{ var n = Math.max(0, Number(t) || 0); var s = Math.floor(n); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }}
  // The lesson HTML is served under CSP `sandbox` (opaque origin), so its own
  // localStorage is unavailable. Persist through the host player when embedded.
  function postToHost(type) {{
    try {{ if (window.parent && window.parent !== window) window.parent.postMessage({{ type: type, lessonId: CFG.lessonId || '', comments: items.slice() }}, '*'); }} catch (e) {{}}
  }}
  function save() {{
    try {{ localStorage.setItem(storageKey, JSON.stringify(items)); }} catch (e) {{}}
    postToHost('lk-review:save');
  }}
  window.addEventListener('message', function (ev) {{
    var data = ev && ev.data;
    if (!data || typeof data !== 'object' || data.type !== 'lk-review:init') return;
    if ((data.lessonId || '') !== (CFG.lessonId || '')) return;
    items = Array.isArray(data.comments) ? data.comments.slice() : [];
    render();
  }});
  function paintFrame() {{
    var p = player(); var f = p && typeof p.getCurrentFrame === 'function' ? p.getCurrentFrame() : 0;
    f = Math.max(0, Math.round(Number(f) || 0));
    frameEl.textContent = (L.frame || 'Frame') + ' ' + f + ' · ' + fmt(f / 30);
  }}
  function render() {{
    listEl.textContent = '';
    var ordered = items.slice().sort(function (a, b) {{ return (a.frame || 0) - (b.frame || 0); }});
    for (var i = 0; i < ordered.length; i++) {{
      (function (item) {{
        var li = document.createElement('li'); li.className = 'lk-rv-item';
        var jump = document.createElement('button'); jump.type = 'button'; jump.className = 'lk-rv-jump';
        jump.textContent = (L.frame || 'Frame') + ' ' + item.frame + ' · ' + fmt((item.seconds || 0));
        jump.addEventListener('click', function () {{ var p = player(); if (p && typeof p.seek === 'function') p.seek(Number(item.frame) || 0); }});
        var del = document.createElement('button'); del.type = 'button'; del.className = 'lk-rv-del'; del.textContent = '×';
        del.addEventListener('click', function () {{ items = items.filter(function (x) {{ return x !== item; }}); save(); render(); }});
        var p = document.createElement('p'); p.textContent = item.text || '';
        li.appendChild(del); li.appendChild(jump); li.appendChild(p); listEl.appendChild(li);
      }})(ordered[i]);
    }}
    document.getElementById('lk-rv-empty').style.display = ordered.length ? 'none' : 'block';
  }}
  document.getElementById('lk-rv-add').addEventListener('click', function () {{
    var text = (input.value || '').trim(); if (!text) return;
    var p = player(); var f = p && typeof p.getCurrentFrame === 'function' ? Math.max(0, Math.round(p.getCurrentFrame())) : 0;
    items.push({{ frame: f, seconds: Math.round(f / 30 * 10) / 10, timecode: fmt(f / 30), text: text, created_at: new Date().toISOString() }});
    input.value = ''; save(); render(); paintFrame();
    document.getElementById('lk-rv-note').textContent = L.saved || '';
  }});
  function payload() {{ return JSON.stringify({{ lesson_id: CFG.lessonId || '', title: CFG.title || '', annotations: items.slice().sort(function (a, b) {{ return (a.frame || 0) - (b.frame || 0); }}) }}, null, 2); }}
  document.getElementById('lk-rv-copy').addEventListener('click', function () {{
    var text = payload();
    var fallback = function () {{
      var prev = input.value; input.value = text; input.select();
      try {{ document.execCommand('copy'); }} catch (e) {{}}
      input.value = prev;
      document.getElementById('lk-rv-note').textContent = L.copied || '';
    }};
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(text).then(function () {{ document.getElementById('lk-rv-note').textContent = L.copied || ''; }}, fallback);
    }} else fallback();
  }});
  document.getElementById('lk-rv-export').addEventListener('click', function () {{
    var blob = new Blob([payload()], {{ type: 'application/json' }});
    var a = document.createElement('a'); a.href = URL.createObjectURL(blob);
    a.download = 'review-' + String(CFG.lessonId || 'lesson').replace(/[^A-Za-z0-9_-]+/g, '_') + '.json';
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () {{ URL.revokeObjectURL(a.href); }}, 1000);
  }});
  var clearArmed = false; var clearTimer = null;
  document.getElementById('lk-rv-clear').addEventListener('click', function () {{
    var btn = this;
    if (!clearArmed) {{
      clearArmed = true; btn.textContent = L.confirmClear || 'Click again';
      clearTimer = setTimeout(function () {{ clearArmed = false; btn.textContent = L.clear || 'Clear'; }}, 4000);
      return;
    }}
    clearTimeout(clearTimer); clearArmed = false; btn.textContent = L.clear || 'Clear';
    items = []; save(); render();
  }});
  window.__LK_REVIEW__ = {{ get: function () {{ return items.slice(); }}, add: function (text) {{ var p = player(); var f = p && p.getCurrentFrame ? Math.round(p.getCurrentFrame()) : 0; items.push({{ frame: f, seconds: f / 30, timecode: fmt(f / 30), text: String(text || '') }}); save(); render(); }}, clear: function () {{ items = []; save(); render(); }} }};
  render(); paintFrame();
  postToHost('lk-review:hello');
  var p = player();
  if (p && p.addEventListener) p.addEventListener('frameupdate', paintFrame);
  setInterval(function () {{ if (!window.__lkPlayerRef) return; if (!p || p !== window.__lkPlayerRef) {{ p = window.__lkPlayerRef; if (p.addEventListener) p.addEventListener('frameupdate', paintFrame); }} paintFrame(); }}, 500);
}})();
</script>
"""


def _board_snippet(spec: dict | None, timings: list | None) -> str:
    """Project the final lesson into a small, offline board without quiz answers."""
    scenes = (spec or {}).get("scenes") or []
    if not timings or len(scenes) != len(timings):
        return ""
    from deeptutor.services import physics_labs
    experiments = physics_labs.predictions(spec)
    board = []
    voices = {n["id"]: n["text"] for n in spec.get("narration", [])}
    previous = None
    for scene, timing in zip(scenes, timings):
        rows = []
        figure = None
        heading = scene.get("heading") or timing.get("heading") or "讲解"
        for block in scene.get("blocks", []):
            kind = block.get("type")
            if kind == "flow":
                for step in block.get("steps", []):
                    rows.append([step.get("title", ""), step.get("detail", "")]
                                if isinstance(step, dict) else [str(step), ""])
            elif kind == "formula":
                rows.append([block.get("latex") or block.get("text", ""), ""])
            elif kind == "card":
                rows.append([block.get("title", ""), block.get("text", "")])
            elif kind in {"solid", "numberline"} or (kind == "plot" and block.get("yRange")):
                figure = block
            elif kind == "geometry" and not (block.get("circles") or block.get("angles")):
                figure = block
        if not figure:
            from deeptutor.services.incline_lab import for_board as incline_for_board
            context = " ".join([str(spec.get("title") or ""), heading, voices.get(scene.get("voice"), "")])
            for block in scene.get("blocks", []):
                if block.get("type") == "force":
                    experiment = incline_for_board(block, context)
                    if experiment:
                        figure = {"type": "incline", "experiment": experiment}
                        break
        if not figure:
            demo = physics_labs.scene_demo(spec.get("title"), scene)
            if demo:
                figure = {"type": "physics_lab", "experiment": physics_labs.render(*demo, board=True)}
                if len(board) in experiments:
                    figure["prediction"] = True
        if figure and figure.get("type") == "geometry":
            from deeptutor.services.bisector_lab import for_board
            lab = for_board(str(spec.get("title") or ""), heading, figure)
            if lab:
                figure = dict(figure, bisectorLab=lab)
        from deeptutor.services.subject_activities import activity, function_controls, picture_controls
        extra = activity(str(spec.get("title") or ""), heading, scene.get("blocks", []))
        if extra and not figure:
            figure = {"type": "subject_lab", "experiment": extra}
        elif extra and figure.get("type") == "geometry":
            figure = dict(figure, areaLab=extra, labLabel="中位线验证" if "中位线" in heading else "面积剪拼")
        if figure and figure.get("type") == "plot":
            controls = function_controls(figure)
            if controls:
                figure = dict(figure, controls=controls)
        if not figure or figure.get("type") == "subject_lab":
            for block in scene.get("blocks", []):
                if block.get("type") == "labeled":
                    picture = picture_controls(block)
                    if picture:
                        figure = dict(figure or {"type": "picture"}, picture=picture)
                        break
        rows = [row for row in rows if any(row)]
        if not rows:
            rows = [[beat["say"], ""] for beat in scene.get("beats", []) if beat.get("say")]
        if not rows:
            rows = [[voices.get(scene.get("voice")) or heading, ""]]
        # Only share a construction with an adjacent derivation in the same problem.
        shared = None
        if previous and previous.get("type") == "solid" and not figure:
            if any(term in heading for term in ("法向量", "空间向量", "二面角")) and not any(
                term in heading for term in ("变式", "练习")
            ):
                shared = previous
        board.append({"heading": heading, "start": int(timing["start"]),
                      "rows": rows, "figure": figure or shared})
        previous = figure
    template = ASSETS_DIR / "study_board.html"
    if not template.is_file():
        return ""
    return template.read_text(encoding="utf-8").replace("__BOARD_DATA__", _safe_json_for_script(board))


def _finish_snippet(spec, timings, is_zh):
    if not is_zh:
        return ""
    titles = [str(s.get("heading") or "")[:60] for s in (spec or {}).get("scenes", [])]
    summary = str((spec or {}).get("summary") or "")[:180]
    recap = summary or " → ".join(t for t in titles[-3:] if t)
    start = max(0, int((timings or [{}])[-1].get("start", 0)))
    return """<style>
#lk-finish{font:16px/1.65 system-ui;color:#143a53;background:#fff;border:0;border-radius:20px;max-width:min(440px,88vw);max-height:84vh;box-sizing:border-box;padding:22px}
#lk-finish::backdrop{background:#09243d80}
#lk-finish h2{margin:0;font-size:22px}
#lk-finish button{font:inherit;border:1px solid #9ec9c6;border-radius:10px;background:white;color:#076961;padding:7px 12px;margin:4px;cursor:pointer}
#lk-finish button:first-of-type{background:#006f66;color:white}
#lk-finish summary{cursor:pointer;color:#076961}
#lk-finish details{padding:12px;background:#eef9f7;border-radius:10px;margin-bottom:14px}
</style><dialog id="lk-finish" aria-labelledby="lk-end-title">
<h2 id="lk-end-title">讲解结束，轮到你了</h2>
<p>先不看答案，说说这道题用了什么规律。换一个条件，你会从哪一步开始？</p>
<details><summary>查看本课回顾</summary><p id="lk-recap"></p></details>
<button id="lk-return">自己试试</button><button id="lk-last">回看最后一幕</button><button id="lk-again">从头播放</button>
</dialog><script>
(()=>{
 const q=new URLSearchParams(location.search);
 if(window.__lkExport||q.has('frame')||q.has('review')||q.has('export'))return;
 const d=document.getElementById('lk-finish');
 const recap=__RECAP__;
 d.querySelector('details').hidden=!recap;
 d.querySelector('#lk-recap').textContent=recap;
 const last=__START__;
 d.querySelector('#lk-last').hidden=!last;
 let tries=0;
 function bind(){
  const p=window.__lkPlayerRef;
  if(!p){if(++tries<150)setTimeout(bind,100);return}
  const close=()=>{if(d.open)d.close()};
  p.addEventListener('ended',()=>{
    if(d.open||document.querySelector('dialog[open]'))return;
    d.querySelector('details').open=false;
    d.showModal();
  });
  p.addEventListener('play',close);
  d.querySelector('#lk-return').onclick=()=>{
    close();
    const board=document.getElementById('lk-open-board');
    if(board&&!board.hidden)board.click();
  };
  function replay(frame){close();p.seekTo(frame);p.play()}
  d.querySelector('#lk-again').onclick=()=>replay(0);
  d.querySelector('#lk-last').onclick=()=>replay(last);
 }
 bind();
})();
</script>""".replace("__START__",str(start)).replace("__RECAP__",_safe_json_for_script(recap))


def write_page(
    bundle: Path,
    page: Path,
    *,
    title: str,
    language: str,
    limits: list[str] | None = None,
    illustration: str | None = None,
    checkpoints: list[dict[str, Any]] | None = None,
    turn_id: str = "",
    board_spec: dict | None = None,
    timings: list | None = None,
) -> Path:
    script = bundle.read_text(encoding="utf-8").replace("</script", "<\\/script")
    page.parent.mkdir(parents=True, exist_ok=True)
    is_zh = language.startswith("zh")
    try:
        from deeptutor.services.feature_flags import feature_enabled

        review_enabled = bool(feature_enabled("teacher_review_mode"))
    except Exception:  # noqa: BLE001 — review tooling is optional
        review_enabled = False
    review_guard = " || location.search.indexOf('review=1') >= 0" if review_enabled else ""
    cleaned = [str(item).strip() for item in (limits or []) if str(item).strip()][:3]
    limits_html = ""
    if cleaned:
        label = "本片简化了" if is_zh else "Simplified here"
        items = "".join(f"<li>{escape(item)}</li>" for item in cleaned)
        limits_html = f'<div id="lk-limits"><b>{label}</b><ul>{items}</ul></div>'
    page.write_text(
        PAGE.format(
            limits_html=limits_html,
            ai_note=(
                "内容均为 AI 生成 · Content generated by AI"
                if is_zh
                else "Content generated by AI"
            ),
            illustration_src=json.dumps(illustration or None),
            checkpoint_snippet=_checkpoint_snippet(
                checkpoints, turn_id, is_zh=is_zh, review_guard=review_guard, timings=timings
            ),
            review_snippet=(
                _review_snippet(title, turn_id, is_zh=is_zh) if review_enabled else ""
            ),
            review_intro_guard=review_guard,
            review_cp_guard=review_guard,
            lang="zh-CN" if is_zh else "en",
            title=escape(title or ("视频讲解" if is_zh else "Video lesson")),
            kicker="错题讲解 · LinKey" if is_zh else "Video lesson · LinKey",
            hint="点击画面开始播放" if is_zh else "Click to start",
            bundle=script,
            finish_snippet=_finish_snippet(board_spec,timings,is_zh),
            board_snippet=_board_snippet(board_spec, timings) if is_zh else "",
        ),
        encoding="utf-8",
    )
    return page


__all__ = [
    "BuildResult",
    "VideoLessonRuntimeError",
    "build_lesson",
    "ensure_runtime",
    "prepare_workdir",
    "runtime_dir",
    "write_page",
]
