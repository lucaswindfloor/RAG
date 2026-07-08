from __future__ import annotations

import re
from typing import Any


WEATHER_HINTS = ("天气", "温度", "下雨", "降雨", "气温", "weather", "穿什么")
SEARCH_HINTS = ("search:", "联网搜索", "搜一下", "帮我搜", "查一下最新", "搜索一下", "查新闻")
CALCULATOR_HINTS = ("calc:", "calculate:", "计算:", "帮我算", "算一下", "计算一下")
SEARCH_PREFIXES = ("search:",)
WEATHER_PREFIXES = ("weather:",)
CALCULATOR_PREFIXES = ("calc:", "calculate:", "计算:")
OPEN_ENDED_GUARDS = ("建议", "推荐", "怎么看", "你觉得", "适合吗", "值得吗", "学习路线", "怎么学", "如何学")

CITY_STOP_WORDS = {
    "今天",
    "现在",
    "目前",
    "明天",
    "后天",
    "最近",
    "外面",
    "天气",
}


def looks_like_expression(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    if len(stripped) > 80:
        return False
    if re.fullmatch(r"[\d\s\.\+\-\*\/%\(\),a-zA-Z_]+", stripped) is None:
        return False
    has_digit = any(char.isdigit() for char in stripped)
    has_operator = any(char in stripped for char in "+-*/%")
    return has_digit and has_operator


def _extract_expression(question: str) -> str | None:
    stripped = question.strip()
    lowered = stripped.lower()
    for prefix in CALCULATOR_PREFIXES:
        if lowered.startswith(prefix):
            value = stripped.split(":", 1)[1].strip()
            return value or None

    patterns = (
        r"(?:帮我算(?:一下)?|计算(?:一下)?|求值)\s*(?P<expr>.+)",
        r"(?P<expr>[\d\.\+\-\*\/%\(\)\s,a-zA-Z_]{3,})(?:等于多少|等于几|是多少)?$",
    )
    for pattern in patterns:
        match = re.search(pattern, stripped)
        if not match:
            continue
        expr = str(match.group("expr")).strip(" ：:，,。.")
        if expr and looks_like_expression(expr):
            return expr
    return stripped if looks_like_expression(stripped) else None


def _extract_city(question: str) -> str | None:
    stripped = question.strip()
    lowered = stripped.lower()
    if lowered.startswith(WEATHER_PREFIXES):
        city = stripped.split(":", 1)[1].strip()
        return city or None

    patterns = (
        r"(?P<city>[A-Za-z\u4e00-\u9fff]{2,}(?:市|区|县|州|镇|乡)?)天气(?:怎么样|如何|咋样|怎样|呢)?",
        r"(?P<city>[A-Za-z\u4e00-\u9fff]{2,}(?:市|区|县|州|镇|乡)?)温度",
        r"(?P<city>[A-Za-z\u4e00-\u9fff]{2,}(?:市|区|县|州|镇|乡)?)现在(?:几度|多少度|热不热|冷不冷)",
        r"(?P<city>[A-Za-z\u4e00-\u9fff]{2,}(?:市|区|县|州|镇|乡)?)(?:会下雨吗|下雨吗)",
        r"(?P<city>[A-Za-z\u4e00-\u9fff]{2,}(?:市|区|县|州|镇|乡)?)现在要穿什么",
        r"去(?P<city>[A-Za-z\u4e00-\u9fff]{2,}(?:市|区|县|州|镇|乡)?)",
    )
    for pattern in patterns:
        match = re.search(pattern, stripped)
        if match:
            city = str(match.group("city")).strip()
            if city and city not in CITY_STOP_WORDS:
                return city

    matches = re.findall(r"([A-Za-z\u4e00-\u9fff]{2,}(?:市|区|县|州|镇|乡)?)", stripped)
    for match in matches:
        candidate = match.strip()
        if candidate in CITY_STOP_WORDS:
            continue
        if candidate.endswith("天气"):
            candidate = candidate[:-2]
        candidate = re.sub(r"(怎么样|如何|咋样|怎样|呢)$", "", candidate).strip()
        if candidate and candidate not in CITY_STOP_WORDS:
            return candidate
    return None


def _extract_search_query(question: str) -> str | None:
    stripped = question.strip()
    lowered = stripped.lower()
    if lowered.startswith(SEARCH_PREFIXES):
        query = stripped.split(":", 1)[1].strip()
        return query or None

    patterns = (
        r"(?:联网搜索|搜索一下|帮我搜索|帮我搜一下|帮我搜|搜一下|查一下最新|查新闻|搜索)\s*(?P<query>.+)",
        r"(?P<query>.+?)的?(?:最新动态|最新消息|相关新闻|新闻)$",
    )
    for pattern in patterns:
        match = re.search(pattern, stripped)
        if match:
            query = str(match.group("query")).strip(" ：:，,。.")
            return query or None
    return None


def _should_avoid_search(question: str) -> bool:
    stripped = question.strip()
    lowered = stripped.lower()
    if lowered.startswith(SEARCH_PREFIXES):
        return False
    return any(token in stripped or token in lowered for token in OPEN_ENDED_GUARDS)


def detect_tool_plan(question: str, history: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    del history
    stripped = question.strip()
    lowered = stripped.lower()

    expression = _extract_expression(stripped)
    if any(lowered.startswith(prefix) for prefix in CALCULATOR_PREFIXES) or (
        expression and any(hint in stripped for hint in CALCULATOR_HINTS)
    ) or looks_like_expression(stripped):
        return {
            "tool_name": "calculator",
            "args": {"expression": expression or stripped},
            "reason": "命中计算工具规则",
            "matched_rule": "tool_calculator",
        }

    if lowered.startswith(WEATHER_PREFIXES) or any(hint in stripped or hint in lowered for hint in WEATHER_HINTS):
        city = _extract_city(stripped)
        if city:
            return {
                "tool_name": "weather",
                "args": {"city": city},
                "reason": "命中天气工具规则",
                "matched_rule": "tool_weather",
            }

    if not _should_avoid_search(stripped) and (
        lowered.startswith(SEARCH_PREFIXES) or any(hint in stripped or hint in lowered for hint in SEARCH_HINTS)
    ):
        query = _extract_search_query(stripped)
        if query:
            return {
                "tool_name": "search",
                "args": {"query": query},
                "reason": "命中联网搜索工具规则",
                "matched_rule": "tool_search",
            }

    return None
