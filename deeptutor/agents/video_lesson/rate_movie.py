"""Build paired visual explanations from validated quantities, without storing the prompt."""
import re
from fractions import Fraction
from deeptutor.services.rate_problems import parse_rate, _MEET, _WORK, _DILUTE, _CHASE, _LEGS, _TEAM

KINDS = {_LEGS: "legs", _TEAM: "team", _MEET: "meeting", _CHASE: "chasing", _WORK: "working", _DILUTE: "dilution"}


def say(v):
    return str(v) if v.denominator == 1 else f"{v.denominator}分之{v.numerator}"


def from_question(text):
    parsed = parse_rate(text)
    if not parsed:
        return None
    pattern, values = parsed
    return build(KINDS[pattern], [str(v) for v in values])


def build(kind, args):
    if (kind not in KINDS.values() or not isinstance(args, list)
            or len(args) != {"working": 2, "legs": 4}.get(kind, 3)
            or not all(isinstance(v, str) and len(v) <= 10 and re.fullmatch('[0-9]+(?:/[0-9]+)?', v) for v in args)):
        return None
    try:
        values = list(map(Fraction, args))
    except (ValueError, ZeroDivisionError, OverflowError):
        return None
    if any(not 0 < v <= 10000 or v.denominator > 1000 for v in values):
        return None
    if kind == "legs":
        a, b, c, d = values
        first, second = a*b, c*d
        title = "分段行程"
        rows = [
            ("分清两段", f"先以每小时{say(a)}千米行驶{say(b)}小时，再以每小时{say(c)}千米行驶{say(d)}小时。",
             "两段的速率和时间要一一对应。怎样才能得到全程的路程？", f"第一段 {a} × {b}",f"第二段 {c} × {d}"),
            ("合并路程", f"第一段走了{say(first)}千米，第二段走了{say(second)}千米。",
             f"把两段路程相加，共行驶{say(first+second)}千米。",f"{first} + {second}",f"共 {first+second} 千米"),
        ]
        q = "应该把哪两个量直接相加得到总路程？"
        options = ["两段速率","两段时间","两段路程"]
        answer = 2
        feedback = ["速率还要乘对应的时间。","相加只能得到总时间。",""]
        explain = f"{first} + {second} = {first+second} 千米。"
        labels = [f"第一段 {first} km",f"第二段 {second} km",f"共 {first+second} 千米"]
    elif kind == "team":
        a,b,c = values
        time = 1/(1/a+1/b+1/c)
        title = "三人合作"
        rows = [
            ("先看各自效率",f"甲乙丙单独完成这项工程，分别需要{say(a)}天、{say(b)}天和{say(c)}天。",
             "假设各自效率不变，互不影响。先把总工作量看成一，再比较每人的贡献。",f"甲每天 {1/a}",f"乙 {1/b} · 丙 {1/c}"),
            ("合起来看总量",f"三人每天合做{say(1/time)}。用一除以合做效率，需要{say(time)}天。",
             "三个人各自完成的份额相加，正好填满整个长条。",f"合效率 {1/time}",f"合作 {time} 天"),
        ]
        q = "怎样求三人的合做效率？"
        options = ["相加每天完成的份额","相加天数","只看最快的人"]
        answer = 0
        feedback = ["","每天完成的份额才是效率。","另外两人也在贡献工作量。"]
        explain = f"每天共完成 {1/time}。"
        labels = [f"甲 {time/a}",f"乙 {time/b}",f"丙 {time/c}"]
    elif kind in ("meeting", "chasing"):
        chase = kind == "chasing"
        d, a, b = values
        if chase and a <= b:
            return None
        rate = a-b if chase else a+b
        time = d/rate
        title = "同向追及" if chase else "相向而行"
        intro = (f"甲在乙后方{say(d)}千米，两车同时同向行驶。" if chase else
                 f"两车相距{say(d)}千米，同时相向行驶。")
        direction = "前车也在向前走" if chase else "两车都在缩短距离"
        op = "−" if chase else "+"
        rows = [
            ("判断方向", intro+f"甲每小时走{say(a)}千米，乙每小时走{say(b)}千米。",
             direction+"。想一想，每小时的距离变化该怎么算？", f"相距 {d} 千米", "看两车的方向"),
            ("用路程验证", f"两车每小时靠近{say(rate)}千米。用初始距离除以这个数，需要{say(time)}小时。",
             f"此时甲走了{say(a*time)}千米，乙走了{say(b*time)}千米。两段路程的"+("差" if chase else "和")+f"正好是{say(d)}千米。",
             f"{d} ÷ {rate} = {time} 小时", f"{a*time} {op} {b*time} = {d}"),
        ]
        q = "求每小时缩短的距离，应怎样算？"
        options = ["两车速率相加","两车速率相减","只看甲的速率"]
        answer = int(chase)
        feedback = ["同向行驶，两车都向前走。","相向而行，两车都在靠近。","乙也在运动。"]
        explain = f"{a} {op} {b} = {rate}（千米/小时）。"
        labels = [f"甲 {a} km/h",f"乙 {b} km/h",f"{time} 小时后"]
    elif kind == "working":
        a, b = values
        if min(a,b) < 1:
            return None
        time = 1/(1/a+1/b)
        title = "两人合作"
        rows = [
            ("统一工作总量", f"甲单独完成需要{say(a)}天，乙需要{say(b)}天。假设每天效率不变，两人互不影响。",
             "把整项工作看成一。两条色带代表各自一天能完成的部分。",f"甲每天完成 {1/a}",f"乙每天完成 {1/b}"),
            ("合并每天的进度",f"两人每天共完成{say(1/time)}，用一除以这个效率，需要{say(time)}天。",
             f"甲完成了总量的{say(time/a)}，乙完成了{say(time/b)}，两部分相加正好是一。", f"用时 {time} 天",f"{time/a} + {time/b} = 1"),
        ]
        q = "求合作效率，应先相加什么？"
        options = ["各自的天数","每天完成的份额","两人的总任务量"]
        answer = 1
        feedback = ["合作时两人同时工作。","","两人共做同一项工程。"]
        explain = f"{1/a} + {1/b} = {1/time}。"
        labels = [f"甲 {time/a}",f"乙 {time/b}",f"共 {time} 天"]
    else:
        m, pct, water = values
        if pct >= 100:
            return None
        salt = m*pct/100
        total = m+water
        result = salt*100/total
        title = "盐水稀释"
        rows = [
            ("找到不变量", f"原有{say(m)}克盐水，盐的质量分数是百分之{say(pct)}。",
             f"盐有{say(salt)}克。现在加入{say(water)}克清水，观察橙色部分。", f"原有 {m} 克",f"加水 {water} 克"),
            ("确定新分母",f"加入清水后，总质量是{say(total)}克，盐仍有{say(salt)}克。",
             f"用盐的质量除以溶液总质量，得到百分之{say(result)}。",f"总质量 {total} 克",f"{salt} ÷ {total} = {result}%"),
        ]
        q = "加水时哪个量不变？"
        options = ["盐水总质量","水的质量","盐的质量"]
        answer = 2
        feedback = ["新增的水也有质量。","水变多了。",""]
        explain = f"只加入水，盐仍为 {salt} 克。"
        labels = [f"盐 {salt} 克",f"水 {total-salt} 克",f"质量分数 {result}%"]
    if any(len(s)>19 for row in rows for s in row[3:]) or any(len(s)>16 for s in labels):
        return None
    feedback[answer] = ""
    check = dict(question=q, options=options, answer=answer, option_feedback=feedback,
                 hint=("先看每个人每天完成多少。" if kind=="team" else rows[0][4]), explain=explain)
    return dict(kind=kind, title=title, rows=rows, check=check, args=args,
                numbers=[float(v) for v in values], labels=labels)


def rate_cue(model, i):
    return dict(topic=model["kind"], index=i, states=list(model["rows"][i][3:]),
                question=model["check"]["question"] if i == 0 else "",
                args=model["args"], numbers=model["numbers"], labels=model["labels"])
