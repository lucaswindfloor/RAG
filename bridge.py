import argparse
import json
from pathlib import Path

from rag.config import DEFAULT_EVAL_FILE, get_top_k
from rag.eval_runner import run_eval_set
from rag.ingest import ingest_directory
from rag.query import ask_question
from rag.chunker import preview_chunking


def main() -> None:
    parser = argparse.ArgumentParser(description="RAG web bridge")
    sub = parser.add_subparsers(dest="command", required=True)

    ingest_parser = sub.add_parser("ingest")
    ingest_parser.add_argument("--data-dir", default="data")
    ingest_parser.add_argument("--sync-delete", action="store_true")
    ingest_parser.add_argument(
        "--strategy",
        choices=["heading", "paragraph", "fixed", "semantic"],
        default=None,
        help="Override CHUNK_STRATEGY from .env for this run",
    )

    ask_parser = sub.add_parser("ask")
    ask_parser.add_argument("--question", required=True)
    ask_parser.add_argument("--top-k", type=int, default=get_top_k())
    ask_parser.add_argument("--history-json", default="")
    ask_parser.add_argument("--session-id", default="")

    eval_parser = sub.add_parser("eval")
    eval_parser.add_argument("--eval-file", default=str(DEFAULT_EVAL_FILE))
    eval_parser.add_argument("--top-k", type=int, default=get_top_k())
    eval_parser.add_argument("--report-file", default="")

    # New: chunk preview command
    preview_parser = sub.add_parser("preview")
    preview_parser.add_argument("--file-path", required=True, help="Path to file to preview")
    preview_parser.add_argument("--chunk-size", type=int, default=800)
    preview_parser.add_argument("--overlap", type=int, default=120)
    preview_parser.add_argument(
        "--strategy",
        choices=["heading", "paragraph", "fixed", "semantic"],
        default="semantic",
        help="Chunking strategy"
    )
    preview_parser.add_argument(
        "--hard-limit", type=int, default=1500,
        help="Maximum chunk size for semantic strategy"
    )
    preview_parser.add_argument(
        "--min-size", type=int, default=100,
        help="Minimum chunk size for semantic strategy"
    )
    preview_parser.add_argument(
        "--overlap-ratio", type=float, default=0.10,
        help="Overlap ratio for semantic strategy"
    )
    preview_parser.add_argument(
        "--save",
        action="store_true",
        help="Save chunks to a JSON file for manual inspection"
    )
    preview_parser.add_argument(
        "--output-dir",
        default="data/chunks",
        help="Directory to save chunk files (default: data/chunks)"
    )
    preview_parser.add_argument(
        "--format",
        choices=["json", "md"],
        default="md",
        dest="save_format",
        help="Output format for saved chunks (default: md)"
    )

    args = parser.parse_args()

    if args.command == "ingest":
        # Allow CLI override of strategy via env var
        if args.strategy:
            import os
            os.environ["CHUNK_STRATEGY"] = args.strategy
        result = ingest_directory(args.data_dir, sync_delete=args.sync_delete)
    elif args.command == "ask":
        history = None
        if args.history_json:
            history = json.loads(args.history_json)
        result = ask_question(
            args.question,
            top_k=args.top_k,
            history=history,
            session_id=args.session_id or None,
        )
    elif args.command == "eval":
        result = run_eval_set(
            eval_file=args.eval_file,
            top_k=args.top_k,
            report_file=args.report_file or None,
        )
    elif args.command == "preview":
        # Preview chunking for a specific file
        file_path = Path(args.file_path)
        if not file_path.exists():
            result = {"error": f"File not found: {args.file_path}"}
        else:
            text = file_path.read_text(encoding="utf-8")
            title = file_path.name
            result = preview_chunking(
                text=text,
                title=title,
                chunk_size=args.chunk_size,
                overlap=args.overlap,
                strategy=args.strategy,
                hard_limit=args.hard_limit,
                min_size=args.min_size,
                overlap_ratio=args.overlap_ratio,
                save_to_file=args.save,
                output_dir=args.output_dir,
                save_format=args.save_format,
            )

    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
