from __future__ import annotations

import json
from typing import Any

from openai import OpenAI

from rag.config import get_chat_config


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
    lines: list[str] = []
    for idx, item in enumerate(history, start=1):
        speaker = "用户" if item["role"] == "user" else "助手"
        lines.append(f"{idx}. {speaker}: {item['content']}")
    return "\n".join(lines)


def transform_query(question: str, history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    original_question = question.strip()
    normalized_history = _normalize_history(history)
    if not normalized_history:
        return {
            "original_question": original_question,
            "retrieval_query": original_question,
            "rewritten": False,
            "used_history": False,
            "history_messages": 0,
            "reason": "no_history",
        }

    prompt = (
        "你是一个 RAG 查询改写助手。你的任务不是回答问题，而是把用户当前追问改写成一个"
        "适合检索的、信息完整的独立问题。\n\n"
        "要求：\n"
        "1. 结合历史对话补全省略、代词和上下文。\n"
        "2. 保留用户原意，不要擅自扩展问题。\n"
        "3. 输出必须是严格 JSON。\n"
        "4. 如果当前问题已经足够完整，就保持原样。\n\n"
        f"历史对话：\n{_history_to_text(normalized_history)}\n\n"
        f"当前问题：\n{original_question}\n\n"
        '输出格式：{"retrieval_query":"...", "reason":"..."}'
    )

    try:
        client, model = _get_chat_client()
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "你是查询改写助手，严格输出 JSON。"},
                {"role": "user", "content": prompt},
            ],
            stream=False,
            temperature=0.1,
        )
        raw = (response.choices[0].message.content or "").strip()
        parsed = json.loads(raw)
        retrieval_query = str(parsed.get("retrieval_query", "")).strip() or original_question
        rewritten = retrieval_query != original_question
        return {
            "original_question": original_question,
            "retrieval_query": retrieval_query,
            "rewritten": rewritten,
            "used_history": True,
            "history_messages": len(normalized_history),
            "reason": str(parsed.get("reason", "history_rewrite")).strip() or "history_rewrite",
        }
    except Exception:
        return {
            "original_question": original_question,
            "retrieval_query": original_question,
            "rewritten": False,
            "used_history": True,
            "history_messages": len(normalized_history),
            "reason": "rewrite_failed_fallback",
        }
