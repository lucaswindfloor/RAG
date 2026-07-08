from __future__ import annotations

from typing import Any

from openai import OpenAI

from rag.answer_style import wants_detailed_answer
from rag.config import get_chat_config


def _get_chat_client() -> tuple[OpenAI, str]:
    cfg = get_chat_config()
    client = OpenAI(api_key=cfg["api_key"], base_url=cfg["base_url"])
    return client, cfg["model"]


def _normalize_history(history: list[dict[str, Any]] | None, max_messages: int = 8) -> list[dict[str, str]]:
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


class ChatExecutor:
    def __init__(self, model: str | None = None):
        self.client, default_model = _get_chat_client()
        self.model = model or default_model

    def answer(
        self,
        query: str,
        history: list[dict[str, Any]] | None = None,
        session_summary: str | None = None,
        memory_summary: str | None = None,
    ) -> dict[str, Any]:
        detailed_mode = wants_detailed_answer(query)
        messages: list[dict[str, str]] = [
            {
                "role": "system",
                "content": (
                    "你是一个中文智能助手。优先直接、自然地回答用户问题。"
                    "如果用户在追问上一轮内容，请结合历史对话保持上下文一致。"
                    + (
                        "当前用户希望得到系统、详细、结构化的讲解。"
                        "请用中文分段回答，先给整体概览，再分主题展开，并尽量覆盖关键点。"
                        if detailed_mode
                        else ""
                    )
                ),
            }
        ]
        if session_summary:
            messages.append(
                {
                    "role": "system",
                    "content": f"以下是更早历史对话的摘要，请在回答时参考：\n{session_summary}",
                }
            )
        if memory_summary:
            messages.append(
                {
                    "role": "system",
                    "content": f"以下是当前可用记忆，请在相关时参考，但不要生硬复述：\n{memory_summary}",
                }
            )
        messages.extend(_normalize_history(history))
        messages.append({"role": "user", "content": query})

        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            stream=False,
        )
        content = response.choices[0].message.content or ""
        return {
            "answer": content.strip(),
            "answer_style": "detailed" if detailed_mode else "brief",
            "answer_composition": "model_only",
            "hybrid_used_sources": False,
            "sources": [],
            "retrieved_chunks": [],
            "retrieval_query": query,
            "query_transform": {
                "original_question": query,
                "retrieval_query": query,
                "rewritten": False,
                "used_history": bool(history),
                "history_messages": len(_normalize_history(history)),
                "reason": "chat_mode_no_rag",
            },
        }
