"""Exact reference values for narrowly recognized school word problems."""
import re
from fractions import Fraction

_NUMBER = r'([0-9]{1,6}(?:\.[0-9]{1,3})?)'
_MEET = re.compile(r'甲乙两(?:车|人)相距'+_NUMBER+r'千米同时相向而行速度分别为'+_NUMBER+
                   r'千米/小时和'+_NUMBER+r'千米/小时(?:几|多少)小时后相遇')
_WORK = re.compile(r'(?:一项工程)?甲单独完成需要'+_NUMBER+r'天乙单独完成需要'+_NUMBER+
                   r'天两人合作(?:几|多少)天完成')
_DILUTE = re.compile(_NUMBER+r'克浓度为'+_NUMBER+r'%的盐水加入'+_NUMBER+r'克水后浓度是多少')


_CHASE = re.compile(r'甲在乙后方'+_NUMBER+r'千米两车同时同向行驶速度分别为'+_NUMBER+
                    r'千米/小时和'+_NUMBER+r'千米/小时(?:几|多少)小时后甲追上乙')


_LEGS = re.compile(r'先以'+_NUMBER+r'千米/小时行驶'+_NUMBER+r'小时再以'+_NUMBER+
                   r'千米/小时行驶'+_NUMBER+r'小时共行驶多少千米')
_TEAM = re.compile(r'甲乙丙单独完成一项工程分别需要'+_NUMBER+r'天、?'+_NUMBER+r'天和'+_NUMBER+
                   r'天三人合作(?:几|多少)天完成')


def parse_rate(text):
    s = re.sub(r'[\s，,。？?]', '', text.replace('％','%'))
    # A comma between two digits could be a thousands separator or decimal separator.
    if re.search(r'[0-9][，,\s]+[0-9]', text):
        return ''
    for pattern in (_MEET, _WORK, _DILUTE, _CHASE, _LEGS, _TEAM):
        match = pattern.fullmatch(s)
        if not match:
            continue
        values = list(map(Fraction, match.groups()))
        if min(values) <= 0:
            return ''
        if pattern is _DILUTE and values[1] > 100:
            return ''
        if pattern is _CHASE and values[1] <= values[2]:
            return ''
        return pattern, values
    return ''


def rate_guidance(text):
    parsed = parse_rate(text)
    if parsed:
        pattern, values = parsed
        if pattern is _LEGS:
            a, b, c, d = values
            note = f'分段行程 {a*b+c*d} 千米。画按路程成比例的两段，逐段核对 {a}×{b} + {c}×{d}。'
        elif pattern is _TEAM:
            rate = sum(1/v for v in values)
            note = f'三人合作 {1/rate} 天。假设效率恒定、互不影响，每天合做 {rate}，用三色条核对总量为一。'
        elif pattern is _CHASE:
            d, a, b = values
            t = d/(a-b)
            note = (f'追及时间 {t} 小时。画两条同向轨迹，每小时缩短 {a-b} 千米。'
                    f'核对路程差 {a*t} - {b*t} = {d} 千米。')
        elif pattern is _MEET:
            d, a, b = values
            t = d/(a+b)
            note = (f'相遇时间 {t} 小时。画两条相向运动的轨迹，速度时间图用两车速率的水平线，'
                    f'每小时缩短 {a+b} 千米。核对两段路程 {a*t} + {b*t} = {d} 千米。'
                    '若误用速度差，让学生比较相向与追及。')
        elif pattern is _WORK:
            a, b = values
            rate = 1/a+1/b
            note = (f'合做时间 {1/rate} 天。假设效率恒定且互不影响，把总量看作1，'
                    f'每天完成 {1/a} + {1/b} = {rate}。用分段条叠加，核对用时短于任一人单独完成。'
                    '若直接相加天数，先问每天完成几分之几。')
        else:
            mass, percent, water = values
            salt = mass*percent/100
            note = (f'稀释后质量分数 {salt*100/(mass+water)}%。用分段条保持盐的质量 {salt} 克不变，'
                    f'总质量变成 {mass+water} 克。若分母只取水的质量，先问溶液中还含有什么。')
        return '内部验算，先请学生预测，引导模式不提前给答案。'+note
    return ''
