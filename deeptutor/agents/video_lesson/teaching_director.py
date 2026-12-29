"""Shared quantitative lesson director. Model cues are data, never expressions."""
import math
import re

MODELS = {"lapse":"altitude", "linear":"trend", "spring":"bars"}
SHOTS = ("wide","track","focus")
STEPS = ("rule","substitute","solve")
MARKS = ("none","underline","circle","guide")


def data(model, p):
    if model=="lapse":
        xs=p["heights"]
        m,b=-p["rate"]/100,p["baseTemp"]
    else:
        if not all(re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,2})?",s) for s in p["labels"]):
            raise ValueError("Expected numeric axis")
        xs=list(map(float,p["labels"]))
        ys=p["values"]
        if xs[0]!=0 or xs[1]<=0 or any(not math.isclose(x,i*xs[1]) for i,x in enumerate(xs)):
            raise ValueError("Expected a uniform axis from zero")
        b=ys[0]
        m=(ys[1]-b)/xs[1]
        if model=="spring" and (b!=0 or m<=0 or p["unit"] not in ("N","牛","牛顿")):
            raise ValueError("Invalid Hooke law")
        if m==0 or any(not math.isclose(m*x+b,y,abs_tol=1e-7) for x,y in zip(xs,ys)):
            raise ValueError("Inconsistent linear series")
    return xs,m,b


def attach(plan, raw):
    model=raw.get("director")
    if not isinstance(model,str) or MODELS.get(model)!=plan["component"]:
        return plan
    actions=raw.get("actions",[])
    if not isinstance(actions,list) or len(actions)!=len(plan["actions"]):
        return plan
    try:
        xs,m,b=data(model,plan["params"])
    except (ValueError,TypeError):
        return plan
    if len(xs)!=len(actions) or len(xs)<3:
        return plan
    clean=[]
    for i,(cue,action) in enumerate(zip(actions,plan["actions"])):
        if (action["target"]!=i or cue.get("shot") not in SHOTS or cue.get("write") not in STEPS
                or cue.get("mark") not in MARKS):
            return plan
        clean.append(dict(action,**{k:cue[k] for k in ("shot","write","mark")}))
    return dict(plan,director=model,actions=clean)


def inspect(plan, beat, state, end, line):
    model=plan["director"]
    xs,m,b=data(model,plan["params"])
    cue=plan["actions"][beat]
    x,y=float(state["x"]),float(state["y"])
    goal=xs[cue["target"]]
    issues=[]
    if any(cue[k]!=state.get(k) for k in ("shot","mark","write")):
        issues.append("director_mismatch")
    if not math.isclose(y,m*x+b,abs_tol=1e-6) or not math.isclose(float(state["result"]),m*goal+b,abs_tol=1e-6):
        issues.append("invalid_formula")
    if not math.isclose(x,goal,abs_tol=1e-6) and not any(q in line for q in "？?"):
        issues.append("sync_clock")
    if end and cue["write"]=="substitute" and state.get("solved")!="true":
        issues.append("complete_step")
    if end and beat>0 and model=="linear" and state.get("guide")!="true":
        issues.append("guide_point")
    if end and ("比前" in line or "比甲" in line) and state.get("comparison")!="true":
        issues.append("compare_prior")
    return issues


def repair(plan,beat,action,previous):
    cue=plan["actions"][beat]
    if action in ("complete_step","substitution") and cue["write"]=="substitute":
        key="expandSteps"
    elif action in ("sync_clock","trial_clock"):
        key="syncClock"
    elif action=="guide_point":
        key="guideSteps"
    elif action=="compare_prior" and previous.get("director")==plan["director"]:
        plan["comparePrior"]=True
        if plan["director"]=="linear":
            plan["lineKey"]=True
        return
    elif action=="frame_wide":
        cue["shot"]="wide"
        return
    elif action=="circle_result":
        plan["ring"]=True
        return
    else:
        return
    plan[key]=sorted(set(plan.get(key,[]))|{beat})
