"""Bounded opt-in quality loop for the trusted MP4 exporter."""
import asyncio
import json
import math
import re
from copy import deepcopy

from .film_review import review, samples
from .mp4_export import ExportError, read_source

PROBE = """(() => {
 const svg=document.querySelector('[data-subject-animation]');
 const cap=document.querySelector('[data-lk-caption] > div');
 const bottom=svg?.getBoundingClientRect().bottom;
 const box=cap?.getBoundingClientRect();
 return {state:svg?{...svg.dataset}:null,
   crowded:!!(box && (box.top<bottom || cap.scrollWidth>cap.clientWidth+1)),
   board:svg?.querySelector('[data-panel="board"]')?.textContent || ''};
})()"""


def expected(params, angle, t):
    theta = math.radians(angle)
    weight = params["mass"] * params["g"]
    a = params["g"] * math.sin(theta)
    return dict(parallel=weight*math.sin(theta), normal=weight*math.cos(theta),
                a=a, v=t*a, distance=t*t*a/2)


def _number(text):
    """Short nonnegative SI values, in Chinese speech or decimal notation."""
    text = text.translate(str.maketrans("零一二三四五六七八九两点", "01234567892."))
    if "十" in text:
        tens, ones = text.split("十", 1)
        text = (tens or "1") + (("0" if ones.startswith(".") else "") + ones if ones else "0")
    return float(text)


def spoken_claims(line, params, angle):
    """Only grade explicit values and units. Do not rewrite speech on a conflict."""
    if any(c in line for c in "？?"):
        return []
    expected_state = expected(params, angle, params["seconds"])
    failures = []
    pattern = r"(?<![负百千万])([0-9零一二三四五六七八九两十点.]+)(米每二次方秒|米每秒平方|米每秒|牛顿|牛)"
    for match in re.finditer(pattern, line):
        raw, unit = match.groups()
        prefix = line[:match.start()]
        if unit.startswith("牛"):
            if "支持力" in prefix.split("，")[-1]:
                key = "normal"
            elif "沿" in prefix or "分力" in prefix:
                key = "parallel"
            else:
                continue
        elif unit == "米每秒":
            if "末速度" not in prefix:
                continue
            key = "v"
        elif "加速度" in prefix and "重力加速度" not in prefix:
            key = "a"
        else:
            continue
        try:
            value = _number(raw)
        except ValueError:
            continue
        if not math.isclose(value, expected_state[key], abs_tol=.051):
            failures.append("speech_"+key)
    return failures


def check(scene, beat, obs, end):
    """Compute facts independently of the TypeScript animation and the vision model."""
    issues = ["caption_fit"] if obs["crowded"] else []
    plan = scene.get("animation") or {}
    if not plan:
        return issues
    state = obs["state"]
    if not state or state["subjectAnimation"] != plan["component"]:
        return issues + ["missing_component"]
    target = next((a["target"] for a in plan["actions"] if a["beat"] == beat), None)
    if target is not None and int(state["target"]) != target:
        issues.append("target_mismatch")
    if plan.get("director") and target is not None:
        from .teaching_director import inspect
        return issues + inspect(plan,beat,state,end,scene["beats"][beat]["say"])
    if plan["component"] == "collision" and target is not None:
        from .collision import check_cart
        return issues + check_cart(plan,beat,state,end,scene["beats"][beat]["say"])
    if plan["component"] == "projectile" and target is not None:
        from .flight import check_flight
        if plan["params"]["times"][target]**2*plan["params"]["g"] < 2*plan["params"]["height"] and "同时落地" in scene["heading"]:
            issues.append("defer_answer")
        return issues + check_flight(plan,target,state,end,scene["beats"][beat]["say"])
    if plan["component"] != "incline" or target is None:
        return issues
    p = plan["params"]
    angle, t = float(state["angle"]), float(state["t"])
    if not (0 <= t <= p["seconds"] and 0 <= angle <= 65):
        return issues + ["invalid_state"]
    if end and abs(angle-p["degrees"][target]) > .01:
        issues.append("angle_mismatch")
    for key, value in expected(p, angle, t).items():
        if not math.isclose(float(state[key]), value, abs_tol=1e-6):
            issues.append("invalid_"+key)
    line = scene["beats"][beat]["say"]
    if end:
        issues.extend(spoken_claims(line, p, p["degrees"][target]))
    links = plan.get("links", [])
    if ("motion" not in links and "分力" in line and "加速度" not in line
            and "a = " in obs["board"] and "加速度" in "".join(b["say"] for b in scene["beats"][beat+1:])):
        issues.append("early_acceleration")
    if "motion" in links and not any(q in line for q in "？?"):
        if "末速度" in line and "v = at" in obs["board"] and "×" not in obs["board"]:
            issues.append("substitution")
        if "末速度" in line and t < p["seconds"]-.001:
            issues.append("trial_clock")
        if "加速度" in line and "末速度" not in line and "v = " in obs["board"]:
            issues.append("early_velocity")
    return issues


