"""Resolve experiment clocks before rendering. Seeking never mutates simulation state."""
from math import isclose


def snapshot(p, t):
    x = p["speed"]*t
    y = .5*p["g"]*t*t
    vy = p["g"]*t
    pe = p["mass"]*p["g"]*(p["height"]-y)
    ke = .5*p["mass"]*(p["speed"]**2+vy**2)
    return dict(t=t,x=x,y=y,vy=vy,pe=pe,ke=ke)


def connect(scenes):
    from .collision import connect_carts
    connect_carts(scenes)
    memory = {}
    for i, scene in enumerate(scenes):
        plan = scene.get("animation") or {}
        if plan.get("component") != "projectile":
            continue
        p = plan["params"]
        key = p["experiment"]
        constants = tuple(p[k] for k in ("speed","height","mass","g"))
        previous = memory.get(key)
        if previous and (previous["constants"] != constants or previous["end"]["t"] > p["times"][0]):
            raise ValueError(f"第{i+1}幕的实验参数变化或时钟倒退，请更换实验编号或修正参数。")
        initial = previous["end"] if previous else snapshot(p,0)
        end = snapshot(p,p["times"][-1])
        plan["continuity"] = dict(start=initial, end=end,
                                  previous=previous["index"] if previous else None,
                                  history=previous["history"] if previous else [])
        history = sorted(set(plan["continuity"]["history"]+p["times"]))
        memory[key] = dict(constants=constants,end=end,index=i,history=history)


def check_flight(plan, target, state, end, line):
    p = plan["params"]
    t = float(state["t"])
    issues = []
    goal = p["times"][target]
    start = plan["continuity"]["start"]["t"]
    if not start <= t <= goal+1e-6 or (end and abs(goal-t)>.001):
        issues.append("clock_mismatch")
    # For explicit endpoint statements the result should be visible by mid-sentence.
    if not end and t < goal-.001 and not any(q in line for q in "？?"):
        names = [str(goal), str(float(goal))]
        if int(goal)==goal and 0<=goal<=10:
            names.extend([str(int(goal)), "零一二三四五六七八九十"[int(goal)]])
        if any(prefix+name+"秒" in line for name in names for prefix in ("到","第","经过")):
            issues.append("sync_clock")
    for key,value in snapshot(p,t).items():
        if not isclose(float(state[key]),value,abs_tol=1e-6):
            issues.append("invalid_"+key)
    if not isclose(float(state["freeY"]),float(state["y"]),abs_tol=1e-6):
        issues.append("fall_mismatch")
    if not isclose(float(state["pe"])+float(state["ke"]),
                   p["mass"]*(p["g"]*p["height"]+.5*p["speed"]**2),abs_tol=1e-6):
        issues.append("energy_mismatch")
    if end and "受重力" in line and isclose(float(state["y"]),p["height"]) and not plan.get("forceKey"):
        issues.append("force_key")
    if end and t > 0 and state.get("guide") != "true" and any(w in line for w in ("两球","同时","下落","竖直","高度","落地")):
        issues.append("equal_height")
    if end and start > 0 and t>start and state.get("memory") != "true":
        issues.append("trace_history")
    if "energy" in plan.get("links",[]) and state.get("focus") != "true" and not any(w in line for w in ("能量","动能","势能","机械能")):
        issues.append("reduce_load")
    return issues
