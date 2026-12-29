"""Small, closed set of narrated process demonstrations with checked cues."""
import json
import re

TOPICS = {
    "meet": ("数学", "相遇问题", "相距180千米，两车几小时后相遇？", [
        ("两车同时出发", "两辆车相距一百八十千米，同时相向行驶。蓝车每小时行驶六十千米，橙车每小时行驶三十千米。", "一小时后，蓝车走了六十千米，橙车走了三十千米。两车之间还剩九十千米。", "观察运动方向", "每小时靠近90千米"),
        ("从速率图读出路程", "横轴是时间，纵轴是速率。两辆车都做匀速运动，所以图中是两条水平线。", "两小时内，蓝车走了一百二十千米，橙车走了六十千米。相加正好一百八十千米，所以两小时后相遇。", "看两条水平线", "两段路程合起来"),
    ]),
    "work": ("数学", "工程问题", "甲乙合作几天完成这项工程？", [
        ("把工程分成六份", "甲单独完成要六天，乙要三天。假设两人每天的效率不变，合作时互不影响。", "把工程分成六等份。甲一天做一份，乙一天做两份。合起来一天能完成一半。", "总量看作一", "每天完成三份"),
        ("两天刚好填满", "第一天，甲乙已经做完三份，还剩三份。", "第二天再做三份，正好填满六格。两人合作只要两天，比任何一人单独做都快。", "第一天完成一半", "第二天完成全部"),
    ]),
    "dilute": ("数学", "浓度问题", "再加100克水后，盐的质量分数是多少？", [
        ("先找到盐的质量", "有一百克盐水，盐的质量分数是百分之二十。条形图表示质量，不表示液面高度。", "一百克乘百分之二十，盐有二十克，其余八十克是水。加入清水时，盐的质量会变吗？", "总质量一百克", "盐有二十克"),
        ("盐不变，分母改变", "再加入一百克水。注意橙色部分，盐仍然是二十克。", "现在溶液总质量是两百克。二十除以两百，得到百分之十。总质量翻倍，质量分数减半。", "保留原来的盐", "按溶液总质量计算"),
    ]),
    "area": ("数学", "面积单位换算", "2平方米等于多少平方厘米？", [
        ("一行有多少格", "看这个边长一米的正方形。一米等于一百厘米。沿上边排一行，可以放下一百个一平方厘米的小格。", "从上往下也能排一百行。一百乘一百，一平方米就是一万平方厘米。", "每行一百格", "共有一百行"),
        ("两块地砖的面积", "把两块一平方米的地砖并排放好。如果只把二乘一百，就漏掉了另一个方向。", "每块有一万个小格，两块共两万平方厘米。反过来，两万除以一万，正好是两平方米。", "每块一万格", "两块共两万格"),
    ]),
    "alveoli": ("生物", "肺泡与血液的气体交换", "二氧化碳主要向哪边扩散？", [
        ("观察肺泡和毛细血管", "肺泡里面是空气，外面紧贴着毛细血管。注意中间薄薄的两层壁。", "肺泡里的氧分压比流入的血液高，氧气净扩散进入血液。", "找到交换界面", "氧气进入血液"),
        ("二氧化碳走向哪里", "流入的血液中，二氧化碳分压高于肺泡内的二氧化碳分压。", "二氧化碳净扩散进入肺泡，再随呼气排出。两种气体的交换同时进行。", "比较分压", "两种气体同时交换"),
    ]),
    "cycle": ("地理", "海陆间水循环", "落到陆地的水怎样回到海洋？", [
        ("海水怎样到达陆地", "阳光照在海面上。海水蒸发，水蒸气进入大气。", "水汽随气流向陆地输送。湿空气上升冷却，水汽凝结成小水滴，形成云。", "海面蒸发", "输送与凝结"),
        ("降水之后的两条路径", "云中的水滴长大，形成降雨。部分雨水汇入河流，沿地表流回海洋。", "另一部分下渗，补给地下水。地下水也可以流向海洋。图中只画出了部分路径。", "降水与地表径流", "下渗与地下径流"),
    ]),
    "diffusion": ("化学", "溶质的扩散", "分布均匀后，微粒还会运动吗？", [
        ("从一小团到整个容器", "想象把少量可溶性染料加入静水。图中只画染料微粒，忽略水流的影响。", "微粒不停地做无规则运动。整体看，染料从浓度较高处向浓度较低处扩散。", "局部浓度高", "分布逐渐均匀"),
        ("均匀不等于静止", "现在观察虚线两侧。染料微粒分布大致均匀，仍会穿过这条假想的分界线。", "较长时间内，两个方向通过的数量大致相等。没有明显的净扩散，微粒却一直在运动。", "观察双向穿越", "微观运动仍在继续"),
    ]),
    "pore": ("生物", "气孔的开闭", "保卫细胞失水后，气孔会怎样？", [
        ("保卫细胞吸水", "观察叶片表皮，两个肾形保卫细胞围着一个气孔。", "吸水后膨压增大，两侧保卫细胞弯曲，气孔张开。", "气孔较小", "气孔张开"),
        ("保卫细胞失水", "气孔张开时，水蒸气可以通过气孔向外扩散。", "失水后膨压减小，气孔趋于关闭，经过气孔散失的水分减少。", "水蒸气外扩", "蒸腾减弱"),
    ]),
    "salt": ("化学", "蒸发结晶", "继续蒸发，食盐也会变成气体吗？", [
        ("水减少，溶液变浓", "观察未饱和的食盐水。图中两种颜色代表钠离子和氯离子。", "温度保持不变，水分逐渐蒸发，溶液变浓，直到达到饱和。", "未饱和", "达到饱和"),
        ("饱和后继续蒸发", "饱和溶液中仍然有大量溶解的离子。", "继续蒸发，部分离子有序排列成晶体。食盐留在容器中，母液仍然饱和。", "饱和溶液", "晶体析出"),
    ]),
    "river": ("地理", "河流的凹岸与凸岸", "经过较长时间，河弯会向哪侧移动？", [
        ("从上方观察河弯", "沿水流看，河弯外侧叫凹岸，内侧叫凸岸。", "在典型的曲流河段，凹岸附近水流较快，凸岸附近相对较慢。", "分清内外岸", "外快内慢"),
        ("侵蚀和堆积改变河岸", "凹岸受流水侵蚀，凸岸一侧泥沙容易堆积。", "虚线是原来的河岸。外岸后退、内岸淤长，河弯逐渐向外侧迁移。", "凹岸侵蚀", "凸岸堆积"),
    ]),
}
ALIASES = {
    "相遇问题":"meet", "相向而行的相遇问题":"meet", "工程问题":"work", "浓度问题":"dilute", "盐水稀释":"dilute",
    "面积单位换算":"area", "平方米换算成平方厘米":"area", "2平方米等于多少平方厘米":"area",
    "肺泡与血液的气体交换":"alveoli", "肺泡气体交换":"alveoli", "肺泡内的气体交换":"alveoli",
    "海陆间水循环":"cycle", "海陆间循环":"cycle", "水循环":"cycle",
    "溶质的扩散":"diffusion", "溶质扩散":"diffusion", "染料在水中的扩散":"diffusion",
    "气孔的开闭":"pore", "气孔开闭":"pore", "气孔开闭原理":"pore", "保卫细胞与气孔开闭":"pore",
    "蒸发结晶":"salt", "食盐水蒸发结晶":"salt", "食盐的蒸发结晶":"salt",
    "河流的凹岸与凸岸":"river", "凹岸与凸岸":"river", "凹岸侵蚀凸岸堆积":"river", "河弯迁移":"river", "曲流的演变":"river",
}


