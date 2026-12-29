"""Re-render selected scenes from a trusted local LinKey segmented export."""
import argparse
import base64
import json
import os
import shutil
import subprocess
from pathlib import Path

if __package__:
    from .film_review import fingerprint, repair_plan
else:
    from film_review import fingerprint, repair_plan


def rebuild(video, source, report, output):
    from playwright.sync_api import sync_playwright
    spec = json.loads((source/"lesson-spec.json").read_text(encoding="utf-8-sig"))
    audit = json.loads(report.read_text(encoding="utf8"))
    for key, value in fingerprint(video, source/"lesson-spec.json").items():
        if audit.get(key) != value:
            raise ValueError("The review does not match this film or scene spec")
    updated, changed = repair_plan(spec, audit)
    if not changed:
        raise ValueError("No supported new repair. Keep source and inspect report.")
    output.mkdir(parents=True,exist_ok=False)
    d = output/"bundle"
    d.mkdir()
    runtime = Path(__file__).resolve().parent/"remotion"
    for filename in ("Lesson.tsx","kit.tsx","figures.tsx","china_outline.json","voice.ts","lesson.html"):
        shutil.copyfile(source/filename,d/filename)
    shutil.copyfile(runtime/"scene_spec.tsx",d/"scene_spec.tsx")
    (d/"lesson-spec.json").write_text(json.dumps(updated,ensure_ascii=False),encoding="utf8")
    (output/"changed.json").write_text(json.dumps(changed),encoding="utf8")
    subprocess.run(["node",str(runtime/"build.mjs"),str(d/"Lesson.tsx"),str(d/"player.js")],
                   env=dict(os.environ,DEEPTUTOR_REMOTION_RUNTIME=str(runtime)),check=True)
    lens = [s["frames"] for s in spec["scenes"]]
    for i in range(len(lens)):
        if i not in changed:
            shutil.copyfile(source/f"part{i}.mp4",d/f"part{i}.mp4")
    print("Selected scene indices and beats",changed,flush=True)
    html=(d/'lesson.html').read_text(encoding='utf8').replace('<script src="player.js"></script>','<script>'+(d/'player.js').read_text(encoding='utf8').replace('</script',r'<\/script')+'</script>')
    h=output/'preview.html'
    h.write_text(html,encoding='utf8')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport=dict(width=960,height=540))
        page.add_init_script('window.__lkExport=true')
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(h.as_uri()+'?frame=0')
        page.wait_for_function('window.__lkPlayerRef != null',timeout=8000)
        client=page.context.new_cdp_session(page)
        for idx,L in enumerate(lens):
            dest=d/f'part{idx}.mp4'
            if dest.exists():
                continue
            print("Rendering scene", idx, flush=True)
            cmd = ["ffmpeg", "-loglevel", "error", "-f", "image2pipe", "-framerate", "30",
                   "-vcodec", "mjpeg", "-i", "-", "-c:v", "libx264", "-threads", "3",
                   "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p", str(d/"render.mp4")]
            with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
                for t in range(L):
                    n = sum(lens[:idx]) + t
                    page.evaluate("(n)=>window.__lkPlayerRef.seekTo(n)", n)
                    page.wait_for_function("(n)=>window.__videoLessonGetFrame()===n", arg=n, timeout=5000)
                    if t == 0:
                        page.wait_for_timeout(70)
                    if errors:
                        raise RuntimeError(errors)
                    if t == min(80, L-1) and spec["scenes"][idx]["heading"] not in page.locator("body").inner_text():
                        raise ValueError("Unexpected scene at frame %s" % n)
                    data = client.send("Page.captureScreenshot", dict(format="jpeg", quality=95, optimizeForSpeed=True))
                    proc.stdin.write(base64.b64decode(data["data"]))
            if proc.returncode:
                raise RuntimeError("ffmpeg failed")
            (d/"render.mp4").replace(dest)
        browser.close()
    (d/"parts.txt").write_text("".join(f"file 'part{i}.mp4'\n" for i in range(len(lens))),encoding="ascii")
    subprocess.run(["ffmpeg","-v","error","-f","concat","-safe","0","-i","parts.txt",
                    "-i",str(video),"-map","0:v","-map","1:a","-c","copy","-movflags",
                    "+faststart",str(output/"candidate.mp4")],cwd=d,check=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("video","source","report","output"):
        parser.add_argument(name,type=lambda x:Path(x).resolve())
    rebuild(**vars(parser.parse_args()))
