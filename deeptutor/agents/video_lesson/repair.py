"""Private scene revisions. Never write to the original lesson or its cache."""
import base64
import io
import json
from pathlib import Path

from .narration import clips_from_voice_module, speak_with_settings, voice_module
from .beats import stamp_beats
from .timeline import LEAD_FRAMES, TAIL_FRAMES


class RepairError(Exception):
    pass


def read_source(folder, name):
    path = folder / name
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 100_000_000:
        raise RepairError("课件源文件缺失或过大。")
    return path.read_text(encoding="utf-8")


def load(folder):
    spec = json.loads(read_source(folder, "lesson-spec.json"))
    if not spec.get("scenes"):
        raise RepairError("课件没有分镜。")
    return spec


def pictures(scene):
    return [b for b in scene.get("blocks", []) if b.get("type") == "illustration"]


def summary(spec, report):
    from .scene_edit import targets, rewritable
    lines = {n["id"]: n["text"] for n in spec.get("narration", [])}
    quality = report.get("presentation") or {}
    labels = {"audio":"检查旁白是否缺失", "captions":"核对字幕与讲稿", "cue_order":"检查出现顺序",
              "image":"部分插图缺失", "content":"核对画面与讲稿", "visual_cues":"检查重点是否跟随旁白",
              "visual_conflict":"核对图示与讲解"}
    rows = {r["scene"]:r for r in quality.get("scenes") or report.get("scenes", [])}
    result = []
    for i, scene in enumerate(spec["scenes"], 1):
        key = scene.get("voice")
        text = lines.get(key, "")
        shared = sum(s.get("voice")==key for s in spec["scenes"]) != 1
        issues = [labels[k] for k in rows.get(i, {}).get("review", []) if k in labels]
        issues.extend((report.get("teaching_notes") or {}).get(str(i), []))
        if i in report.get("layout_scenes", []):
            issues.append("检查文字重叠或越界")
        result.append(dict(title=scene.get("heading") or f"第{i}幕", text=text, issues=issues,
                           voice=bool(text and not shared), rewrite=bool(text and not shared and rewritable(scene)),
                           redraw=len(targets(scene))==1, picture=len(pictures(scene))==1))
    return {"scenes":result, "score":quality.get("score"),
            "layout":{"ok":"排版抽检通过","review":"排版需要复核"}.get(report.get("layout"),"未完成排版抽检")}


def clean_picture(data):
    from PIL import Image
    try:
        prefix, encoded = data.split(",", 1)
        if prefix not in ("data:image/png;base64","data:image/jpeg;base64") or len(encoded)>4_000_000:
            raise ValueError
        with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True)), formats=["PNG","JPEG"]) as pic:
            if pic.width * pic.height > 12_000_000:
                raise ValueError
            from PIL.ImageOps import exif_transpose
            image = exif_transpose(pic).convert("RGB")
            image.thumbnail((1920, 1920))
            dest = io.BytesIO()
            image.save(dest, "JPEG", quality=94)
            return "data:image/jpeg;base64," + base64.b64encode(dest.getvalue()).decode()
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise RepairError("请选择有效的 PNG 或 JPEG，最大 3 MB、1200 万像素。") from exc


