"""Data-only animation contracts shared by LessonWriter and LessonSpec."""
from math import isfinite

# Teaching intent -> component, illustrative parameter payload, constraints.
LIBRARY = {
    "momentum": ("collision", {"experiment":"C","m1":2,"m2":1,"speed":3,"times":[0,0.5,1,2]}, "光滑水平轨道，两车完全非弹性正碰。左车向右，右车静止，初始净间距为左车一秒路程，1秒碰撞并粘住。质量kg，初速m/s，times为本幕每拍结束时的实验秒数，0至2秒非递减。"),
    "flight": ("projectile", {"experiment":"A","height":20,"speed":10,"mass":1,"g":10,"times":[0,1,2]}, "同高度平抛和自由落体对照，忽略空气阻力。height米，speed水平初速米每秒，mass每球千克，times为本幕各拍对应的绝对秒数，非递减，不能超过落地时刻。"),
    "mechanics": ("incline", {"mass":2,"g":10,"degrees":[0,30,60],"seconds":1}, "光滑斜面，质量kg、重力加速度m/s²、相对水平的倾角0到65度、静止释放后的时间秒；只有重力与支持力。"),
    "projection": ("shadow", {"height":10,"degrees":[20,40,60]}, "春秋分当地正午竖杆投影，height为杆高米，degrees为纬度绝对值0至80度，不是太阳高度角"),
    "compare": ("bars", {"labels":["甲","乙"],"values":[8,12],"unit":"毫米"}, "同单位非负量，逐项比较"),
    "change": ("trend", {"labels":["春","夏","秋"],"values":[12,24,16],"unit":"℃"}, "按时间或自变量连线，允许负值"),
    "elevation": ("altitude", {"baseTemp":24,"rate":0.6,"heights":[0,500,1500]}, "从0开始递增的相对高度米，rate为每上升100米降温℃，自动计算气温"),
    "sunlight": ("latitude", {"degrees":[0,30,60]}, "春秋分正午，纬度绝对值0至90"),
    "orographic": ("rain", {"windFrom":"east"}, "east东来或west西来；严格4拍：暖湿来风、抬升、凝结降水、下沉增温"),
    "causality": ("process", {"labels":["蒸发","凝结"],"details":["水变成水汽","水汽形成水滴"]}, "过程、因果链、结构关系"),
    "derive": ("sequence", {"labels":["移项","化简"],"details":["2x = 9 − 3","x = 3"]}, "逐行板书推导，纯文本"),
}
BY_NAME = {name: intent for intent, (name, _, _) in LIBRARY.items()}


