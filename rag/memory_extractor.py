from __future__ import annotations

import re
from typing import Any

from rag.memory_store import MemoryStore
from rag.memory_types import MemoryEntry


GENERIC_TOPIC_TERMS = {
    "什么",
    "怎么",
    "如何",
    "一下",
    "系统",
    "详细",
    "讲解",
    "继续",
    "开始",
    "当前",
    "问题",
}


def _extract_topic_terms(text: str) -> list[str]:
    parts = re.findall(r"[A-Za-z0-9_+-]{3,}|[\u4e00-\u9fff]{2,}", text.lower())
    seen: list[str] = []
    for part in parts:
        if part in GENERIC_TOPIC_TERMS or part in seen or len(part) > 12:
            continue
        seen.append(part)
    return seen[:3]


def _build_tags(*texts: str, limit: int = 6) -> list[str]:
    seen: list[str] = []
    for text in texts:
        for term in _extract_topic_terms(text):
            if term in seen:
                continue
            seen.append(term)
            if len(seen) >= limit:
                return seen
    return seen


def _extract_task_value(question: str) -> str:
    compact = question.strip().replace("\n", " ")
    for pattern in (
        r"(?:下一步|接下来|后面|现在)(?:我们|你)?(?:就|先|再)?(?:开始)?(?:做)?(?P<task>.+)",
        r"(?:继续|先|再)(?:做)?(?P<task>.+)",
        r"(?:开始做|做)(?P<task>.+)",
    ):
        match = re.search(pattern, compact)
        if match:
            task = str(match.group("task")).strip(" ：:，,。.")
            if task:
                return task[:160]
    compact = re.sub(r"^(那|那么|然后|接着|好的)[，, ]*", "", compact)
    compact = re.sub(r"^(下一步|接下来|后面|现在)(?:我们|你)?(?:就|先|再)?", "", compact)
    compact = compact.strip(" ：:，,。.")
    return compact[:160]


def _looks_like_task_instruction(question: str) -> bool:
    direction_markers = ("下一步", "接下来", "后面", "现在", "继续", "开始", "先", "再")
    action_markers = ("做", "实现", "优化", "修改", "改", "补", "增加", "加上", "接入", "排查", "修复", "重构", "测试")
    lowered = question.lower()
    return any(marker in question for marker in direction_markers) and (
        any(marker in question for marker in action_markers) or any(marker in lowered for marker in ("refactor", "fix", "test"))
    )


