"""Render the user's structured lesson with trusted shipped components only."""
import asyncio
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import sys
import urllib.request
import wave
from contextlib import contextmanager

from .layout_check import chrome_path
from .runtime import build_lesson, prepare_workdir_spec
from .narration import clips_from_voice_module


class ExportError(Exception):
    pass


def read_source(folder):
    def read(name):
        path = folder / name
        if not path.is_file() or path.resolve().parent != folder or path.stat().st_size > 96 * 1024**2:
            raise ExportError("缺少可导出的本地分镜或音轨，请重新生成课件。")
        return path.read_text(encoding="utf-8")
    spec = json.loads(read("lesson-spec.json"))
    voice = read("voice.ts").strip()
    prefix = "export const VOICE ="
    if not voice.startswith(prefix):
        raise ExportError("课件音轨格式无效。")
    # Never execute the original lesson, TSX, or voice module.
    values = json.loads(voice[len(prefix):].strip().rstrip(";"))
    clean = prefix + " " + json.dumps(values, ensure_ascii=False, allow_nan=False) + ";"
    clips = clips_from_voice_module(clean)
    scenes = spec.get("scenes") or []
    if not scenes or any(s.get("voice") not in clips for s in scenes):
        raise ExportError("缺少课件音轨信息，请重新生成课件。")
    duration = sum(max(int(s.get("frames") or 180), clips[s["voice"]].frames + 30) for s in scenes)
    if not 0 < duration <= 30 * 60 * 30:
        raise ExportError("单次导出支持最长 30 分钟的课件。")
    return spec, clean, clips


def _track(work, timings, clips, ffmpeg, stop):
    with wave.open(str(work / "audio.wav"), "wb") as out:
        out.setparams((1, 2, 24000, 0, "NONE", ""))
        for scene in timings:
            if stop.is_set():
                raise ExportError("已取消导出")
            clip = clips[scene["voice"]]
            pcm = b""
            if clip.audio:
                cmd = [ffmpeg, "-v", "error", "-protocol_whitelist", "pipe", "-i", "pipe:0",
                       "-t", str(clip.frames / 30 + 1), "-ac", "1", "-ar", "24000", "-f", "s16le", "pipe:1"]
                pcm = subprocess.run(cmd, input=clip.audio, capture_output=True, check=True,
                                     timeout=45, creationflags=_HIDDEN).stdout
                if not pcm:
                    raise ExportError("音轨解码失败。")
            size = scene["duration"] * 1600
            if pcm and len(pcm) + 16000 > size:
                raise ExportError("旁白超过分镜时长，导出会截断语音，请重新生成本幕配音。")
            out.writeframes((bytes(16000) + pcm)[:size].ljust(size, b"\0"))