def animation_prompt():
    import json
    catalog = "\n".join(f"{key} / {name} {json.dumps(example, ensure_ascii=False)} {note}"
                        for key, (name, example, note) in LIBRARY.items())
    return """可编排学科动画 v1。知识适合时优先在 scene 上添加 animation，按教学意图自主选择组件并填写当前课的参数。
仍需普通 blocks 用于降级，2到4个 beats，逐拍 say 拼接等于旁白。只输出数据，不写代码或帧号。
animation 对象格式 {"intent":"compare","component":"bars","params":{"labels":["甲","乙"],"values":[8,12],"unit":"米"},"actions":[{"beat":0,"target":0},{"beat":1,"target":1}]}
component 可省略，由 intent 自动路由。每拍一条动作，beat 从0编号，target 是项目下标，首次出现依次覆盖全部项目，可在最后回看。动作省略则逐项讲解。每组2至4项，labels最长8字、details最长13字、unit最长4字，数组等长。数值必须有题目依据，假设或估算需注明。无匹配就省略 animation。
教学导演：先判断要演示的因果关系，再选能展示变化过程的主组件，定量图表只作辅助。同步展示两种视图时在 animation 顶层加 links 数组，禁止重复赋值或给副图另排帧。主副组件共享同一拍、目标与数据。bars 与 trend 可彼此联动，altitude 可联动 trend，shadow 可联动 latitude（解释角度）或 bars（比较影长）。只选一个最有帮助的副图，例如 "links":["latitude"]。
讲春秋分竖杆影长时优先用 projection / shadow 并选择合适的 links。保持杆高和地面条件相同；当地正午太阳高度=90°−纬度绝对值，影长=杆高×tan(纬度绝对值)。选择能直观说明因果的纬度。每拍只讲一个状态，让目标下标跟随正在讲的地点；提出预测题时先停留在已知条件上，公布答案的拍再切到新目标。不要提前泄露答案。说明假设、使用易读的约数，不编造观测值。
跨学科公共导演：对于山地气温 altitude、一次函数 trend、胡克定律 bars，请在 animation 顶层增加 director 字段，值分别为 lapse、linear、spring，每拍在 actions 中填写 shot（wide全景、track跟随、focus推近）、write（rule公式、substitute代入、solve求解）、mark（none、underline下划线、circle圈画、guide辅助线）。如 {"beat":1,"target":1,"shot":"track","write":"substitute","mark":"guide"}。三拍按0、1、2逐一讲解三个观测点，先公式再代入再求解。一次函数使用 change/trend，params.labels 是横坐标纯数字字符串，values 是对应函数值，unit填y；胡克定律使用 compare/bars，labels 是伸长量的纯数字字符串（厘米），values 是弹力牛顿值，unit 填 N。等距横坐标从0开始。海拔用 elevation/altitude。导演模式请不要额外填links。以上须根据当前课题选用，其他主题不加director。
碰撞实验选 momentum / collision，多幕保持同一experiment、m1、m2、speed，时间跨幕延续，允许重复保持。links用["motion","board","momentum"]。每拍一个times值，target依次0、1、2。作为教学导演，在每条actions内另给shot字段（wide全景、follow跟随左车、impact推近碰撞位置、pair跟随粘合双车），write字段（setup列条件、ask预测、law动量守恒式、substitute数字代入、solve解出速度、verify验算动量）。依据讲稿选动作，未讲结果前不要solve或verify。格式示例 {"beat":0,"target":0,"shot":"wide","write":"setup"}。
平抛对照实验：连续多幕跟踪两球选 flight / projectile。沿用同一 experiment、height、speed、mass、g，times 每拍一项，允许重复，actions 的 target 逐拍为 0、1、2，分别对应 times 的下标。新幕从上幕结束时刻继续，第一拍设为上幕末时刻。末时刻不超过 sqrt(2*height/g)。可用 links 同时选 velocity（水平与竖直速度）、energy（平抛球机械能）、board（位移公式），不要提前显示答案。每幕不要加 checkpoint。
光滑斜面专题：用 mechanics / incline 作空间几何主图。例外允许 links 同时选2或3个不同副组件：forces（重力与支持力、重力分解），motion（从静止起在设定时间内匀加速运动），board（同步板书，逐拍从分力推至加速度和末速度）。选择与当前讲解有关的组合。受力分解和公式推导幕请联动 forces 与 board；末速度演示请联动 forces、motion、board，保持目标、讲解角度和物理状态同步。每拍目标对应 degrees 的下标，重复角度时用相同target而非虚构新角度，按场景需要排列2至4个角度；每幕均按题意明确给出参数。题目说水平即0度。问答幕提出预测时保持已有角度，揭晓时再换角度。先示几何变化，再做受力分解、推导和预测，避免在提问时泄露答案。物理引擎用 F∥=mg sinθ、N=mg cosθ、a=g sinθ、v=at 自动算值；分力不是额外作用力。角度与口播必须逐拍对应。请不要把斜面问题画成地理海拔或太阳高度。
意图 / 组件 参数例子 适用范围：
""" + catalog


def _numbers(xs, lo, hi):
    return isinstance(xs, list) and 2 <= len(xs) <= 4 and all(
        type(x) in (float, int) and lo <= x <= hi and isfinite(x) for x in xs)


def _short(x, limit):
    return isinstance(x, str) and 0 < len(x.strip()) <= limit and x.isprintable() and len(x) <= limit


LINKS = {"collision": ("motion","momentum","board"), "projectile": ("velocity","energy","board"), "incline": ("forces", "motion", "board"), "shadow": ("latitude", "bars"), "altitude": ("trend",),
         "bars": ("trend",), "trend": ("bars",)}


