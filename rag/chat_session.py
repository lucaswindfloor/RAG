from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from rag.config import PROJECT_ROOT


SESSION_DIR = PROJECT_ROOT / "eval" / "conversations"


def normalize_session_id(session_id: str | None) -> str:
    if not session_id:
        return f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:8]}"
    normalized = re.sub(r"[^A-Za-z0-9_-]+", "-", session_id.strip()).strip("-")
    return normalized or f"session_{uuid4().hex[:12]}"


def _normalize_history(history: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    for item in history or []:
        role = str(item.get("role", "")).strip().lower()
        content = str(item.get("content", "")).strip()
        if role not in {"user", "assistant"} or not content:
            continue
        normalized.append({"role": role, "content": content})
    return normalized


def _session_paths(session_id: str) -> tuple[Path, Path]:
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    return (
        SESSION_DIR / f"{session_id}.jsonl",
        SESSION_DIR / f"{session_id}.summary.json",
    )


def _transcript_path(session_id: str) -> Path:
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    return SESSION_DIR / f"{session_id}.transcript.md"


def _count_turns(log_path: Path) -> int:
    if not log_path.exists():
        return 0
    return sum(1 for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip())


def _serialize_retrieved_chunks(chunks: list[dict]) -> list[dict]:
    serialized: list[dict] = []
    for item in chunks:
        metadata = item.get("metadata", {}) or {}
        serialized.append(
            {
                "chunk_id": item.get("chunk_id"),
                "score": item.get("score"),
                "retrieval_path": item.get("retrieval_path", ""),
                "initial_rank": item.get("initial_rank"),
                "reranked_rank": item.get("reranked_rank"),
                "rerank_score": item.get("rerank_score"),
                "rerank_reasons": item.get("rerank_reasons", []),
                "matched_question": item.get("matched_question", ""),
                "is_adjacent": bool(item.get("is_adjacent")),
                "adjacent_offset": item.get("adjacent_offset"),
                "metadata": {
                    "source": metadata.get("source", ""),
                    "title": metadata.get("title", ""),
                    "doc_id": metadata.get("doc_id", ""),
                    "chunk_index": metadata.get("chunk_index"),
                    "chunk_type": metadata.get("chunk_type", ""),
                    "headings": metadata.get("headings", []),
                    "heading_path": metadata.get("heading_path", ""),
                    "source_layer": metadata.get("source_layer", ""),
                    "start_pos": metadata.get("start_pos"),
                    "end_pos": metadata.get("end_pos"),
                    "summary": metadata.get("summary", ""),
                    "quality_flags": metadata.get("quality_flags", {}),
                },
                "preview": str(item.get("text", ""))[:320],
            }
        )
    return serialized


def _load_rows(log_path: Path) -> list[dict]:
    if not log_path.exists():
        return []
    rows: list[dict] = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        rows.append(json.loads(line))
    return rows


def _write_summary(summary_path: Path, session_id: str, rows: list[dict]) -> None:
    total_turns = len(rows)
    rewritten_turns = sum(1 for row in rows if row.get("query_transform", {}).get("rewritten"))
    empty_hit_turns = sum(1 for row in rows if row.get("retrieved_chunk_count", 0) == 0)
    total_retrieved = sum(row.get("retrieved_chunk_count", 0) for row in rows)
    by_mode: dict[str, int] = {}
    by_relevance_guard: dict[str, int] = {}
    by_relevance_decision: dict[str, int] = {}
    by_context_policy: dict[str, int] = {}
    session_summary_turns = 0
    memory_write_turns = 0
    for row in rows:
        mode = str(row.get("mode", "unknown"))
        by_mode[mode] = by_mode.get(mode, 0) + 1
        relevance_guard = str(row.get("relevance_guard", "not_applicable"))
        by_relevance_guard[relevance_guard] = by_relevance_guard.get(relevance_guard, 0) + 1
        relevance_decision = str(row.get("relevance_decision", "not_applicable"))
        by_relevance_decision[relevance_decision] = by_relevance_decision.get(relevance_decision, 0) + 1
        context_plan = row.get("context_plan", {}) or {}
        context_policy = str(context_plan.get("policy", "unknown"))
        by_context_policy[context_policy] = by_context_policy.get(context_policy, 0) + 1
        if context_plan.get("used_session_summary"):
            session_summary_turns += 1
        if (row.get("memory", {}) or {}).get("written"):
            memory_write_turns += 1
    summary = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "session_id": session_id,
        "log_file": str((summary_path.parent / f"{session_id}.jsonl").resolve()),
        "summary_file": str(summary_path.resolve()),
        "transcript_file": str(_transcript_path(session_id).resolve()),
        "total_turns": total_turns,
        "rewritten_turns": rewritten_turns,
        "rewrite_rate": round(rewritten_turns / total_turns, 4) if total_turns else 0.0,
        "empty_hit_turns": empty_hit_turns,
        "avg_retrieved_chunk_count": round(total_retrieved / total_turns, 4) if total_turns else 0.0,
        "by_mode": by_mode,
        "by_relevance_guard": by_relevance_guard,
        "by_relevance_decision": by_relevance_decision,
        "by_context_policy": by_context_policy,
        "session_summary_turns": session_summary_turns,
        "memory_write_turns": memory_write_turns,
        "fallback_turns": sum(1 for row in rows if row.get("fallback", {}).get("triggered")),
        "recent_questions": [row.get("user_question", "") for row in rows[-5:]],
        "recent_retrieval_queries": [row.get("retrieval_query", "") for row in rows[-5:]],
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _format_sources(sources: list[dict[str, Any]]) -> str:
    if not sources:
        return "无"
    lines = []
    for source in sources:
        title = str(source.get("title", "")).strip()
        path = str(source.get("source", "")).strip()
        lines.append(f"- `{title or '未知标题'}`\n  - `{path}`")
    return "\n".join(lines)


def _format_chunks(chunks: list[dict[str, Any]], limit: int = 5) -> str:
    if not chunks:
        return "无"
    lines: list[str] = []
    for idx, item in enumerate(chunks[:limit], start=1):
        metadata = item.get("metadata", {}) or {}
        title = str(metadata.get("title", "")).strip() or "未知标题"
        chunk_type = str(metadata.get("chunk_type", "")).strip() or "unknown"
        score = item.get("score")
        retrieval_path = str(item.get("retrieval_path", "")).strip() or "unknown"
        initial_rank = item.get("initial_rank")
        reranked_rank = item.get("reranked_rank")
        rerank_score = item.get("rerank_score")
        rerank_reasons = item.get("rerank_reasons", []) or []
        preview = str(item.get("preview", "")).strip().replace("\n", " ")
        preview = preview[:220] + ("..." if len(preview) > 220 else "")
        lines.append(
            f"- Chunk {idx}: `{title}` | type=`{chunk_type}` | score=`{score}` | path=`{retrieval_path}`\n"
            f"  - rank: initial=`{initial_rank}` -> reranked=`{reranked_rank}` | rerank_score=`{rerank_score}`\n"
            f"  - rerank_reasons: {'; '.join(str(reason) for reason in rerank_reasons[:4]) or '无'}\n"
            f"  - preview: {preview}"
        )
    return "\n".join(lines)


def _write_transcript(session_id: str, rows: list[dict]) -> Path:
    transcript_path = _transcript_path(session_id)
    lines = [
        f"# 会话转录：{session_id}",
        "",
        f"- 生成时间：`{datetime.now().isoformat(timespec='seconds')}`",
        f"- 总轮次：`{len(rows)}`",
        "",
        "## 会话内容",
        "",
    ]

    for row in rows:
        router = row.get("router", {}) or {}
        query_transform = row.get("query_transform", {}) or {}
        fallback = row.get("fallback", {}) or {}
        context_plan = row.get("context_plan", {}) or {}
        memory = row.get("memory", {}) or {}
        relevance_reason = row.get("relevance_reason", "")
        hybrid_reason = row.get("hybrid_reason", "")
        lines.extend(
            [
                f"### 第 {row.get('turn_id', '?')} 轮",
                "",
                f"- 时间：`{row.get('logged_at', '')}`",
                f"- 模式：`{row.get('mode', 'unknown')}`",
                f"- 回答风格：`{row.get('answer_style', 'brief')}`",
                f"- 回答构成：`{row.get('answer_composition', 'model_only')}`",
                f"- 路由规则：`{router.get('matched_rule', '-')}`",
                f"- 路由原因：{router.get('reason', '-')}",
                f"- 工具名：`{row.get('tool_name', '') or '-'}`",
                f"- 工具成功：`{row.get('tool_success', False)}`",
                f"- 检索问题：`{row.get('retrieval_query', '')}`",
                f"- 是否改写：`{query_transform.get('rewritten', False)}`",
                f"- 判定链路：`{row.get('relevance_guard', 'not_applicable')}`",
                f"- 相关性判定：`{row.get('relevance_decision', 'not_applicable')}`",
                f"- 上下文策略：`{context_plan.get('policy', 'unknown')}`",
                f"- 问题类型：`{context_plan.get('question_type', 'unknown')}`",
                f"- 回退：`{fallback.get('triggered', False)}`",
            ]
        )
        if relevance_reason:
            lines.append(f"- 相关性说明：{relevance_reason}")
        if hybrid_reason:
            lines.append(f"- Hybrid 原因：{hybrid_reason}")
        if fallback.get("triggered"):
            lines.append(f"- 回退原因：{fallback.get('reason', '-')}")
            if fallback.get("probe_reason"):
                lines.append(f"- 检测说明：{fallback.get('probe_reason')}")
        if context_plan:
            lines.append(
                f"- 历史选择：`{context_plan.get('selected_history_ids', [])}` / "
                f"丢弃：`{context_plan.get('dropped_history_ids', [])}`"
            )
            lines.append(
                f"- Chunk 选择：`{context_plan.get('selected_chunk_ids', [])}` / "
                f"丢弃：`{context_plan.get('dropped_chunk_ids', [])}`"
            )
            lines.append(
                f"- 上下文预算：history=`{context_plan.get('history_budget_chars', 0)}` "
                f"| retrieval=`{context_plan.get('retrieval_budget_chars', 0)}`"
            )
            lines.append(
                f"- 候选到最终：candidate_chunks=`{context_plan.get('candidate_chunk_count', 0)}` "
                f"-> final_chunks=`{context_plan.get('selected_chunk_count', 0)}` "
                f"| final_prompt_k=`{context_plan.get('final_prompt_k', 0)}`"
            )
            lines.append(f"- 偏好块类型：`{context_plan.get('preferred_chunk_types', [])}`")
            lines.append(f"- 会话摘要启用：`{context_plan.get('used_session_summary', False)}`")
            if context_plan.get("used_session_summary") and context_plan.get("session_summary"):
                lines.append(f"- 会话摘要：{context_plan.get('session_summary')}")
        if memory:
            lines.append(f"- 记忆召回：{memory.get('recall_summary', '') or '无'}")
            lines.append(f"- 记忆写入：{memory.get('written_summary', '') or '无'}")
        lines.extend(
            [
                "",
                "**用户问题**",
                "",
                row.get("user_question", ""),
                "",
                "**助手回答**",
                "",
                row.get("answer", ""),
                "",
                "**引用来源**",
                "",
                _format_sources(row.get("sources", []) or []),
                "",
                "**召回块预览**",
                "",
                _format_chunks(row.get("retrieved_chunks", []) or []),
                "",
            ]
        )

    transcript_path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
    return transcript_path


def log_chat_turn(
    *,
    session_id: str | None,
    question: str,
    history: list[dict[str, Any]] | None,
    top_k: int,
    result: dict[str, Any],
) -> dict[str, Any]:
    normalized_session_id = normalize_session_id(session_id)
    log_path, summary_path = _session_paths(normalized_session_id)
    turn_id = _count_turns(log_path) + 1
    logged_at = datetime.now().isoformat(timespec="seconds")

    rows = _normalize_history(history)
    record = {
        "session_id": normalized_session_id,
        "turn_id": turn_id,
        "logged_at": logged_at,
        "mode": result.get("mode", "unknown"),
        "router": result.get("router", {}),
        "user_question": question,
        "history": rows,
        "history_message_count": len(rows),
        "top_k": top_k,
        "tool_name": result.get("tool_name", ""),
        "tool_success": bool(result.get("tool_success", False)),
        "retrieval_query": result.get("retrieval_query", question),
        "query_transform": result.get("query_transform", {}),
        "fallback": result.get("fallback", {}),
        "answer": result.get("answer", ""),
        "answer_style": result.get("answer_style", "brief"),
        "answer_composition": result.get("answer_composition", "model_only"),
        "hybrid_used_sources": bool(result.get("hybrid_used_sources", False)),
        "relevance_decision": result.get("relevance_decision", "not_applicable"),
        "relevance_reason": result.get("relevance_reason", ""),
        "relevance_guard": result.get("relevance_guard", "not_applicable"),
        "hybrid_reason": result.get("hybrid_reason", ""),
        "context_plan": result.get("context_plan", {}),
        "memory": result.get("memory", {}),
        "sources": result.get("sources", []),
        "retrieved_chunk_count": len(result.get("retrieved_chunks", [])),
        "retrieved_chunks": _serialize_retrieved_chunks(result.get("retrieved_chunks", [])),
    }

    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    all_rows = _load_rows(log_path)
    _write_summary(summary_path, normalized_session_id, all_rows)
    transcript_path = _write_transcript(normalized_session_id, all_rows)

    return {
        "session_id": normalized_session_id,
        "turn_id": turn_id,
        "logged_at": logged_at,
        "log_file": str(log_path.resolve()),
        "summary_file": str(summary_path.resolve()),
        "transcript_file": str(transcript_path.resolve()),
        "total_turns": len(all_rows),
    }
