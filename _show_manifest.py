"""
Browse the chunk manifest.

Usage:
    python _show_manifest.py                      # Show latest.jsonl overview
    python _show_manifest.py --id <chunk_id>      # Show one chunk by ID
    python _show_manifest.py --doc <title_part>   # Filter by document title
    python _show_manifest.py --search <keyword>   # Search in text + summary
    python _show_manifest.py --questions           # Show all hypothetical questions
    python _show_manifest.py --stats               # Show statistics only
"""
import json
import sys
from pathlib import Path

MANIFEST_PATH = Path("data/manifest/latest.jsonl")


def load_manifest(path: Path = MANIFEST_PATH) -> list[dict]:
    if not path.exists():
        print(f"Manifest not found: {path}")
        print("Run 'python main.py ingest' first.")
        sys.exit(1)
    records = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def print_chunk(record: dict, full: bool = False):
    meta = record.get("meta", {})
    title = meta.get("title", "")
    idx = meta.get("chunk_index", "?")
    ctype = meta.get("chunk_type", "text")
    chars = meta.get("char_count", 0)
    tokens = meta.get("token_count_est", 0)
    headings = meta.get("headings", [])
    heading_path = meta.get("heading_path", "")
    summary = meta.get("summary", "")
    questions = meta.get("questions", [])
    heading_str = " > ".join(headings) if headings else "-"
    strategy = meta.get("chunk_strategy", "?")
    source_rel = meta.get("source_rel") or meta.get("source", "")
    ingest_run_id = meta.get("ingest_run_id", "-")
    quality_flags = meta.get("quality_flags", {})
    active_flags = [name for name, enabled in quality_flags.items() if enabled]

    print(f"  id:    {record['id']}")
    print(f"  index: {idx}  |  type: {ctype}  |  chars: {chars}  |  tokens~: {tokens}")
    print(f"  title: {title}")
    print(f"  source: {source_rel}")
    print(f"  strategy: {strategy}  |  ingest_run_id: {ingest_run_id}")
    print(f"  headings: {heading_str}")
    if heading_path and heading_path != heading_str:
        print(f"  heading_path: {heading_path}")
    if summary:
        print(f"  summary: {summary}")
    if questions:
        print(f"  questions:")
        for q in questions:
            print(f"    - {q}")
    if active_flags:
        print(f"  flags: {', '.join(active_flags)}")

    if full:
        print(f"  text:")
        print(f"    {record['text'][:500]}")
    else:
        preview = record["text"][:120].replace("\n", "\\n")
        print(f"  text:  {preview}...")
    print()


def show_stats(records: list[dict]):
    total = len(records)
    by_type: dict[str, int] = {}
    by_strategy: dict[str, int] = {}
    by_doc: dict[str, int] = {}
    total_chars = 0
    total_tokens = 0
    total_questions = 0
    with_summary = 0
    flagged = 0

    for r in records:
        meta = r.get("meta", {})
        ct = meta.get("chunk_type", "text")
        by_type[ct] = by_type.get(ct, 0) + 1
        strategy = meta.get("chunk_strategy", "unknown")
        by_strategy[strategy] = by_strategy.get(strategy, 0) + 1
        title = meta.get("title", "unknown")
        by_doc[title] = by_doc.get(title, 0) + 1
        total_chars += meta.get("char_count", 0)
        total_tokens += meta.get("token_count_est", 0)
        if meta.get("summary"):
            with_summary += 1
        total_questions += len(meta.get("questions", []))
        if any(bool(v) for v in meta.get("quality_flags", {}).values()):
            flagged += 1

    print(f"=== Manifest Statistics ===")
    print(f"Total chunks:    {total}")
    print(f"With summary:    {with_summary}")
    print(f"Total questions: {total_questions}")
    print(f"Total chars:     {total_chars:,}")
    print(f"Total tokens~:   {total_tokens:,}")
    print(f"Avg chunk size:  {total_chars // max(total, 1):,}")
    print(f"Flagged chunks:  {flagged}")
    print()
    print("By type:")
    for t, c in sorted(by_type.items()):
        print(f"  {t}: {c}")
    print()
    print("By strategy:")
    for strategy, count in sorted(by_strategy.items()):
        print(f"  {strategy}: {count}")
    print()
    print("By document:")
    for d, c in sorted(by_doc.items(), key=lambda x: -x[1]):
        print(f"  {d}: {c}")


def main():
    records = load_manifest()
    args = sys.argv[1:]

    if not args or args == ["--stats"]:
        show_stats(records)
        if not args:
            print()
            print("=== First 5 Chunks ===")
            for r in records[:5]:
                print_chunk(r)
        return

    if args[0] == "--id" and len(args) > 1:
        target = args[1]
        for r in records:
            if r["id"].startswith(target):
                print_chunk(r, full=True)
                return
        print(f"No chunk found with id starting with '{target}'")
        return

    if args[0] == "--doc" and len(args) > 1:
        keyword = args[1].lower()
        matched = [r for r in records if keyword in r.get("meta", {}).get("title", "").lower()]
        print(f"Found {len(matched)} chunks matching '{keyword}':\n")
        for r in matched:
            print_chunk(r)
        return

    if args[0] == "--search" and len(args) > 1:
        keyword = args[1].lower()
        matched = []
        for r in records:
            text = r.get("text", "").lower()
            summary = r.get("meta", {}).get("summary", "").lower()
            if keyword in text or keyword in summary:
                matched.append(r)
        print(f"Found {len(matched)} chunks containing '{keyword}':\n")
        for r in matched[:20]:
            print_chunk(r)
        return

    if args[0] == "--questions":
        print("=== All Hypothetical Questions ===\n")
        count = 0
        for r in records:
            questions = r.get("meta", {}).get("questions", [])
            if questions:
                title = r.get("meta", {}).get("title", "")
                idx = r.get("meta", {}).get("chunk_index", "?")
                print(f"[{title} #{idx}]")
                for q in questions:
                    print(f"  Q: {q}")
                    count += 1
                print()
        print(f"Total: {count} questions")
        return

    # Unknown args - show help
    print(__doc__)


if __name__ == "__main__":
    main()
