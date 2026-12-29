"""Narrated, beat-synchronised examples for standalone physics topics."""
import json
import re

from deeptutor.services import physics_labs

_SCENES = {
    "lever": [
        ("力矩相等，杠杆平衡", "忽略杆重和摩擦。左侧四牛，力臂三厘米，力矩是十二牛厘米。",
         "右侧也是四牛乘三厘米。两侧力矩相等，杠杆保持水平。"),
        ("右力减半，怎样恢复平衡？", "保持杠杆水平，把右力减到两牛。右力矩只剩一半，松手后左端会下沉。",
         "把右力的作用点移到六厘米处。两牛乘六厘米，力矩又回到了十二牛厘米。"),
    ],
    "pulley": [
        ("定滑轮改变拉力方向", "用理想定滑轮匀速提升二十牛的重物。向下拉三米，重物上升三米。",
         "一段绳子承重，拉力仍是二十牛。拉力做功六十焦耳。"),
        ("动滑轮为什么省力？", "换用理想动滑轮，两段绳共同承重，每段绳的拉力都是十牛。",
         "重物上升三米，两段绳各缩短三米。手要拉六米，做功仍是六十焦耳。"),
    ],
    "circuit": [
        ("串联只有一条通路", "六伏电源串联六欧和三欧的电阻。总电阻九欧，两处电流都是三分之二安。",
         "断开开关，唯一的通路被切断，两处电流都降到零。"),
        ("并联支路可以独立通断", "改成并联，两支路电压都是六伏。电流分别是一安和两安，总电流三安。",
         "断开第二条支路，第一条支路仍然有一安电流。总电流变为一安。"),
    ],
}


def make_draft(question):
    from .lesson_writer import parse_spec_draft
    text = re.sub(r"^(?:请)?(?:帮我)?(?:生成|制作|做)?(?:一个|一份|一节)?(?:关于)?", "", question.strip())
    text = re.sub(r"的?(?:视频课件|教学视频|微课|视频|课件)[。！]?$", "", text)
    if re.fullmatch(r"杠杆(?:平衡)?[、，,]滑轮[、，,和与](?:串并联)?电路(?:实验)?", text):
        lessons = [make_draft(physics_labs.TOPICS[key][0]) for key in _SCENES]
        if not all(lessons):
            return None
        main = lessons[0]
        main.spec["title"] = main.title = "物理实验室 · 改变一个条件"
        main.spec["summary"] = main.summary = "比较力矩、滑轮的拉力与位移，以及串并联电路的通断。"
        for lesson in lessons[1:]:
            main.narration.extend(lesson.narration)
            for field in ("scenes", "narration"):
                main.spec[field].extend(lesson.spec[field])
        main.raw = json.dumps(main.spec, ensure_ascii=False)
        return main
    demo = physics_labs.identify(text)
    if not demo or text in ("动滑轮", "定滑轮", "串联电路", "并联电路"):
        return None
    topic = demo[0]
    title, summary = physics_labs.TOPICS[topic]
    scenes, narration = [], []
    for i, (heading, first, second) in enumerate(_SCENES[topic]):
        key = f"{topic}{i}"
        narration.append(dict(id=key, text=first + second))
        scenes.append(dict(heading=heading, voice=key, frames=210, kicker="物理 · 对照实验",
                           blocks=[dict(type="card", title=heading, text=first + second)],
                           beats=[dict(say=first, reveal=[0]), dict(say=second, reveal=[])]))
    draft = parse_spec_draft(json.dumps(dict(title=title, summary=summary, scenes=scenes,
                                             narration=narration, spec_version=2), ensure_ascii=False))
    if not draft.spec or len(draft.spec["scenes"]) != 2:
        return None
    for i, scene in enumerate(draft.spec["scenes"]):
        scene["physicsDemo"] = topic
        scene["variant"] = i
        if i == 0:
            scene["beats"][-1]["think"] = 90
    return draft