async def revise(spec, clips, request):
    index, mode = request.get("index"), request.get("mode")
    if type(index) is not int or not 0 <= index < len(spec["scenes"]):
        raise RepairError("请选择有效分镜。")
    scene = spec["scenes"][index]
    key = scene.get("voice")
    band = spec.get("gradeBand")
    if band not in ("primary_low","primary_high","junior","senior_high"):
        band = ""
    instruction = request.get("instruction","")
    if not isinstance(instruction,str) or len(instruction)>400:
        raise RepairError("修改要求限 400 字。")
    if mode == "redraw":
        from .scene_edit import redraw
        await redraw(scene,instruction.strip())
        return
    if mode == "rewrite":
        from .scene_edit import rewrite
        if not summary(spec,{})["scenes"][index]["rewrite"] or key not in clips:
            raise RepairError("本幕不支持独立重讲。")
        line = next(n for n in spec["narration"] if n["id"]==key)
        request = dict(request,text=await rewrite(scene,line,instruction.strip(),grade_band=band))
        mode = "voice"
    if mode == "picture":
        targets = pictures(scene)
        if len(targets)!=1:
            raise RepairError("仅支持含一张独立插图的分镜。")
        targets[0]["src"] = clean_picture(request.get("image") or "")
        return
    if mode not in ("timing","voice") or key not in clips:
        raise RepairError("缺少本幕语音时间轴。")
    if mode == "voice":
        text = request.get("text")
        if not isinstance(text,str) or not 0<len(text.strip())<=1200 or not summary(spec,{})["scenes"][index]["voice"]:
            raise RepairError("需要独立讲稿，限 1200 字。")
        line = next(n for n in spec["narration"] if n["id"]==key)
        line["text"] = text.strip()
        from .content_check import check_content
        if any(d.get("severity")=="error" and d.get("path","").startswith(f"scenes[{index}].")
               for d in check_content(spec)):
            raise RepairError("本幕画面与内容检查未通过，请核对讲稿。")
        try:
            clip = (await speak_with_settings(line["text"],grade_band=band) if band
                    else await speak_with_settings(line["text"]))
            if not clip.audio or clip.frames <= 0:
                raise ValueError
        except Exception as exc:
            raise RepairError("重新配音失败，请检查语音模型配置和额度。") from exc
        clips[key] = clip
        scene["frames"] = LEAD_FRAMES + clip.frames + TAIL_FRAMES
        if "".join(b.get("say","") for b in scene.get("beats",[])).strip()!=line["text"]:
            scene.pop("beats",None)
    elif not (scene.get("physicsDemo") or scene.get("process") or
              any(b.get("think") for b in scene.get("beats",[]))):
        scene.pop("beats",None)
    scene.pop("prediction",None)
    for block in scene.get("blocks",[]):
        for field in ("revealAtFrames","dimSpans","spotSpans","spokenStarts","spokenFrames",
                      "partFrames","drawWindow","itemWindow","stepFrames"):
            block.pop(field,None)
    stamp_beats({"scenes":[scene],"narration":spec.get("narration",[])},clips)


async def rebuild(folder: Path, temp: Path, data):
    import asyncio
    from .runtime import prepare_workdir_spec, build_lesson, write_page
    from .capability import _chapters_from_build, _checkpoints_from_spec, _build_length
    from .layout_check import sample_frames, check_layout
    spec = load(folder)
    clips = clips_from_voice_module(read_source(folder,"voice.ts"))
    if not clips or any(s.get("voice") and s["voice"] not in clips for s in spec["scenes"]):
        raise RepairError("课件配音源文件不完整。")
    await revise(spec, clips, data)
    entry = prepare_workdir_spec(temp, spec, voice_module(clips))
    bundle = temp / "player.js"
    build = await build_lesson(entry,bundle)
    if not build.ok or len(build.scenes)!=len(spec["scenes"]):
        raise RepairError("分镜重建未通过检查，原课件已保留。")
    page = write_page(bundle,temp/"lesson.html",title=spec.get("title") or "修订课件",
                      language=spec.get("language") or "zh",board_spec=spec,timings=build.scenes,
                      checkpoints=_checkpoints_from_spec(spec,_chapters_from_build(build.scenes)))
    scene = build.scenes[data["index"]]
    total = _build_length(build)
    frames = sorted({min(total-1,int(scene["start"])+f) for f in sample_frames(int(scene["duration"]))})
    try:
        issues = await asyncio.to_thread(check_layout,page,frames,require_player_frame=True)
    except Exception:
        issues = None
    from .delivery import delivery_report
    report = delivery_report(spec,clips,[])
    # The revision only replaces one scene. Retain original image and audio warnings elsewhere.
    if (folder/"lesson-delivery.json").is_file():
        try:
            old = json.loads(read_source(folder,"lesson-delivery.json"))
            for key, notes in old.get("teaching_notes",{}).items():
                if key != str(data["index"]+1) and isinstance(notes,list):
                    report["teaching_notes"][key] = notes
        except (RepairError,ValueError,AttributeError,OSError):
            pass
    raw = json.dumps(report,ensure_ascii=False).encode()
    (temp/"lesson-delivery.json").write_bytes(record_layout(raw,issues,build.scenes))
    return page, "ok" if issues==[] else "review"

def record_layout(raw, issues, scenes):
    import re
    report = json.loads(raw)
    report["layout"] = "unknown" if issues is None else "review" if issues else "ok"
    frames = {int(f) for issue in issues or [] for f in re.findall(r"frame (\d+)", issue)}
    report["layout_scenes"] = [i for i,s in enumerate(scenes,1)
        if any(int(s["start"]) <= f < int(s["start"])+int(s["duration"]) for f in frames)]
    return json.dumps(report,ensure_ascii=False).encode()
