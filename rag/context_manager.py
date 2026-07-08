from __future__ import annotations

import re
from typing import Any

from rag.answer_style import wants_detailed_answer


GENERIC_QUERY_TERMS = {
    "什么",
    "怎么",
    "如何",
    "哪些",
    "一下",
    "一个",
    "一些",
    "问题",
    "内容",
    "知识",
    "文档",
    "帮助",
    "有关",
    "那个",
    "这个",
    "前面",
    "刚才",
    "继续",
    "可以",
    "系统",
    "详细",
}

QUESTION_TYPE_PATTERNS: list[tuple[str, tuple[str, ...]]] = [
    ("comparison", ("区别", "对比", "差别", "哪个好", "怎么选", "比较", "收费", "价格", "版本")),
    ("tutorial", ("怎么", "如何", "步骤", "教程", "使用", "配置", "安装", "接入", "操作")),
    ("code", ("代码", "命令", "脚本", "配置文件", "示例", "快捷键", "api", "接口", "报错", "调试")),
    ("overview", ("系统", "全面", "详细", "展开", "讲解", "完整", "介绍", "概览")),
]


def _extract_terms(text: str) -> set[str]:
    parts = re.findall(r"[A-Za-z0-9_+-]{3,}|[\u4e00-\u9fff]{2,}", text.lower())
    return {part for part in parts if part not in GENERIC_QUERY_TERMS}


def _count_overlap(terms: set[str], text: str) -> int:
    haystack = text.lower()
    return sum(1 for term in terms if term in haystack)


