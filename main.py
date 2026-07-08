import argparse
import json
from pathlib import Path

from rag.config import DEFAULT_DATA_DIR, DEFAULT_EVAL_FILE, get_top_k
from rag.eval_runner import run_eval_set
from rag.ingest import ingest_directory
from rag.query import ask_question


def run_ingest(args: argparse.Namespace) -> None:
    # Allow CLI override of strategy
    if args.strategy:
        import os
        os.environ["CHUNK_STRATEGY"] = args.strategy
    summary = ingest_directory(args.data_dir, sync_delete=args.sync_delete)
    print(
        "ingest_summary="
        + json.dumps(summary, ensure_ascii=False)
    )


def run_ask(args: argparse.Namespace) -> None:
    result = ask_question(args.question, top_k=args.top_k)
    hits = result["retrieved_chunks"]
    print(f"=== Mode ===\n{result.get('mode', 'unknown')}")

    if result.get("mode") == "tool_call":
        tool_result = result.get("tool_result", {}) or {}
        print("=== Tool ===")
        print(f"name: {result.get('tool_name', tool_result.get('tool_name', ''))}")
        print(f"success: {tool_result.get('success', False)}")
        print("=== Answer ===")
        print(result["answer"])
        return

    if not hits:
        print("未检索到任何上下文。")
        if result.get("answer"):
            print("=== Answer ===")
            print(result["answer"])
        return

    print("=== Retrieved Chunks ===")
    for idx, hit in enumerate(hits, start=1):
        metadata = hit.get("metadata", {})
        score = hit.get("score")
        chunk_type = metadata.get("chunk_type", "text")
        print(
            f"[{idx}] score={score if score is not None else 'n/a'} "
            f"type={chunk_type} "
            f"source={metadata.get('source', '')} title={metadata.get('title', '')}"
        )
        print(hit.get("text", "")[:240].replace("\n", " "))
        print()

    print("=== Answer ===")
    print(result["answer"])


def run_eval(args: argparse.Namespace) -> None:
    eval_path = Path(args.eval_file)
    if not eval_path.exists():
        raise FileNotFoundError(f"Eval file does not exist: {eval_path}")

    eval_result = run_eval_set(eval_path, top_k=args.top_k, report_file=args.report_file)
    report_rows = eval_result["report_rows"]
    summary = eval_result["summary"]
    print("=== Eval Summary ===")
    for row in report_rows:
        print(f"=== Eval {row['index']} ===")
        print(f"question: {row['question']}")
        print(f"expected: {row['expected_answer']}")
        print(f"answer: {row['answer']}")
        print(f"expected_hit: {row['expected_hit']}")
        print("sources:")
        for source in row["sources"]:
            print(f"- {source['source']} | {source['title']}")
        print()
    print(f"total: {summary['total']}")
    print(f"expected_hit_count: {summary['expected_hit_count']}")
    print(f"summary_file: {eval_result['summary_path']}")
    print(f"report_file: {eval_result['report_path']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Minimal RAG CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    ingest_parser = sub.add_parser("ingest", help="Load files and write vectors into Chroma")
    ingest_parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    ingest_parser.add_argument(
        "--sync-delete",
        action="store_true",
        help="Delete indexed documents that no longer exist in the data directory",
    )
    ingest_parser.add_argument(
        "--strategy",
        choices=["heading", "paragraph", "fixed", "semantic"],
        default=None,
        help="Override CHUNK_STRATEGY from .env for this run",
    )
    ingest_parser.set_defaults(func=run_ingest)

    ask_parser = sub.add_parser("ask", help="Ask a question against the vector store")
    ask_parser.add_argument("question")
    ask_parser.add_argument("--top-k", type=int, default=get_top_k())
    ask_parser.set_defaults(func=run_ask)

    eval_parser = sub.add_parser("eval", help="Run the local evaluation set")
    eval_parser.add_argument("--eval-file", default=str(DEFAULT_EVAL_FILE))
    eval_parser.add_argument("--top-k", type=int, default=get_top_k())
    eval_parser.add_argument(
        "--report-file",
        default="",
        help="Optional output path for the eval JSONL report",
    )
    eval_parser.set_defaults(func=run_eval)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as exc:
        print(f"error: {exc}")


if __name__ == "__main__":
    main()
