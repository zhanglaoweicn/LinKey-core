"""Exact checks for isolated conversions. Leave compound expressions to the solver."""
from fractions import Fraction
import re

_UNITS = {}


def _add(kind, factor, *names):
    for name in names:
        _UNITS[name] = kind, Fraction(factor)


for zh, symbol, scale in [('毫米','mm','0.001'), ('厘米','cm','0.01'), ('分米','dm','0.1'),
                          ('米','m','1'), ('千米','km','1000')]:
    _add('长度', scale, zh, symbol)
    _add('面积', Fraction(scale)**2, '平方'+zh, symbol+'²', symbol+'^2')
    _add('体积', Fraction(scale)**3, '立方'+zh, symbol+'³', symbol+'^3')
_add('体积','0.001','升','L')
_add('体积','0.000001','毫升','mL')
_add('质量',1,'克','g')
_add('质量',1000,'千克','公斤','kg')
_add('质量','0.001','毫克','mg')
_add('时间',1,'秒','s')
_add('时间',60,'分钟','min')
_add('时间',3600,'小时','h')
_add('速度',1,'米/秒','米每秒','m/s')
_add('速度',Fraction(5,18),'千米/小时','千米每小时','公里/小时','km/h')
_add('密度',1,'千克/立方米','kg/m³','kg/m^3')
_add('密度',1000,'克/立方厘米','g/cm³','g/cm^3')

_NUM = r'([0-9]{1,15}(?:\.[0-9]{1,12})?)'
_UNIT = '(' + '|'.join(map(re.escape, _UNITS)) + ')'
_LEFT = _NUM + r'\s*' + _UNIT + r'\s*'
_ASK = re.compile(_LEFT + r'(?:换算成|换算为|等于|是|=|＝)\s*(?:多少|几)?\s*' + _UNIT)
_EQ = re.compile(_LEFT + r'[=＝]\s*' + _LEFT)


def wrong_conversion(text):
    match = _EQ.fullmatch(text.strip(' 。'))
    if not match:
        return False
    a, u, b, v = match.groups()
    k, x = _UNITS[u]
    j, y = _UNITS[v]
    return k == j and u != v and Fraction(a)*x != Fraction(b)*y


def unit_guidance(text):
    text = re.sub(r'^(?:请问|我算得|请把)[，, ]*', '', text.strip()).rstrip(' 。？?')
    text = re.sub(r'[，, ]*对吗$', '', text)
    check = _EQ.fullmatch(text)
    verdict = ''
    if check:
        a, u, b, v = check.groups()
        verdict = '原等式有误。' if wrong_conversion(text) else '原等式成立。'
    else:
        ask = _ASK.fullmatch(text)
        if not ask:
            return ''
        a, u, v = ask.groups()
    kind, x = _UNITS[u]
    other, y = _UNITS[v]
    if kind != other or u == v:
        return ''
    tip = {
        '面积':'用方格逐行展示，长和宽各换算一次。',
        '体积':'用小立方体分层计数，注意1毫升等于1立方厘米。',
        '速度':'分别换算路程和时间，时间因子在分母。',
        '密度':'分别换算质量和体积，体积因子在分母。',
    }.get(kind, '用双刻度对齐同一数量。')
    return (f'{kind}换算内部校验：{verdict}{a}{u} = {Fraction(a)*x/y} {v}，换算因子为{x/y}。'
            + tip + '先让学生预测数值变化，再反向换算验证。引导模式先给提示，不提前公布答案。')
