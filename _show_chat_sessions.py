"""
Browse chat session logs.

Usage:
    python _show_chat_sessions.py
    python _show_chat_sessions.py --session <session_id_part>
    python _show_chat_sessions.py --search <keyword>
    python _show_chat_sessions.py --stats
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


DEFAULT_CONVERSATION_DIR = Path("eval/conversations")


def discover_session_files(base_dir: Path = DEFAULT_CONVERSATION_DIR) -> list[Path]:
    if not base_dir.exists():
        return []
    return sorted(base_dir.glob("*.jsonl"), key=lambda item: item.stat().st_mtime, reverse=True)


def load_rows(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def summarize_session(rows: list[dict], path: Path) -> dict:
    total_turns = len(rows)
    if not rows:
        return {
            "session_id": path.stem,
            "file_path": str(path),
            "total_turns": 0,
            "chat_turns": 0,
            "rag_turns": 0,
            "rewritten_turns": 0,
            "last_question": "",
            "last_mode": "unknown",
        }

    chat_turns = sum(1 for row in rows if row.get("mode") == "chat")
    rag_turns = sum(1 for row in rows if row.get("mode") == "rag_global")
    rewritten_turns = sum(1 for row in rows if (row.get("query_transform", {}) or {}).get("rewritten"))
    last_row = rows[-1]
    return {
        "session_id": rows[0].get("session_id", path.stem),
        "file_path": str(path),
        "total_turns": total_turns,
        "chat_turns": chat_turns,
        "rag_turns": rag_turns,
        "rewritten_turns": rewritten_turns,
        "last_question": str(last_row.get("user_question", "")),
        "last_mode": str(last_row.get("mode", "unknown")),
    }


def print_turn(row: dict, full: bool = False) -> None:
    mode = row.get("mode", "unknown")
    router = row.get("router", {}) or {}
    query_transform = row.get("query_transform", {}) or {}
    sources = row.get("sources", []) or []
    chunks = row.get("retrieved_chunks", []) or []

    print(f"turn_id:           {row.get('turn_id')}")
    print(f"logged_at:         {row.get('logged_at', '-')}")
    print(f"mode:              {mode}")
    print(f"route_rule:        {router.get('matched_rule', '-')}")
    print(f"route_reason:      {router.get('reason', '-')}")
    print(f"route_confidence:  {router.get('confidence', '-')}")
    print(f"user_question:     {row.get('user_question', '')}")
    print(f"retrieval_query:   {row.get('retrieval_query', '')}")
    print(f"rewritten:         {query_transform.get('rewritten', False)}")
    print(f"history_messages:  {row.get('history_message_count', 0)}")
    print(f"retrieved_chunks:  {row.get('retrieved_chunk_count', 0)}")
    print(f"sources:           {len(sources)}")

    if sources:
        print("source_titles:")
        for source in sources:
            print(f"  - {source.get('title', '')}")

    if full and chunks:
        print("top_chunks:")
        for chunk in chunks[:5]:
            metadata = chunk.get("metadata", {}) or {}
            print(
                f"  - chunk_id={chunk.get('chunk_id')} "
                f"type={metadata.get('chunk_type', '')} "
                f"title={metadata.get('title', '')} "
                f"score={chunk.get('score')}"
            )
            print(f"    preview={chunk.get('preview', '')}")

    answer = str(row.get("answer", "")).strip()
    if answer:
        if full:
            print("answer:")
            print(answer)
        else:
            preview = answer[:220].replace("\n", "\\n")
            print(f"answer_preview:    {preview}...")
    print()


def print_overview(session_files: list[Path]) -> None:
    print("=== Chat Session Overview ===")
    print(f"session_count: {len(session_files)}")
    print()
    for path in session_files[:10]:
        rows = load_rows(path)
        item = summarize_session(rows, path)
        print(
            f"{item['session_id']} | turns={item['total_turns']} | "
            f"chat={item['chat_turns']} | rag={item['rag_turns']} | "
            f"rewritten={item['rewritten_turns']} | last_mode={item['last_mode']}"
        )
        if item["last_question"]:
            print(f"  last_question: {item['last_question']}")
    if len(session_files) > 10:
        print()
        print(f"... and {len(session_files) - 10} more sessions")


def print_stats(session_files: list[Path]) -> None:
    total_turns = 0
    total_chat = 0
    total_rag = 0
    total_rewritten = 0
    for path in session_files:
        rows = load_rows(path)
        total_turns += len(rows)
        total_chat += sum(1 for row in rows if row.get("mode") == "chat")
        total_rag += sum(1 for row in rows if row.get("mode") == "rag_global")
        total_rewritten += sum(1 for row in rows if (row.get("query_transform", {}) or {}).get("rewritten"))

    print("=== Chat Session Stats ===")
    print(f"session_count:    {len(session_files)}")
    print(f"total_turns:      {total_turns}")
    print(f"chat_turns:       {total_chat}")
    print(f"rag_turns:        {total_rag}")
    print(f"rewritten_turns:  {total_rewritten}")


def show_session(session_files: list[Path], keyword: str) -> None:
    target = keyword.lower()
    for path in session_files:
        if target in path.stem.lower():
            rows = load_rows(path)
            summary = summarize_session(rows, path)
            print("=== Session Detail ===")
            print(f"session_id:  {summary['session_id']}")
            print(f"file_path:   {summary['file_path']}")
            print(f"total_turns: {summary['total_turns']}")
            print()
            for row in rows:
                print_turn(row, full=True)
            return
    print(f"No session matched '{keyword}'")


def show_search(session_files: list[Path], keyword: str) -> None:
    target = keyword.lower()
    matched = []
    for path in session_files:
        rows = load_rows(path)
        for row in rows:
            question = str(row.get("user_question", "")).lower()
            retrieval_query = str(row.get("retrieval_query", "")).lower()
            answer = str(row.get("answer", "")).lower()
            if target in question or target in retrieval_query or target in answer:
                matched.append((path, row))

    print(f"=== Search Results: {keyword} ===")
    print(f"matched_turns: {len(matched)}")
    print()
    for path, row in matched[:20]:
        print(f"session: {path.stem}")
        print_turn(row, full=False)


def main() -> None:
    args = sys.argv[1:]
    session_files = discover_session_files()
    if not session_files:
        print("No conversation logs found.")
        print("Use the assistant page to create a few chat sessions first.")
        return

    if not args:
        print_overview(session_files)
        return

    if args == ["--stats"]:
        print_stats(session_files)
        return

    if args[0] == "--session" and len(args) > 1:
        show_session(session_files, args[1])
        return

    if args[0] == "--search" and len(args) > 1:
        show_search(session_files, args[1])
        return

    print(__doc__)


if __name__ == "__main__":
    main()