_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@contextmanager
def _browser(work, browser):
    from websockets.sync.client import connect
    profile = work / "browser"
    proc = subprocess.Popen([browser, "--headless=new", "--disable-background-networking",
                             "--no-first-run", "--no-default-browser-check", "--mute-audio",
                             "--remote-debugging-port=0", "--user-data-dir=" + str(profile),
                             "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=_HIDDEN)
    try:
        for _ in range(150):
            try:
                port = int((profile / "DevToolsActivePort").read_text().splitlines()[0])
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:
                    pages = json.load(response)
                target = next(p for p in pages if p.get("type") == "page")
                break
            except (OSError, IndexError, ValueError, StopIteration):
                time.sleep(.1)
        else:
            raise ExportError("无法启动本机 Edge 或 Chrome。")
        with connect(target["webSocketDebuggerUrl"], proxy=None, max_size=8*1024**2,
                     close_timeout=2, open_timeout=5) as ws:
            counter = 0
            def call(method, **params):
                nonlocal counter
                counter += 1
                ws.send(json.dumps(dict(id=counter, method=method, params=params)))
                while True:
                    reply = json.loads(ws.recv(timeout=20))
                    if reply.get("id") == counter:
                        if "error" in reply or "exceptionDetails" in reply.get("result", {}):
                            raise ExportError("渲染失败，请检查课件是否能正常播放。")
                        return reply["result"]
            try:
                yield call
            finally:
                try:
                    call("Browser.close")
                except Exception:
                    pass
    finally:
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def _frame_host():
    if os.name == "nt":
        host = Path(sys.executable).parent.parent / "framehost" / "LinKeyFrameHost.exe"
        if host.is_file():
            return host
    return None


def _render_local_frames(host, cmd, work, total, stop):
    """Feed the private WebView2 instance directly to the bundled encoder."""
    encoder = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               creationflags=_HIDDEN)
    try:
        with subprocess.Popen([str(host), str(total)], cwd=work, stdout=encoder.stdin,
                              stderr=subprocess.DEVNULL, creationflags=_HIDDEN) as renderer:
            encoder.stdin.close()
            try:
                limit = time.monotonic() + 120 + total
                while renderer.poll() is None:
                    if stop.is_set():
                        raise ExportError("已取消导出")
                    if time.monotonic() > limit or encoder.poll() not in (0, None):
                        raise ExportError("内置渲染器超时或编码失败。")
                    time.sleep(.1)
                if renderer.returncode:
                    raise ExportError("内置课件渲染失败，请检查 WebView2 运行时。")
            finally:
                if renderer.poll() is None:
                    renderer.kill()
        if encoder.wait(timeout=60):
            raise ExportError("MP4 编码失败。")
    finally:
        if encoder.stdin and not encoder.stdin.closed:
            encoder.stdin.close()
        if encoder.poll() is None:
            encoder.kill()
        encoder.wait()


def _encode(work, total, browser, ffmpeg, stop, audit=None):
    encoders = subprocess.check_output([ffmpeg, "-hide_banner", "-encoders"], timeout=10,
                                       creationflags=_HIDDEN)
    codec = "libopenh264" if b"libopenh264" in encoders else "libx264"
    cmd = [ffmpeg, "-v", "error", "-f", "image2pipe", "-framerate", "15", "-vcodec", "mjpeg",
           "-i", "pipe:0", "-i", str(work / "audio.wav"), "-c:v", codec, "-b:v", "2400k",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(work / "lesson.mp4")]
    host = _frame_host()
    if host and not audit:
        return _render_local_frames(host, cmd, work, total, stop)
    with _browser(work, browser) as call:
        call("Emulation.setDeviceMetricsOverride", width=1280, height=720, deviceScaleFactor=1, mobile=False)
        call("Network.enable")
        call("Network.setBlockedURLs", urls=["http://*", "https://*", "file://*"])
        frame = call("Page.getFrameTree")["frameTree"]["frame"]["id"]
        call("Page.setDocumentContent", frameId=frame, html="""<!doctype html>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; media-src data:">
<style>*{box-sizing:border-box}body{margin:0;overflow:hidden;background:#fdfcf9}
#credit{position:fixed;z-index:999;right:15px;bottom:10px;color:#746d63;font:13px sans-serif}</style>
<div id="player"></div><div id="credit">AI 生成 · LinKey</div>""")
        call("Runtime.evaluate", expression="window.__lkExport=true;\n" + (work / "player.js").read_text(encoding="utf8"))
        for _ in range(100):
            if call("Runtime.evaluate", expression="!!window.__lkPlayerRef")["result"]["value"]:
                break
            time.sleep(.05)
        else:
            raise ExportError("课件播放器初始化失败。")
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_HIDDEN)
        try:
            for index in range(0, total, 2):
                if stop.is_set():
                    raise ExportError("已取消导出")
                if audit and audit.reuse(index):
                    proc.stdin.write(audit.path(index).read_bytes())
                    continue
                call("Runtime.evaluate", awaitPromise=True, expression=f"""
                    window.__lkPlayerRef.seekTo({index});
                    new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))""")
                if audit:
                    audit.observe(index, call)
                shot = call("Page.captureScreenshot", format="jpeg", quality=94)
                jpeg = base64.b64decode(shot["data"])
                if audit:
                    audit.path(index).write_bytes(jpeg)
                proc.stdin.write(jpeg)
            proc.stdin.close()
            if proc.wait(timeout=60):
                raise ExportError("MP4 编码失败。")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


async def render(source: Path, work: Path, stop, *, review_ark=False):
    if review_ark:
        from .export_quality import run
        try:
            return await run(source, work, stop, _render)
        except ExportError:
            raise
        except Exception as exc:
            raise ExportError("自动审课未完成，请检查方舟视觉模型、FFprobe 和课件时间轴。原课件已保留。") from exc
    return await _render(source, work, stop)


async def _render(source, work, stop, audit=None):
    browser, ffmpeg = chrome_path(), shutil.which("ffmpeg")
    if not ffmpeg or (not browser and (audit or not _frame_host())):
        raise ExportError("需要本机 Edge 或 Chrome 以及 FFmpeg 才能导出。")
    spec, voice, clips = read_source(source)
    from .flight import connect
    try:
        connect(spec["scenes"])
    except ValueError as exc:
        raise ExportError(str(exc)) from exc
    entry = prepare_workdir_spec(work, spec, voice=voice)
    # The trusted player entry suppresses controls for export.
    result = await build_lesson(entry, work / "player.js")
    if not result.ok or not result.scenes:
        raise ExportError("分镜编译失败，请重新生成课件。")
    total = sum(s["duration"] for s in result.scenes)
    if len(result.scenes) != len(spec["scenes"]) or any(
        row.get("voice") != scene.get("voice") for row, scene in zip(result.scenes, spec["scenes"])
    ):
        raise ExportError("导出分镜与原课件的语音顺序不一致，请重新生成课件。")
    await asyncio.to_thread(_track, work, result.scenes, clips, ffmpeg, stop)
    if audit:
        audit.configure(spec, result.scenes, work)
    await asyncio.to_thread(_encode, work, total, browser, ffmpeg, stop, *([audit] if audit else []))
    return work / "lesson.mp4"