def extract_memories(
    *,
    question: str,
    result: dict[str, Any],
    retrieval_query: str | None,
    store: MemoryStore,
    current_turn: int,
) -> list[MemoryEntry]:
    memories: list[MemoryEntry] = []
    lowered = question.lower()
    persistent_markers = ("以后都", "默认", "一直", "长期", "记住", "后面都")
    one_shot_markers = ("这次", "先", "本轮", "这一轮", "当前先")
    wants_persistent = any(marker in question for marker in persistent_markers)
    wants_one_shot = any(marker in question for marker in one_shot_markers)

    if "中文" in question and wants_persistent:
        memories.append(
            store.make_entry(
                memory_type="user_profile",
                key="preferred_language",
                value="中文",
                tags=["language", "preference"],
                source=question[:120],
                write_reason="explicit_persistent_language",
                confidence=0.95,
                scope="global",
                stability="stable",
                instruction_scope="default",
                source_turn=current_turn,
            )
        )
    elif "英文" in question and wants_persistent:
        memories.append(
            store.make_entry(
                memory_type="user_profile",
                key="preferred_language",
                value="英文",
                tags=["language", "preference"],
                source=question[:120],
                write_reason="explicit_persistent_language",
                confidence=0.95,
                scope="global",
                stability="stable",
                instruction_scope="default",
                source_turn=current_turn,
            )
        )

    if "中文" in question and wants_one_shot:
        memories.append(
            store.make_entry(
                memory_type="task_state",
                key="response_language",
                value="中文",
                tags=["language", "current_turn"],
                source=question[:120],
                write_reason="one_shot_language",
                confidence=0.9,
                scope="session",
                stability="ephemeral",
                instruction_scope="current_turn",
                source_turn=current_turn,
                expire_after_turn=current_turn + 1,
            )
        )
    elif "英文" in question and wants_one_shot:
        memories.append(
            store.make_entry(
                memory_type="task_state",
                key="response_language",
                value="英文",
                tags=["language", "current_turn"],
                source=question[:120],
                write_reason="one_shot_language",
                confidence=0.9,
                scope="session",
                stability="ephemeral",
                instruction_scope="current_turn",
                source_turn=current_turn,
                expire_after_turn=current_turn + 1,
            )
        )

    answer_style = str(result.get("answer_style", "")).strip()
    if answer_style in {"brief", "detailed"} and wants_persistent:
        memories.append(
            store.make_entry(
                memory_type="user_profile",
                key="preferred_answer_style",
                value=answer_style,
                tags=["answer_style", "preference"],
                source=question[:120],
                write_reason="explicit_persistent_answer_style",
                confidence=0.8,
                scope="global",
                stability="stable",
                instruction_scope="default",
                source_turn=current_turn,
            )
        )
    elif answer_style in {"brief", "detailed"} and any(keyword in question for keyword in ("详细", "展开", "简短", "简单说", "系统")):
        memories.append(
            store.make_entry(
                memory_type="task_state",
                key="current_answer_style",
                value=answer_style,
                tags=["answer_style", "current_task"],
                source=question[:120],
                write_reason="temporary_answer_style",
                confidence=0.75,
                scope="session",
                stability="ephemeral",
                instruction_scope="current_task" if not wants_one_shot else "current_turn",
                source_turn=current_turn,
                expire_after_turn=current_turn + (1 if wants_one_shot else 2),
            )
        )

    topic_source = retrieval_query or question
    topic_terms = _extract_topic_terms(topic_source)
    if topic_terms:
        memories.append(
            store.make_entry(
                memory_type="session_facts",
                key="active_topic",
                value=" / ".join(topic_terms),
                tags=topic_terms,
                source=topic_source[:160],
                write_reason="topic_tracking",
                confidence=0.7,
                scope="session",
                stability="ephemeral",
                instruction_scope="current_task",
                source_turn=current_turn,
                expire_after_turn=current_turn + 6,
            )
        )

    if _looks_like_task_instruction(question):
        task_value = _extract_task_value(question)
        memories.append(
            store.make_entry(
                memory_type="task_state",
                key="current_task",
                value=task_value[:160],
                tags=_build_tags(task_value, retrieval_query or question),
                source=question[:160],
                write_reason="task_instruction",
                confidence=0.75,
                scope="session",
                stability="ephemeral",
                instruction_scope="current_task",
                source_turn=current_turn,
                expire_after_turn=current_turn + 8,
            )
        )

    if ("先用中文" in lowered or "用中文回答" in question) and wants_persistent:
        memories.append(
            store.make_entry(
                memory_type="user_profile",
                key="response_locale",
                value="zh-CN",
                tags=["locale", "preference"],
                source=question[:120],
                write_reason="explicit_persistent_locale",
                confidence=0.9,
                scope="global",
                stability="stable",
                instruction_scope="default",
                source_turn=current_turn,
            )
        )
    elif ("先用中文" in lowered or "用中文回答" in question) and wants_one_shot:
        memories.append(
            store.make_entry(
                memory_type="task_state",
                key="response_locale",
                value="zh-CN",
                tags=["locale", "current_turn"],
                source=question[:120],
                write_reason="one_shot_locale",
                confidence=0.9,
                scope="session",
                stability="ephemeral",
                instruction_scope="current_turn",
                source_turn=current_turn,
                expire_after_turn=current_turn + 1,
            )
        )

    deduped: list[MemoryEntry] = []
    seen_keys: set[tuple[str, str]] = set()
    for item in memories:
        dedupe_key = (item["memory_type"], item["key"])
        if dedupe_key in seen_keys:
            continue
        seen_keys.add(dedupe_key)
        deduped.append(item)
    return deduped
