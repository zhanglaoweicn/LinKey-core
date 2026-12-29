"""Local, per-scene review. Uncertain pedagogy flags never trigger model retries."""
import re
from fractions import Fraction

_FINAL = re.compile(r"(?:所以|因此|故|答案是|答案为|解得|最终得到|最终答案是)?[，,]?([a-zA-Z])(?:=|等于)([+-]?\d{1,9}(?:\.\d{1,7}|/\d{1,9})?)")
_UNCERTAIN = re.compile("错|反例|误区|假设|若|如果|不是|试一试|猜|预测|选项|[?？]|例如|对比|另一|分别|假如|判断|检验|代入")


def _answer(text):
    clean = re.sub(r"[\s$]", "", text.strip().rstrip("。！!")).replace("＝","=").replace("−","-")
    hit = _FINAL.fullmatch(clean)
    if not hit:
        return None
    try:
        return hit[1], Fraction(hit[2])
    except (ValueError, ZeroDivisionError):
        return None


def answer_conflicts(spec):
    """Only one bare formula and one unqualified spoken answer for the same variable."""
    voices = {n.get("id"): n.get("text") for n in spec.get("narration") or [] if isinstance(n,dict)}
    for i, scene in enumerate(spec.get("scenes") or []):
        if not isinstance(scene,dict) or scene.get("checkpoint") or scene.get("process") or scene.get("physicsDemo"):
            continue
        blocks = scene.get("blocks") or []
        if len(blocks)!=1 or not isinstance(blocks[0],dict) or blocks[0].get("type")!="formula":
            continue
        text = str(voices.get(scene.get("voice")) or "")
        if _UNCERTAIN.search(str(scene.get("heading"))+text):
            continue
        spoken = _answer(text)
        shown = _answer(str(blocks[0].get("latex") or ""))
        if spoken and shown and spoken[0]==shown[0] and spoken[1]!=shown[1]:
            yield dict(code="answer-voice-conflict", severity="error", path=f"scenes[{i}].blocks[0]",
                       message=f"第{i+1}幕中 {shown[0]} 的板书答案为 {shown[1]}，旁白为 {spoken[1]}。请代回原题核对后统一。")


def _flat(s):
    return re.sub(r"[\W_]+","",str(s)).casefold()


def review_notes(spec,clips,diagnostics):
    lines = {n["id"]:n.get("text","") for n in spec.get("narration",[])}
    previous = ""
    notes = {}
    conflicts = {d["path"] for d in answer_conflicts(spec)}
    for i, scene in enumerate(spec.get("scenes",[])):
        flags = []
        key = scene.get("voice")
        text = lines.get(key) or ""
        blocks = scene.get("blocks") or []
        if f"scenes[{i}].blocks[0]" in conflicts:
            flags.append("板书和旁白给出的答案不一致，请代回原题核对")
        static = blocks and not any(scene.get(k) for k in ("physicsDemo","process","checkpoint","prediction"))
        static = static and all(b.get("type") in ("card","bullets","text") for b in blocks)
        visible = _flat("".join(str(b.get("title",""))+str(b.get("text",""))+"".join(map(str,b.get("items") or []))
                                  for b in blocks)) if static else ""
        if visible and len(visible)>=12 and previous==visible:
            flags.append("与上一幕板书文字相同，检查是否需要增加示例或对比")
        if len(visible)>=30 and visible==_flat(text):
            flags.append("旁白逐字重复板书，可补充推理或提问")
        previous = visible
        if spec.get("gradeBand")=="primary_low" and re.search("导数|微积分|向量内积|二次函数|对数函数",text):
            flags.append("小学低年级讲解出现高阶术语，检查能否用实物或短句说明")
        clip = clips.get(key)
        frames = getattr(clip,"frames",0)
        if frames:
            starts = [t for t,_ in getattr(clip,"captions",[])]
            for (start, words), end in zip(getattr(clip,"captions",[]), starts[1:]+[frames]):
                units = sum(1 if ord(ch)>127 else 0.55 for ch in str(words))
                if units > 42 or (units > 8 and units*30 > 10*(end-start)):
                    flags.append("字幕过长或切换过快，请拆句并检查底部遮挡")
                    break
            if starts and (starts!=sorted(starts) or min(starts)<0 or max(starts)>=frames):
                flags.append("字幕起点乱序或超出本幕音轨")
        if any(d.get("code")=="audio-qc" and str(d.get("path","")).startswith(f"scene {i+1}:") for d in diagnostics):
            flags.append("音频质检提示，请复听语速、音量和停顿")
        if any(d.get("code")=="base-schematic" and str(d.get("path","")).startswith(f"scenes[{i}].") for d in diagnostics):
            flags.append("本幕使用内置示意图，请核对结构与标注")
        if flags:
            notes[str(i+1)]=flags
    return notes