class ContextManager:
    def prepare(
        self,
        *,
        question: str,
        mode: str,
        history: list[dict[str, Any]] | None = None,
        retrieved_chunks: list[dict[str, Any]] | None = None,
        retrieval_query: str | None = None,
        final_prompt_k: int | None = None,
    ) -> dict[str, Any]:
        answer_style = "detailed" if wants_detailed_answer(question) else "brief"
        policy = self._resolve_policy(mode, answer_style)
        question_type = self._detect_question_type(question, retrieval_query=retrieval_query)
        preferred_chunk_types = self._preferred_chunk_types(question_type)
        normalized_history = self._normalize_history(history)
        history_terms = _extract_terms(question)
        if retrieval_query:
            history_terms |= _extract_terms(retrieval_query)

        max_history_messages = self._max_history_messages(mode, answer_style)
        selected_history_indexes = self._select_history_indexes(
            normalized_history,
            terms=history_terms,
            max_messages=max_history_messages,
        )
        session_summary = self._build_session_summary(
            normalized_history,
            selected_history_indexes=selected_history_indexes,
        )
        selected_history = [normalized_history[idx] for idx in selected_history_indexes]

        selected_chunks, chunk_plan = self._select_chunks(
            mode=mode,
            answer_style=answer_style,
            chunks=retrieved_chunks or [],
            final_prompt_k=final_prompt_k,
            question_type=question_type,
            preferred_chunk_types=preferred_chunk_types,
        )

        selected_history_ids = [idx + 1 for idx in selected_history_indexes]
        all_history_ids = list(range(1, len(normalized_history) + 1))
        dropped_history_ids = [idx for idx in all_history_ids if idx not in selected_history_ids]

        context_plan = {
            "policy": policy,
            "mode": mode,
            "answer_style": answer_style,
            "question_type": question_type,
            "preferred_chunk_types": preferred_chunk_types,
            "used_session_summary": bool(session_summary),
            "session_summary": session_summary,
            "selected_history_ids": selected_history_ids,
            "dropped_history_ids": dropped_history_ids,
            "selected_chunk_ids": chunk_plan["selected_chunk_ids"],
            "dropped_chunk_ids": chunk_plan["dropped_chunk_ids"],
            "selected_chunk_titles": chunk_plan["selected_chunk_titles"],
            "history_budget_chars": sum(len(item.get("content", "")) for item in selected_history),
            "retrieval_budget_chars": sum(len(str(item.get("text", ""))) for item in selected_chunks),
            "summary_budget_chars": len(session_summary),
            "max_history_messages": max_history_messages,
            "max_chunks_for_prompt": chunk_plan["max_chunks_for_prompt"],
            "candidate_chunk_count": len(retrieved_chunks or []),
            "selected_chunk_count": len(selected_chunks),
            "final_prompt_k": final_prompt_k or chunk_plan["max_chunks_for_prompt"],
        }

        return {
            "selected_history": selected_history,
            "selected_chunks": selected_chunks,
            "context_plan": context_plan,
        }

    @staticmethod
    def _normalize_history(history: list[dict[str, Any]] | None) -> list[dict[str, str]]:
        normalized: list[dict[str, str]] = []
        for item in history or []:
            role = str(item.get("role", "")).strip().lower()
            content = str(item.get("content", "")).strip()
            if role not in {"user", "assistant"} or not content:
                continue
            normalized.append({"role": role, "content": content})
        return normalized

    @staticmethod
    def _resolve_policy(mode: str, answer_style: str) -> str:
        if mode == "chat":
            return "chat_detailed" if answer_style == "detailed" else "chat_default"
        if mode == "hybrid":
            return "hybrid_detailed" if answer_style == "detailed" else "hybrid_default"
        return "rag_detailed" if answer_style == "detailed" else "rag_default"

    @staticmethod
    def _detect_question_type(question: str, retrieval_query: str | None = None) -> str:
        probe = f"{question}\n{retrieval_query or ''}".lower()
        for question_type, keywords in QUESTION_TYPE_PATTERNS:
            if any(keyword in probe for keyword in keywords):
                return question_type
        return "factual"

    @staticmethod
    def _preferred_chunk_types(question_type: str) -> list[str]:
        if question_type == "comparison":
            return ["table", "text"]
        if question_type == "code":
            return ["code", "text", "table"]
        if question_type in {"tutorial", "overview"}:
            return ["text", "table", "code"]
        return ["text", "table", "code"]

    @staticmethod
    def _max_history_messages(mode: str, answer_style: str) -> int:
        base = {
            "chat": 6,
            "hybrid": 5,
            "rag_global": 4,
        }.get(mode, 4)
        if answer_style == "detailed":
            base += 2
        return base

    def _select_history_indexes(
        self,
        history: list[dict[str, str]],
        *,
        terms: set[str],
        max_messages: int,
    ) -> list[int]:
        if not history or max_messages <= 0:
            return []

        total = len(history)
        forced_indexes: set[int] = {total - 1}
        if total >= 2:
            forced_indexes.add(total - 2)

        overlap_by_idx = [
            _count_overlap(terms, item.get("content", "")) if terms else 0
            for item in history
        ]
        latest_match_idx = max((idx for idx, overlap in enumerate(overlap_by_idx) if overlap > 0), default=-1)
        scored: list[tuple[float, int]] = []
        for idx, item in enumerate(history):
            overlap = overlap_by_idx[idx]
            recency_bonus = (idx + 1) / max(total, 1)
            role_bonus = 0.35 if item.get("role") == "assistant" else 0.0
            recent_tail_bonus = 0.8 if idx >= total - 2 else 0.0
            topic_switch_penalty = 0.0
            if latest_match_idx >= 0 and idx < latest_match_idx - 1 and overlap == 0:
                topic_switch_penalty = 1.2
            score = (overlap * 3.0) + recency_bonus + role_bonus + recent_tail_bonus - topic_switch_penalty
            scored.append((score, idx))

        selected = set(forced_indexes)
        for _, idx in sorted(scored, key=lambda pair: (pair[0], pair[1]), reverse=True):
            if len(selected) >= max_messages:
                break
            selected.add(idx)

        return sorted(selected)

    @staticmethod
    def _build_session_summary(
        history: list[dict[str, str]],
        *,
        selected_history_indexes: list[int],
        trigger_turns: int = 8,
        max_chars: int = 420,
    ) -> str:
        if len(history) <= trigger_turns:
            return ""

        selected_set = set(selected_history_indexes)
        dropped = [item for idx, item in enumerate(history) if idx not in selected_set]
        if len(dropped) < 2:
            return ""

        lines: list[str] = []
        for item in dropped[-6:]:
            role = "用户" if item.get("role") == "user" else "助手"
            content = str(item.get("content", "")).strip().replace("\n", " ")
            if not content:
                continue
            compact = content[:80] + ("..." if len(content) > 80 else "")
            lines.append(f"{role}：{compact}")
            candidate = "；".join(lines)
            if len(candidate) > max_chars:
                lines.pop()
                break
        if not lines:
            return ""
        return "前文摘要：" + "；".join(lines)

    @staticmethod
    def _chunk_sort_key(
        chunk: dict[str, Any],
        *,
        preferred_chunk_types: list[str],
    ) -> tuple[int, int, int, float]:
        metadata = chunk.get("metadata", {}) or {}
        chunk_type = str(metadata.get("chunk_type", "")).strip().lower() or "text"
        is_adjacent = 1 if chunk.get("is_adjacent") else 0
        try:
            chunk_type_priority = preferred_chunk_types.index(chunk_type)
        except ValueError:
            chunk_type_priority = len(preferred_chunk_types) + 1
        rank = chunk.get("reranked_rank")
        if rank is None:
            rank = chunk.get("initial_rank")
        if rank is None:
            rank = 9999
        score = float(chunk.get("rerank_score") or chunk.get("score") or 0.0)
        return (is_adjacent, chunk_type_priority, int(rank), -score)

    def _select_chunks(
        self,
        *,
        mode: str,
        answer_style: str,
        chunks: list[dict[str, Any]],
        final_prompt_k: int | None = None,
        question_type: str,
        preferred_chunk_types: list[str],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        if mode == "chat" or not chunks:
            return [], {
                "selected_chunk_ids": [],
                "dropped_chunk_ids": [str(item.get("chunk_id", "")) for item in chunks if item.get("chunk_id")],
                "selected_chunk_titles": [],
                "max_chunks_for_prompt": 0,
            }

        max_chunks = self._resolve_final_prompt_k(
            mode=mode,
            answer_style=answer_style,
            question_type=question_type,
            requested_final_prompt_k=final_prompt_k,
        )
        adjacent_limit = 2 if answer_style == "detailed" else 1

        ordered = sorted(
            chunks,
            key=lambda item: self._chunk_sort_key(
                item,
                preferred_chunk_types=preferred_chunk_types,
            ),
        )
        selected: list[dict[str, Any]] = []
        adjacent_count = 0

        for item in ordered:
            if len(selected) >= max_chunks:
                break
            if item.get("is_adjacent"):
                if adjacent_count >= adjacent_limit:
                    continue
                adjacent_count += 1
            selected.append(item)

        selected_ids = [str(item.get("chunk_id", "")) for item in selected if item.get("chunk_id")]
        selected_id_set = set(selected_ids)
        return selected, {
            "selected_chunk_ids": [chunk_id for chunk_id in selected_ids if chunk_id],
            "dropped_chunk_ids": [
                str(item.get("chunk_id", ""))
                for item in ordered
                if item.get("chunk_id") and str(item.get("chunk_id", "")) not in selected_id_set
            ],
            "selected_chunk_titles": [
                str((item.get("metadata", {}) or {}).get("title", "")).strip()
                for item in selected
                if str((item.get("metadata", {}) or {}).get("title", "")).strip()
            ],
            "max_chunks_for_prompt": max_chunks,
        }

    @staticmethod
    def _resolve_final_prompt_k(
        *,
        mode: str,
        answer_style: str,
        question_type: str,
        requested_final_prompt_k: int | None,
    ) -> int:
        base = {
            "hybrid": 4 if answer_style == "detailed" else 3,
            "rag_global": 5 if answer_style == "detailed" else 4,
        }.get(mode, 4)
        target = requested_final_prompt_k or base

        if question_type == "comparison":
            target = max(target, 4)
        elif question_type == "tutorial":
            target = max(target, 5 if answer_style == "detailed" else 4)
        elif question_type == "code":
            target = max(target, 4)
        elif question_type == "overview":
            target = max(target, 5 if answer_style == "detailed" else 4)
        elif question_type == "factual":
            target = min(target, 4 if answer_style == "detailed" else 3)

        return max(1, target)
