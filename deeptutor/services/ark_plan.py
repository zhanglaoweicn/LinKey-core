"""火山方舟 AgentPlan 套餐错误的友好转译。

套餐（/api/plan/v3、openspeech /api/v3/plan）的搜索/嵌入按次抵扣 AFP，
月度免费额度（豆包搜索 500 次/月等）耗尽后上游返回 429/403 + 额度类
错误码。直接把上游 body 透给家庭用户毫无可操作性——转成一句中文：
发生了什么 + 在控制台哪里看 + 怎么恢复。

识别策略（宁可宽松）：HTTP 状态（429/403）叠加 body 关键词命中即视为
额度/权益问题；纯限流（瞬态 429、无额度关键词）不算——嵌入层会重试。
"""

from __future__ import annotations

import json
import re

# 命中即认定"额度/权益耗尽"的关键词（大小写不敏感，对 error.code 与 message 同时匹配）
_QUOTA_MARKERS = (
    "AFP",
    "额度",
    "配额",
    "quota",
    "exhaust",
    "arrears",
    "欠费",
    "余额不足",
    "balance",
    "monthly limit",
    "usage limit",
    "openaccount",
    "accountarrears",
    "planquota",
    "not activated",
    "resource not granted",
)

_QUOTA_MESSAGE = (
    "火山方舟 AgentPlan 套餐额度已用尽或该能力未开通："
    "本次调用被按次抵扣拒收。可到火山方舟控制台「AgentPlan」页查看用量与余额，"
    "购买加量包或等额度次月刷新后再试；也可以在设置里把这项能力切回普通按量连接。"
)


def _ark_error_text(status: int | None, body: str | bytes | dict | None) -> str:
    """聚合 HTTP 状态 + Ark 错误结构（{"error":{code,message}} / {"header":{code,message}}）的文本。"""
    parts: list[str] = []
    if status is not None:
        parts.append(f"HTTP {status}")
    if isinstance(body, dict):
        body = json.dumps(body, ensure_ascii=False)
    if body:
        text = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
        parts.append(text[:2000])
        for pattern in (r'"code"\s*:\s*"([^"]+)"', r'"code"\s*:\s*(\d+)'):
            match = re.search(pattern, text)
            if match:
                parts.append(match.group(1))
    return " ".join(parts).lower()


def is_quota_error(status: int | None, body: str | bytes | dict | None) -> bool:
    """True 表示额度/权益类错误（值得给兜底文案，不应无限重试）。

    判据是**关键词命中**，不是状态码——429/403 对普通服务商大多是瞬态
    限流/权限问题（嵌入层有自己的重试策略），只有 body 里明确提到额度
    /欠费/资源未授权时才认定是套餐耗尽。"""
    haystack = _ark_error_text(status, body)
    if not haystack:
        return False
    if status == 402:  # Payment Required：欠费语义由状态码直接成立
        return True
    return any(marker.lower() in haystack for marker in _QUOTA_MARKERS)


def friendly_ark_error(status: int | None, body: str | bytes | dict | None) -> str | None:
    """额度/权益类错误 → 用户可操作的中文文案；其余返回 None（按原样处理）。"""
    if not is_quota_error(status, body):
        return None
    return _QUOTA_MESSAGE
