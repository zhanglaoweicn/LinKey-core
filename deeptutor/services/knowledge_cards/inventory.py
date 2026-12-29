"""Inventory of local material, not an estimate of curriculum completion."""
from collections import Counter, defaultdict
import json

STAGES = {"primary":"小学","junior":"初中","senior":"高中"}
COMMON = "数学 语文 英语 历史 地理 物理 化学 生物 道德与法治 信息科技 音乐 美术 体育与健康 劳动 综合实践活动"
TARGET = {
    "primary": "数学 科学 语文 英语 道德与法治 信息科技 音乐 美术 体育与健康 劳动 综合实践活动",
    "junior": COMMON+" 科学",
    "senior": COMMON.replace("道德与法治","思想政治").replace("信息科技","信息技术")+" 通用技术",
}
LABEL = dict(math="数学",science="科学",chinese="语文",english="英语",biology="生物",
             geography="地理",chemistry="化学",physics="物理",history="历史",morality="道德与法治",
             politics="思想政治",it="信息科技")


def inventory(cards, points):
    refs = {p["id"]:p for p in points}
    ids = {c["id"] for c in cards}
    groups = defaultdict(list)
    for stage, subjects in TARGET.items():
        for subject in subjects.split():
            groups[stage,subject]
    for c in cards:
        p = refs.get(c["id"], {})
        stage = p.get("stage") or c.get("stage") or "unknown"
        subject = c.get("subject") or "未标注"
        name = LABEL.get(subject,subject)
        if stage=="senior" and subject=="it":
            name="信息技术"
        groups[stage,name].append(c)
    rows=[]
    for (stage,name), group in groups.items():
        n=len(group)
        pilot=sum(c["id"].startswith("pilot61-") for c in group)
        grades=defaultdict(Counter)
        dangling=0
        examples=0
        for c in group:
            grade=c.get("grade") or "待定册别"
            grades[grade][c.get("chapter") or "待定章节"]+=1
            dangling+=sum(isinstance(i,str) and i not in ids for i in c.get("prerequisites") or [])
            examples+=bool(c.get("example_problems"))
        rows.append(dict(stage=stage,stageName=STAGES.get(stage,stage),name=name,count=n,
            status="暂无独立卡" if not n else "仅试学" if n==pilot else "已有卡片",
            pilot=pilot,seed=sum(c.get("review")=="seed" for c in group),
            chapters=sum(len(g) for g in grades.values()),grades=dict(grades),
            examples=examples,dangling=dangling,
            unindexed=sum(c["id"] not in refs for c in group)))
    return dict(rows=rows,total=len(ids),missingCards=len(set(refs)-ids),indexed=len(refs))


def current(cards):
    from .store import _resolve_knowledge_subdir
    root = _resolve_knowledge_subdir("k12")
    if not root or not (root/"index.json").is_file():
        return {"error":"课程索引未就绪"}
    points=json.loads((root/"index.json").read_text("utf8"))["points"]
    return inventory(cards,points)