class Audit:
    def __init__(self, root):
        self.cache = root/"jpeg"
        self.cache.mkdir()
        self.changed = None
        self.observed = {}

    def configure(self, spec, timings, work):
        self.spec = deepcopy(spec)
        self.index = {}
        self.probes = {}
        for i, (scene, row) in enumerate(zip(self.spec["scenes"], timings)):
            scene["frames"] = row["duration"]
            start = row["start"]
            if not scene.get("beats"):
                raise ExportError("自动审课需要分句时间轴，请使用普通导出。")
            times = [b["atFrames"] for b in scene["beats"]] + [row["duration"]]
            for a,b in zip(times,times[1:]):
                if b-a < 4:
                    raise ExportError("讲解时间轴过短，无法可靠审课。")
            for n in range(start, start+row["duration"]):
                self.index[n] = i
            for k,(a,b) in enumerate(zip(times,times[1:])):
                for offset,end in [((a+b)//2, False), (max(a,b-9),True)]:
                    self.probes[(start+offset)//2] = (i,k,end)
        samples(self.spec["scenes"])
        (work/"timeline.json").write_text(json.dumps(self.spec,ensure_ascii=False),encoding="utf8")

    def path(self, n):
        return self.cache/f"{n}.jpg"

    def reuse(self, n):
        return self.changed is not None and self.index[n] not in self.changed

    def observe(self, n, call):
        if n//2 in self.probes:
            self.observed[n//2] = call("Runtime.evaluate", expression=PROBE,
                                       returnByValue=True)["result"]["value"]

    def inspect(self):
        facts = []
        scales = distances(self.spec)
        if len(set(scales)) > 1:
            for i,scene in enumerate(self.spec["scenes"]):
                plan = scene.get("animation") or {}
                if (plan.get("component")=="incline" and "motion" in plan.get("links",[])
                        and plan.get("scaleDistance") != max(scales)):
                    n = next(n for n,entry in self.probes.items() if entry[0]==i)
                    facts.append(dict(scene=scene["voice"], frame=n, action="shared_scale",
                                      severity="minor", evidence="inconsistent metres per pixel", source="local"))
        for n,(i,k,end) in self.probes.items():
            scene = self.spec["scenes"][i]
            obs = self.observed[n]
            for action in check(scene,k,obs,end):
                facts.append(dict(scene=scene["voice"], frame=n, action=action,
                                  severity="major", evidence="renderer", source="local"))
        return facts


def distances(spec):
    result = []
    for scene in spec["scenes"]:
        plan = scene.get("animation") or {}
        if plan.get("component")=="incline" and "motion" in plan.get("links",[]):
            p = plan["params"]
            result.append(expected(p,max(p["degrees"]),p["seconds"])["distance"])
    return result


def propose(spec, probes, findings):
    output = deepcopy(spec)
    changed = set()
    pending = []
    for issue in findings:
        n = issue.get("frame")
        if (type(n) is not int or n not in probes or not isinstance(issue.get("evidence"),str)
                or not issue["evidence"].strip()):
            pending.append(issue)
            continue
        i,k,_ = probes[n]
        s = output["scenes"][i]
        action = issue.get("action")
        plan = s.get("animation") or {}
        line = s["beats"][k]["say"]
        links = plan.get("links",[])
        prior = deepcopy(s)
        if issue.get("scene") != s["voice"]:
            pending.append(issue)
            continue
        if action == "caption_fit":
            s["fitCaption"] = True
        elif plan.get("director"):
            from .teaching_director import repair
            previous = (output["scenes"][i-1].get("animation") or {}) if i else {}
            repair(plan,k,action,previous)
        elif plan.get("component") == "collision":
            cue = plan["actions"][k]
            times = plan["params"]["times"]
            if action=="color_key" or (action=="manual" and "图例" in issue["evidence"] and "颜色" in issue["evidence"]):
                for j, other in enumerate(output["scenes"]):
                    linked = other.get("animation") or {}
                    if (linked.get("component")=="collision" and not linked.get("colorKey")
                            and linked["params"]["experiment"]==plan["params"]["experiment"]
                            and linked["continuity"]["start"]["t"]<1):
                        linked["colorKey"]=True
                        changed.add(j)
            elif action == "lead_in" and cue["shot"]=="follow" and times[k:k+2]==[0,1]:
                plan.setdefault("cueTimes",list(times))[k] = .65
            elif action == "track_reference" and cue["shot"]=="pair":
                plan["reference"] = True
            elif action == "circle_result" and cue["write"]=="solve":
                plan["ring"] = True
            elif action in ("show_zero","substitution") and cue["write"]=="law":
                plan["detail"] = True
            elif action in ("sync_clock","trial_clock") and times[k]>0:
                plan["syncClock"] = sorted(set(plan.get("syncClock",[])) | {k})
            elif action=="frame_pair":
                cue["shot"]="wide"
        elif plan.get("component") == "projectile":
            flags = {"equal_height":"equalHeight", "trace_history":"traceHistory", "reduce_load":"guided", "force_key":"forceKey"}
            if isinstance(action,str) and action in flags:
                plan[flags[action]] = True
            elif action == "defer_answer" and "同时落地" in s["heading"]:
                s["heading"] = "两球何时落地？"
            elif action in ("sync_clock","trial_clock"):
                plan["syncClock"] = sorted(set(plan.get("syncClock",[])) | {k})
        elif plan.get("component") == "incline":
            if action == "early_acceleration" and "motion" not in links and "分力" in line:
                plan["holdBoard"] = sorted(set(plan.get("holdBoard",[])) | {k})
            elif action == "shared_scale" and "motion" in links:
                plan["scaleDistance"] = max(distances(output))
            elif action == "force_key" and "forces" in links:
                plan["forceKey"] = True
            elif action == "substitution" and "board" in links and "motion" not in links and "除以" in line:
                plan["reviewedSubstitution"] = True
            elif "motion" in links and not any(q in line for q in "？?"):
                if action == "substitution" and "末速度" in line:
                    plan["reviewedSubstitution"] = True
                if action in ("trial_clock","substitution") and "末速度" in line:
                    plan["reviewedTrials"] = sorted(set(plan.get("reviewedTrials",[])) | {k})
                if action == "early_velocity" and "加速度" in line and "末速度" not in line:
                    plan["holdMotion"] = sorted(set(plan.get("holdMotion",[])) | {k})
        if prior != s:
            changed.add(i)
        else:
            pending.append(issue)
    return output, changed, pending


def rank(findings):
    return (sum(x.get("source") == "local" for x in findings),
            sum(x.get("severity") == "major" for x in findings), len(findings))


async def run(source, work, stop, render):
    work.mkdir(parents=True, exist_ok=True)
    spec, voice, _ = read_source(source)
    if sum(len(s.get("beats",[])) for s in spec["scenes"]) > 24:
        raise ExportError("本次审课支持最多 24 句，请分段生成或选择普通导出。")
    audit = Audit(work)
    history = []
    best = None
    prior = None
    active = source
    for attempt in range(3):
        if stop.is_set():
            raise ExportError("已取消导出")
        folder = work/f"round-{attempt}"
        movie = await render(active, folder, stop, audit)
        facts = audit.inspect()
        (folder/"observed.json").write_text(json.dumps(audit.observed, ensure_ascii=False),encoding="utf8")
        report = await asyncio.to_thread(review, movie, folder/"timeline.json",
                                         folder/"audit", export=True, stop=stop)
        if stop.is_set():
            raise ExportError("已取消导出")
        visual = [dict(x, source="vision") for x in report["findings"]]
        findings = facts + visual
        row = dict(round=attempt, model=report["model"], samples=len(audit.probes),
                   regenerated=sorted(audit.changed) if attempt else None,
                   findings=findings, teaching=report.get("teaching",{}), accepted=False)
        history.append(row)
        if prior is not None:
            previous = {(x["scene"],x["frame"],x["action"]) for x in prior if x["source"]=="local"}
            old = history[-2]["teaching"]
            new = row["teaching"]
            regression = any(new[k]["score"] < old[k]["score"]-1 for k in old)
            if regression or rank(findings) >= rank(prior) or any(
                (x["scene"],x["frame"],x["action"]) not in previous for x in facts
            ) or rank(findings)[1] > rank(prior)[1]:
                break
        row["accepted"] = True
        best, prior = movie, findings
        if not findings or attempt == 2:
            break
        spec, changed, _ = propose(spec, audit.probes, findings)
        if not changed:
            break
        audit.changed = changed
        active = work/f"input-{attempt+1}"
        active.mkdir()
        (active/"lesson-spec.json").write_text(json.dumps(spec,ensure_ascii=False),encoding="utf8")
        (active/"voice.ts").write_text(voice,encoding="utf8")
    summary = dict(selected=best.parent.name, rounds=history,
                   status="check" if prior else "repaired" if len(history)>1 else "clear")
    (work/"quality.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf8")
    return best