QUESTIONS = {
    "meet": dict(options=["6小时","2小时","3小时"], answer=1,
        option_feedback=["速度差用于同向追及，看看两车方向。","","别忘了橙车也在靠近。"],
        hint="两车每小时共缩短多少距离？", explain="180 ÷ (60 + 30) = 2（小时）。"),
    "work": dict(options=["2天","9天","3天"], answer=0,
        option_feedback=["","相加的是效率，不能直接相加天数。","乙单独就能三天完成，甲也在帮忙。"],
        hint="六格中每天能填几格？", explain="每天完成一半，两天完成全部。"),
    "dilute": dict(options=["20%","40%","10%"], answer=2,
        option_feedback=["盐的质量没变，溶液总质量变了。","加水后，盐占的比例应当减小。",""],
        hint="用盐的质量除以加水后的溶液总质量。", explain="20 ÷ (100 + 100) = 10%。"),
    "area": dict(options=["200平方厘米","20000平方厘米","10000平方厘米"], answer=1,
        option_feedback=["只换算了一个方向，再数数有几行。","","这是其中一块的面积。"],
        hint="先数一平方米有多少个小格，再看有几块。", explain="每块有100行，每行100格，两块共20000格。"),
    "alveoli": dict(options=["从肺泡进入血液", "从血液进入肺泡", "停留在血液中"], answer=1,
        option_feedback=["这是氧气的主要方向。", "", "血液与肺泡之间存在二氧化碳分压差。"],
        hint="比较流入的血液和肺泡内的二氧化碳分压。", explain="二氧化碳从分压较高的血液净扩散到肺泡。"),
    "cycle": dict(options=["只能经河流回海","全部就地蒸发","地表和地下径流都可能"], answer=2,
        option_feedback=["还要考虑渗入地下的水。","部分雨水会汇入河流或下渗。",""],
        hint="想想落在土壤上的雨水会去哪里。", explain="地表径流和地下径流都可以把水带回海洋。"),
    "diffusion": dict(options=["继续无规则运动","全部停止运动","只向一个方向运动"], answer=0,
        option_feedback=["","均匀描述的是整体分布。","微粒可以向不同方向运动。"],
        hint="分布不再明显变化，是否意味着每个微粒都停住了？", explain="分布均匀时仍有双向运动，长期看没有明显的净扩散。"),
    "pore": dict(options=["开口变大", "开口变小", "开口不变"], answer=1,
                 option_feedback=["开口变大对应吸水后膨压增加。", "", "保卫细胞的形状会随含水量变化。"],
                 hint="回想保卫细胞吸水时的形状。", explain="失水使膨压降低，气孔开度通常减小。"),
    "salt": dict(options=["不会，盐会逐渐析出", "会，盐随水一起汽化", "不会，盐的溶解量一直不变"], answer=0,
                 option_feedback=["", "在这里蒸发的是水，食盐没有随水一起汽化。", "恒温下，水越少，饱和溶液能溶解的盐就越少。"],
                 hint="水量减少后，溶液还能溶解同样多的盐吗？", explain="恒温下继续蒸发饱和食盐水，部分盐会析出。"),
    "river": dict(options=["向凸岸一侧", "岸线不变", "向凹岸一侧"], answer=2,
                  option_feedback=["凸岸一侧水流较慢，容易堆积，不是主要受侵蚀的一侧。", "水流持续侵蚀和堆积，会改变岸线。", ""],
                  hint="想想流速较快的一侧更容易发生什么变化。", explain="在图示条件下，凹岸侵蚀、凸岸堆积使河弯向外侧迁移。"),
}


