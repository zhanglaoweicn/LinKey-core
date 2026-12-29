"""Symmetric learning prompts only. Never promote these to prerequisite edges."""
from collections import defaultdict

PAIRS = {
    "pilot61-science": [
        (11,12,"融化是固态变液态，结冰是液态水变成固态。先判断起点和终点。"),
        (13,14,"水蒸发时由液态变成气态，水蒸气凝结时由气态变成液态。"),
        (34,35,"声音强弱主要和振幅有关，音调高低主要和振动频率有关。"),
        (42,43,"同路程比时间，时间短的快。同时间比路程，路程长的快。"),
        (48,49,"渗水看水通过得多快，保水看排水后留住多少水。"),
        (61,64,"克描述质量，毫升描述容量。不同材料不能直接把这两个数当成相等。"),
        (91,94,"一天的最高气温是一条天气记录，不能单凭它确定当地气候。","related"),
        (89,90,"跷跷板绕支点转动，旗杆上的定滑轮常用来改变用力方向。","related"),
    ],
    "pilot61-chinese": [
        (3,4,"形近看字形相似，同音看读音相同。选字还要回到词句理解意思。"),
        (12,13,"扩写补充细节，缩写保留句子主干，两者都要保持原意。"),
        (19,20,"比喻突出相似点，拟人赋予事物人的动作或情感。同一句也可能兼用。"),
        (24,25,"中心句可能直接出现在文中，概括段意也可以用自己的话整合信息。"),
        (41,42,"读通知时分别圈出什么时候和在哪里，注意区分集合地点与活动地点。","related"),
        (77,78,"列数字靠具体数量说明特点，作比较靠共同标准突出差异。两者可以并用。"),
        (88,89,"说话人放在整段引语末尾通常用句号，插入同一人的连续话语中通常用逗号。"),
        (93,94,"读之前提出问题，读到新线索时再回头验证自己的猜想。","related"),
    ],
    "pilot61-english": [
        (11,12,"近处单复数用 this 和 these，远处单复数用 that 和 those。"),
        (22,23,"How old 问年龄，How many 问可数事物的数量。"),
        (47,48,"hungry 表示饿，thirsty 表示渴。先判断是需要食物还是饮料。"),
        (54,55,"see 和眼睛有关，hear 和耳朵有关。"),
        (62,67,"What day is it 问星期，What time is it 问具体时刻。"),
        (64,68,"具体星期前常用 on，具体钟点前常用 at。"),
        (77,78,"乘公交车用 by bus，步行用固定表达 on foot。"),
        (98,99,"用 Whose 问物品归属，可以用 Tom’s 等所有格回答。","related"),
    ],
    "math": [
        (3,4,"加减时先看数的方向和大小，乘除时先看符号。两个负数相加与相乘的符号规则不同。"),
        (4,5,"乘方表示相同因数连续相乘。先确定底数，再看指数。","related"),
        (8,11,"先设未知数、找等量关系，再列方程，解出后代回原情境。","related"),
    ],
    "physics": [
        (2,3,"判断运动需要选参照物，比较快慢需要比较路程和时间。"),
        (3,4,"测平均速度用对应的总路程除以总时间，不能随意平均各段速度。","related"),
        (10,11,"熔化和凝固发生在固液之间，汽化和液化发生在液气之间。"),
        (11,12,"区分汽化与升华，先看变为气体之前是液体还是固体。"),
    ],
    "biology": [
        (6,7,"比较细胞时先找共同结构，再核对各自特有的结构。","related"),
        (9,10,"细胞分裂增加细胞数量，分化使细胞的形态、结构和功能出现差异。"),
    ],
    "chemistry": [
        (4,5,"空气是混合物，氧气是其中一种成分。"),
        (7,9,"分子是微观粒子，元素是对质子数相同的一类原子的总称。"),
    ],
}


def build():
    graph = defaultdict(list)
    for prefix, pairs in PAIRS.items():
        width = 2 if prefix.startswith("pilot61-") else 3
        for a,b,reason,*kind in pairs:
            left,right = (f"{prefix}-{n:0{width}d}" for n in (a,b))
            for source,target in ((left,right),(right,left)):
                graph[source].append((target,kind[0] if kind else "contrast",reason))
    return dict(graph)


GRAPH = build()


def connections(card, lookup):
    result=[]
    for target,kind,reason in GRAPH.get(card["id"], ()):
        other=lookup(target)
        if other and other.get("subject")==card.get("subject") and other.get("title"):
            result.append(dict(id=target,name=other["title"],kind=kind,reason=reason))
    return result
