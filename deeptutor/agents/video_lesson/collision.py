"""Perfectly inelastic one-dimensional cart experiment, metres and seconds."""
from math import isclose


def snapshot(p, t):
    m, n, u = p["m1"], p["m2"], p["speed"]
    common = m*u/(m+n)
    joined = t >= 1
    shift = max(0,t-1)*common
    return dict(t=t, x1=min(1,t)*u+shift, x2=u+shift,
                v1=common if joined else u, v2=common if joined else 0)


def connect_carts(scenes):
    memory = {}
    for i,scene in enumerate(scenes):
        plan = scene.get("animation") or {}
        if plan.get("component") != "collision":
            continue
        p = plan["params"]
        key = p["experiment"]
        constants = (p["m1"],p["m2"],p["speed"])
        previous = memory.get(key)
        if previous and (previous["constants"] != constants or previous["end"]["t"] > p["times"][0]):
            raise ValueError(f"第{i+1}幕碰撞条件改变或时间倒退，请另设实验编号。")
        initial = previous["end"] if previous else snapshot(p,0)
        end = snapshot(p,p["times"][-1])
        plan["continuity"] = dict(start=initial,end=end,
            previous=previous["index"] if previous else None,
            shot=previous["shot"] if previous else "wide",
            write=previous["write"] if previous else "setup")
        last = plan["actions"][-1]
        memory[key] = dict(constants=constants,end=end,index=i,
                           shot=last["shot"],write=last["write"])


def check_cart(plan, beat, state, end, line):
    p=plan["params"]
    time=float(state["t"])
    issues=[]
    times=plan.get("cueTimes",p["times"])
    goal=times[beat]
    start=times[beat-1] if beat else plan["continuity"]["start"]["t"]
    cue=plan["actions"][beat]
    if state["shot"] != cue["shot"] or state["write"] != cue["write"]:
        issues.append("director_mismatch")
    if (end and cue["shot"]=="follow" and goal==start==0 and beat+1<len(times)
            and times[beat+1]==1 and "跟拍" in line):
        issues.append("lead_in")
    if not end and "碰撞瞬间" in line and goal==1 and time<1:
        issues.append("sync_clock")
    if not end and goal==2 and time<2 and any(term in line for term in ("到二秒","到两秒","到2秒")):
        issues.append("sync_clock")
    if end and cue["write"]=="solve" and state.get("ring")!="true":
        issues.append("circle_result")
    if end and cue["write"]=="law" and "冲量" in line and state.get("detail")!="true":
        issues.append("show_zero")
    if time<start-1e-6 or time>goal+1e-6 or end and abs(time-goal)>.001:
        issues.append("clock_mismatch")
    for key,value in snapshot(p,time).items():
        if not isclose(value,float(state[key]),abs_tol=1e-6):
            issues.append("invalid_"+key)
    total=p["m1"]*float(state["v1"])+p["m2"]*float(state["v2"])
    if not isclose(total,p["m1"]*p["speed"],abs_tol=1e-6):
        issues.append("momentum_mismatch")
    if end and time>1 and cue["shot"]=="pair" and state.get("reference")!="true":
        issues.append("track_reference")
    if float(state["margin"]) < 0:
        issues.append("frame_pair")
    return issues