def make_draft(text):
    from .lesson_writer import parse_spec_draft
    text = re.sub(r"^(?:请)?(?:帮我)?(?:生成|制作|做|讲解)?(?:一份|一节|一个)?(?:关于)?", "", text.strip())
    text = re.sub(r"的?(?:视频课件|教学视频|微课|视频|课件|动画)?[。？！]?$", "", text)
    if text in ("应用题实验室", "科学观察室", "气孔开闭、蒸发结晶和河弯迁移", "科学观察室第二课", "肺泡、海陆间水循环与溶质扩散"):
        second = text in ("科学观察室第二课", "肺泡、海陆间水循环与溶质扩散")
        keys = ("alveoli","cycle","diffusion") if second else ("pore","salt","river")
        if text == "应用题实验室":
            keys = ("meet","work","dilute")
        lessons = [make_draft(TOPICS[k][1]) for k in keys]
        if not all(lessons):
            return None
        draft = lessons[0]
        draft.title = draft.spec["title"] = "科学观察室 · 从现象到原因"
        draft.summary = draft.spec["summary"] = "观察气孔开闭、蒸发结晶和河弯迁移，预测下一步变化。"
        if second:
            draft.title = draft.spec["title"] = "科学观察室 · 物质怎样移动"
            draft.summary = draft.spec["summary"] = "观察肺泡气体交换、海陆间水循环和溶质扩散。"
        if text == "应用题实验室":
            draft.title = draft.spec["title"] = "应用题实验室"
            draft.summary = draft.spec["summary"] = "相向行驶、合作施工和盐水稀释。"
        for next_lesson in lessons[1:]:
            draft.narration.extend(next_lesson.narration)
            for field in ("scenes", "narration"):
                draft.spec[field].extend(next_lesson.spec[field])
        draft.raw = json.dumps(draft.spec, ensure_ascii=False)
        return draft
    key = ALIASES.get(text)
    from .rate_movie import from_question, rate_cue
    model = from_question(text) if not key else None
    if model:
        key, title, rows = model["kind"], model["title"], model["rows"]
        subject = "数学"
    elif key:
        subject, title, _, rows = TOPICS[key]
    else:
        return None
    scenes, narration = [], []
    for i, (heading, a, b, _, _) in enumerate(rows):
        voice = key + str(i)
        narration.append(dict(id=voice, text=a+b))
        scenes.append(dict(voice=voice, heading=heading, frames=150, kicker=subject+" · 过程观察",
                           blocks=[dict(type="card", title=heading, text=a+b)],
                           beats=[dict(say=a, reveal=[0]), dict(say=b, reveal=[])]))
    scenes[0]["checkpoint"] = model["check"] if model else dict(question=TOPICS[key][2], **QUESTIONS[key])
    draft = parse_spec_draft(json.dumps(dict(title=title, summary="观察"+title+"的变化过程。",
                                              scenes=scenes, narration=narration), ensure_ascii=False))
    if not draft.spec or len(draft.spec["scenes"]) != 2:
        return None
    for i, scene in enumerate(draft.spec["scenes"]):
        scene["process"] = rate_cue(model, i) if model else cue(key, i)
        if i == 0:
            scene["beats"][-1]["think"] = 90
    draft.raw = json.dumps(draft.spec, ensure_ascii=False)
    return draft


def cue(key, index):
    _, _, question, rows = TOPICS[key]
    return dict(topic=key, index=index, states=list(rows[index][3:]), question=question if not index else "")


def check_process(scene, narration):
    data = scene.get("process")
    if data is None:
        return True
    if not isinstance(data, dict):
        return False
    k, i = data.get("topic"), data.get("index")
    if not isinstance(k, str) or type(i) is not int or i not in (0,1):
        return False
    if "args" in data:
        from .rate_movie import build, rate_cue
        model = build(k, data["args"])
        if not model or data != rate_cue(model, i):
            return False
        title, a, b, *_ = model["rows"][i]
        return ((i == 1 or scene.get("checkpoint") == model["check"])
                and scene.get("heading") == title and narration == a+b
                and [beat.get("say") for beat in scene.get("beats", [])] == [a,b])
    if k not in TOPICS:
        return False
    title, a, b, *_ = TOPICS[k][3][i]
    if i == 0 and scene.get("checkpoint") != dict(question=TOPICS[k][2], **QUESTIONS[k]):
        return False
    return (data == cue(k, i) and scene.get("heading") == title and narration == a+b
            and [beat.get("say") for beat in scene.get("beats", [])] == [a,b])