def normalize_animation(raw, beats):
    if not isinstance(raw, dict) or not isinstance(beats, list) or not 2 <= len(beats) <= 4:
        return None
    intent, name = raw.get("intent"), raw.get("component")
    if name is None and isinstance(intent, str) and intent in LIBRARY:
        name = LIBRARY[intent][0]
    if not isinstance(name, str) or name not in BY_NAME or intent not in (None, BY_NAME[name]):
        return None
    p = raw.get("params")
    if not isinstance(p, dict) or set(p) != set(LIBRARY[BY_NAME[name]][1]):
        return None
    links = raw.get("links", [])
    max_links = 3 if name in ("incline","projectile","collision") else 1
    if (not isinstance(links, list) or len(links) > max_links
            or any(not isinstance(x, str) or x not in LINKS.get(name, ()) for x in links)
            or len(set(links)) != len(links)):
        return None
    if name == "collision":
        if not (_short(p["experiment"],16) and _numbers([p["m1"],p["m2"],p["speed"]],.1,50)
                and _numbers(p["times"],0,2) and len(p["times"])==len(beats)
                and p["times"]==sorted(p["times"])):
            return None
        count = len(p["times"])
    elif name == "projectile":
        if not (_short(p["experiment"], 16) and _numbers([p["mass"],p["speed"],p["height"],p["g"]],.1,100)
                and p["g"] <= 25 and _numbers(p["times"],0,50)
                and p["times"] == sorted(p["times"])
                and p["g"]*p["times"][-1]**2 <= 2*p["height"]+1e-7):
            return None
        count = len(p["times"])
    elif name == "incline":
        if not (_numbers(p["degrees"], 0, 65)
                and _numbers([p["mass"], p["g"], p["seconds"]], 0.1, 100)
                and p["g"] <= 25 and p["seconds"] <= 10):
            return None
        count = len(p["degrees"])
    elif name == "shadow":
        if not (_numbers(p["degrees"], 0, 80) and type(p["height"]) in (int,float)
                and 0.1 <= p["height"] <= 100):
            return None
        count = len(p["degrees"])
    elif name == "rain":
        if p["windFrom"] not in ("east", "west"):
            return None
        count = 4
    elif name == "altitude":
        hs = p["heights"]
        if not (_numbers(hs, 0, 9000) and hs[0] == 0 and all(x < y for x,y in zip(hs,hs[1:]))
                and _numbers([p["rate"],p["baseTemp"]], -90, 60) and 0 < p["rate"] <= 1.5):
            return None
        count = len(hs)
    elif name == "latitude":
        if not _numbers(p["degrees"], 0, 90):
            return None
        count = len(p["degrees"])
    else:
        labels = p["labels"]
        if not isinstance(labels, list) or not 2 <= len(labels) <= 4 or not all(_short(v,8) for v in labels):
            return None
        count = len(labels)
        if name in ("bars", "trend"):
            if not (_numbers(p["values"], 0 if name=="bars" else -99999, 99999)
                    and len(p["values"]) == count and _short(p["unit"],4)):
                return None
        elif not (isinstance(p["details"], list) and len(p["details"]) == count
                  and all(_short(v,13) for v in p["details"])):
            return None
    actions = raw.get("actions", [{"beat":i,"target":min(i,count-1)} for i in range(len(beats))])
    if not isinstance(actions, list) or len(actions) != len(beats):
        return None
    targets = []
    for i, action in enumerate(actions):
        if not isinstance(action,dict) or type(action.get("beat")) is not int or action["beat"] != i:
            return None
        target = action.get("target")
        if type(target) is not int or not 0 <= target < count:
            return None
        targets.append(target)
    if name == "projectile" and targets != sorted(targets):
        return None
    if name == "rain":
        speech = "".join(str(b.get("say","")) for b in beats if isinstance(b,dict))
        opposite = "西" if p["windFrom"] == "east" else "东"
        if any(phrase in speech for phrase in (opposite+"坡迎风",opposite+"侧迎风","从"+opposite+"边吹来")):
            return None
    # A fixed incline experiment may use a single angle across all beats.
    fixed = name == 'incline' and len(set(targets)) == 1 and 'motion' in links
    if not fixed and list(dict.fromkeys(targets)) != list(range(count)):
        return None
    if links == ["bars"] and name == "trend" and min(p["values"]) < 0:
        return None
    if name == "collision":
        clean = []
        for i, a in enumerate(actions):
            shot, write = a.get("shot","wide"), a.get("write","setup")
            if shot not in ("wide","follow","impact","pair") or write not in ("setup","ask","law","substitute","solve","verify"):
                return None
            clean.append(dict(beat=i,target=i,shot=shot,write=write))
        return dict(version=1,component=name,params=p,actions=clean,**({"links":links} if links else {}))
    from .teaching_director import attach
    return attach({"version":1,"component":name,"params":p,
            **({"links": links} if links else {}),
            "actions":[{"beat":i,"target":v} for i,v in enumerate(targets)]},raw)
