"""
Evaluate chat session routing and multi-turn retrieval behavior.

Usage:
    python _eval_chat_sessions.py
    python _eval_chat_sessions.py --path eval/conversations
    python _eval_chat_sessions.py --path eval/conversations/session_xxx.jsonl
    python _eval_chat_sessions.py --json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


DEFAULT_CONVERSATION_DIR = Path("eval/conversations")


def load_rows_from_file(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def discover_session_files(path: Path) -> list[Path]:
    if path.is_file():
        if path.suffix != ".jsonl":
            raise ValueError(f"Only .jsonl session logs are supported: {path}")
        return [path]

    if not path.exists():
        return []

    return sorted(
        [
            file_path
            for file_path in path.glob("*.jsonl")
            if not file_path.name.endswith(".summary.jsonl")
        ],
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )


def ratio(count: int, total: int) -> float:
    return round((count / total) * 100, 2) if total else 0.0


def summarize_session(rows: list[dict], session_file: Path) -> dict:
    total_turns = len(rows)
    rewritten_turns = 0
    history_turns = 0
    sourceful_turns = 0
    empty_hit_turns = 0
    total_retrieved_chunks = 0
    total_sources = 0
    rag_turns = 0
    chat_turns = 0
    rag_rewritten_turns = 0
    by_mode: dict[str, int] = {}
    by_rule: dict[str, int] = {}
    recent_questions: list[str] = []
    recent_retrieval_queries: list[str] = []

    for row in rows:
        mode = str(row.get("mode", "unknown"))
        router = row.get("router", {}) or {}
        rule = str(router.get("matched_rule", "unknown"))
        rewritten = bool((row.get("query_transform", {}) or {}).get("rewritten"))
        retrieved_count = int(row.get("retrieved_chunk_count", 0) or 0)
        source_count = len(row.get("sources", []) or [])
        has_history = int(row.get("history_message_count", 0) or 0) > 0

        by_mode[mode] = by_mode.get(mode, 0) + 1
        by_rule[rule] = by_rule.get(rule, 0) + 1

        if mode == "rag_global":
            rag_turns += 1
            if rewritten:
                rag_rewritten_turns += 1
        elif mode == "chat":
            chat_turns += 1

        if rewritten:
            rewritten_turns += 1
        if has_history:
            history_turns += 1
        if source_count > 0:
            sourceful_turns += 1
        if retrieved_count == 0:
            empty_hit_turns += 1

        total_retrieved_chunks += retrieved_count
        total_sources += source_count
        recent_questions.append(str(row.get("user_question", "")))
        recent_retrieval_queries.append(str(row.get("retrieval_query", "")))

    return {
        "session_id": rows[0].get("session_id", session_file.stem) if rows else session_file.stem,
        "session_file": str(session_file),
        "total_turns": total_turns,
        "chat_turns": chat_turns,
        "rag_turns": rag_turns,
        "history_turns": history_turns,
        "rewritten_turns": rewritten_turns,
        "rag_rewritten_turns": rag_rewritten_turns,
        "sourceful_turns": sourceful_turns,
        "empty_hit_turns": empty_hit_turns,
        "avg_retrieved_chunk_count": round(total_retrieved_chunks / total_turns, 2) if total_turns else 0.0,
        "avg_source_count": round(total_sources / total_turns, 2) if total_turns else 0.0,
        "rewrite_rate_pct": ratio(rewritten_turns, total_turns),
        "rag_rewrite_rate_pct": ratio(rag_rewritten_turns, rag_turns),
        "empty_hit_rate_pct": ratio(empty_hit_turns, total_turns),
        "sourceful_rate_pct": ratio(sourceful_turns, total_turns),
        "by_mode": by_mode,
        "by_rule": by_rule,
        "recent_questions": recent_questions[-5:],
        "recent_retrieval_queries": recent_retrieval_queries[-5:],
    }


def summarize_all(session_summaries: list[dict]) -> dict:
    total_sessions = len(session_summaries)
    total_turns = sum(item["total_turns"] for item in session_summaries)
    total_chat_turns = sum(item["chat_turns"] for item in session_summaries)
    total_rag_turns = sum(item["rag_turns"] for item in session_summaries)
    total_history_turns = sum(item["history_turns"] for item in session_summaries)
    total_rewritten = sum(item["rewritten_turns"] for item in session_summaries)
    total_rag_rewritten = sum(item["rag_rewritten_turns"] for item in session_summaries)
    total_sourceful = sum(item["sourceful_turns"] for item in session_summaries)
    total_empty_hits = sum(item["empty_hit_turns"] for item in session_summaries)
    weighted_retrieved = sum(item["avg_retrieved_chunk_count"] * item["total_turns"] for item in session_summaries)
    weighted_sources = sum(item["avg_source_count"] * item["total_turns"] for item in session_summaries)
    by_mode: dict[str, int] = {}
    by_rule: dict[str, int] = {}

    for item in session_summaries:
        for key, value in item["by_mode"].items():
            by_mode[key] = by_mode.get(key, 0) + value
        for key, value in item["by_rule"].items():
            by_rule[key] = by_rule.get(key, 0) + value

    return {
        "total_sessions": total_sessions,
        "total_turns": total_turns,
        "chat_turns": total_chat_turns,
        "rag_turns": total_rag_turns,
        "history_turns": total_history_turns,
        "rewritten_turns": total_rewritten,
        "rag_rewritten_turns": total_rag_rewritten,
        "sourceful_turns": total_sourceful,
        "empty_hit_turns": total_empty_hits,
        "rewrite_rate_pct": ratio(total_rewritten, total_turns),
        "rag_rewrite_rate_pct": ratio(total_rag_rewritten, total_rag_turns),
        "sourceful_rate_pct": ratio(total_sourceful, total_turns),
        "empty_hit_rate_pct": ratio(total_empty_hits, total_turns),
        "avg_retrieved_chunk_count": round(weighted_retrieved / total_turns, 2) if total_turns else 0.0,
        "avg_source_count": round(weighted_sources / total_turns, 2) if total_turns else 0.0,
        "by_mode": by_mode,
        "by_rule": by_rule,
    }


def print_summary(summary: dict, session_summaries: list[dict], target_path: Path) -> None:
    print("=== Chat Session Evaluation ===")
    print(f"path:                 {target_path}")
    print(f"total_sessions:       {summary['total_sessions']}")
    print(f"total_turns:          {summary['total_turns']}")
    print(f"chat_turns:           {summary['chat_turns']}")
    print(f"rag_turns:            {summary['rag_turns']}")
    print(f"history_turns:        {summary['history_turns']}")
    print(f"rewritten_turns:      {summary['rewritten_turns']}  ({summary['rewrite_rate_pct']:.2f}%)")
    print(f"rag_rewritten_turns:  {summary['rag_rewritten_turns']}  ({summary['rag_rewrite_rate_pct']:.2f}%)")
    print(f"sourceful_turns:      {summary['sourceful_turns']}  ({summary['sourceful_rate_pct']:.2f}%)")
    print(f"empty_hit_turns:      {summary['empty_hit_turns']}  ({summary['empty_hit_rate_pct']:.2f}%)")
    print(f"avg_retrieved_chunks: {summary['avg_retrieved_chunk_count']}")
    print(f"avg_sources:          {summary['avg_source_count']}")
    print()
    print("By mode:")
    for key, value in sorted(summary["by_mode"].items()):
        print(f"  {key}: {value}")
    print()
    print("By route rule:")
    for key, value in sorted(summary["by_rule"].items()):
        print(f"  {key}: {value}")
    print()
    print("Recent sessions:")
    for item in session_summaries[:5]:
        print(
            f"  {item['session_id']}: turns={item['total_turns']}, "
            f"chat={item['chat_turns']}, rag={item['rag_turns']}, "
            f"rewrite={item['rewrite_rate_pct']:.2f}%, empty_hit={item['empty_hit_rate_pct']:.2f}%"
        )


def resolve_path(args: list[str]) -> Path:
    if "--path" in args:
        idx = args.index("--path")
        if idx + 1 >= len(args):
            raise ValueError("Missing value after --path")
        return Path(args[idx + 1])
    return DEFAULT_CONVERSATION_DIR


def main() -> None:
    args = sys.argv[1:]
    json_mode = "--json" in args

    try:
        target_path = resolve_path(args)
    except ValueError as exc:
        print(f"error: {exc}")
        sys.exit(1)

    session_files = discover_session_files(target_path)
    if not session_files:
        print("No conversation logs found.")
        print("Use the assistant page to create a few chat sessions first.")
        return

    session_summaries = [summarize_session(load_rows_from_file(path), path) for path in session_files]
    summary = summarize_all(session_summaries)

    if json_mode:
        print(
            json.dumps(
                {
                    "target_path": str(target_path),
                    "summary": summary,
                    "sessions": session_summaries,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    print_summary(summary, session_summaries, target_path)


if __name__ == "__main__":
    main()
