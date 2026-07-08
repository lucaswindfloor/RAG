from __future__ import annotations

import json
import re
from typing import Any

from openai import OpenAI

from rag.config import get_chat_config
from rag.tool_router import detect_tool_plan


GREETING_PATTERNS = (
    r"^(你好|您好|hi|hello|嗨)[!！。,\s]*$",
    r"^(谢谢|多谢|谢了)[!！。,\s]*$",
    r"^(你是谁|介绍一下你自己)[?？!！。\s]*$",
)

GENERAL_CHAT_PATTERNS = (
    r".*(有什么建议|有啥建议|有什么推荐|给我一些建议).*$",
    r".*(怎么学|如何学|学习路线|学习路径|怎么开始|如何开始).*$",
    r".*(你怎么看|你觉得怎么样|你觉得呢|你有什么看法).*$",
    r".*(帮我总结|总结一下|简单说说|说简单一点).*$",
)

FOLLOWUP_HINTS = (
    "那",
    "这个",
    "那个",
    "它",
    "刚才",
    "前面",
    "上面",
    "继续",
    "再说",
    "再解释",
    "再展开",
)

KNOWLEDGE_KEYWORDS = (
    "cursor",
    "markdown",
    "vscode",
    "rag",
    "知识库",
    "文档",
    "模式",
    "免费版",
    "pro",
    "中文",
    "设置",
    "快捷键",
)

CHAT_INTENT_KEYWORDS = (
    "建议",
    "推荐",
    "学习路径",
    "学习路线",
    "怎么学",
    "如何学",
    "怎么开始",
    "如何开始",
    "你怎么看",
    "你觉得",
    "看法",
    "总结一下",
    "说简单一点",
)


def _get_chat_client() -> tuple[OpenAI, str]:
    cfg = get_chat_config()
    client = OpenAI(api_key=cfg["api_key"], base_url=cfg["base_url"])
    return client, cfg["model"]


def _normalize_history(history: list[dict[str, Any]] | None, max_messages: int = 6) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    for item in history or []:
        role = str(item.get("role", "")).strip().lower()
        content = str(item.get("content", "")).strip()
        if role not in {"user", "assistant"} or not content:
            continue
        normalized.append({"role": role, "content": content})
    if len(normalized) > max_messages:
        normalized = normalized[-max_messages:]
    return normalized


def _history_to_text(history: list[dict[str, str]]) -> str:
    if not history:
        return "(无历史对话)"
    return "\n".join(
        f"{idx}. {'用户' if item['role'] == 'user' else '助手'}: {item['content']}"
        for idx, item in enumerate(history, start=1)
    )


def _parse_json(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def route_message(question: str, history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    query = question.strip()
    lowered = query.lower()
    normalized_history = _normalize_history(history)

    for pattern in GREETING_PATTERNS:
        if re.match(pattern, lowered, flags=re.IGNORECASE):
            return {
                "mode": "chat",
                "need_history": False,
                "need_query_transform": False,
                "confidence": 0.99,
                "reason": "命中闲聊/寒暄规则",
                "matched_rule": "greeting",
            }

    tool_plan = detect_tool_plan(query, history=history)
    if tool_plan:
        return {
            "mode": "tool_call",
            "need_history": False,
            "need_query_transform": False,
            "confidence": 0.96,
            "reason": tool_plan["reason"],
            "matched_rule": tool_plan["matched_rule"],
            "tool_plan": {
                "tool_name": tool_plan["tool_name"],
                "args": tool_plan["args"],
            },
        }

    if any(re.match(pattern, query, flags=re.IGNORECASE) for pattern in GENERAL_CHAT_PATTERNS):
        if not any(keyword in lowered for keyword in KNOWLEDGE_KEYWORDS):
            return {
                "mode": "chat",
                "need_history": bool(normalized_history),
                "need_query_transform": False,
                "confidence": 0.9,
                "reason": "命中开放式建议/学习路径规则",
                "matched_rule": "general_chat_intent",
            }

    if any(keyword in query for keyword in CHAT_INTENT_KEYWORDS) and not any(
        keyword in lowered for keyword in KNOWLEDGE_KEYWORDS
    ):
        return {
            "mode": "chat",
            "need_history": bool(normalized_history),
            "need_query_transform": False,
            "confidence": 0.82,
            "reason": "命中通用咨询意图规则",
            "matched_rule": "chat_intent_keyword",
        }

    if any(keyword in lowered for keyword in KNOWLEDGE_KEYWORDS):
        return {
            "mode": "rag_global",
            "need_history": True,
            "need_query_transform": bool(normalized_history),
            "confidence": 0.93,
            "reason": "命中知识主题词规则",
            "matched_rule": "knowledge_keyword",
        }

    if normalized_history and any(hint in query for hint in FOLLOWUP_HINTS):
        return {
            "mode": "rag_global",
            "need_history": True,
            "need_query_transform": True,
            "confidence": 0.88,
            "reason": "命中多轮追问规则",
            "matched_rule": "followup_hint",
        }

    prompt = (
        "你是一个对话路由器。请判断当前用户消息应该走普通聊天(chat)还是知识库检索回答(rag_global)。\n\n"
        "判断原则：\n"
        "1. 闲聊、寒暄、表达风格调整、总结上一轮内容，优先 chat。\n"
        "2. 开放式建议、学习路径、泛化咨询、观点类问题，即使与技术相关，只要不明显依赖本地知识库，也优先 chat。\n"
        "3. 询问文档事实、产品说明、教程步骤、知识点细节，优先 rag_global。\n"
        "4. 多轮追问若明显依赖知识上下文，优先 rag_global。\n"
        "4. 严格输出 JSON，不要多余文字。\n\n"
        f"历史对话：\n{_history_to_text(normalized_history)}\n\n"
        f"当前用户消息：\n{query}\n\n"
        '输出格式：{"mode":"chat|rag_global","need_history":true,"need_query_transform":false,"confidence":0.85,"reason":"..."}'
    )

    try:
        client, model = _get_chat_client()
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "你是对话路由器，严格输出 JSON。"},
                {"role": "user", "content": prompt},
            ],
            stream=False,
            temperature=0.1,
        )
        parsed = _parse_json(response.choices[0].message.content or "")
        mode = str(parsed.get("mode", "chat")).strip()
        if mode not in {"chat", "rag_global"}:
            mode = "chat"
        return {
            "mode": mode,
            "need_history": bool(parsed.get("need_history", True)),
            "need_query_transform": bool(parsed.get("need_query_transform", mode == "rag_global")),
            "confidence": float(parsed.get("confidence", 0.6)),
            "reason": str(parsed.get("reason", "模型路由判断")).strip() or "模型路由判断",
            "matched_rule": "llm_router",
        }
    except Exception:
        fallback_mode = "rag_global" if normalized_history else "chat"
        return {
            "mode": fallback_mode,
            "need_history": bool(normalized_history),
            "need_query_transform": fallback_mode == "rag_global" and bool(normalized_history),
            "confidence": 0.4,
            "reason": "路由模型失败，使用兜底策略",
            "matched_rule": "fallback",
        }
