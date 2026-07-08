"""
Evaluate the latest chunk manifest.

Usage:
    python _eval_manifest.py
    python _eval_manifest.py --path data/manifest/latest.jsonl
    python _eval_manifest.py --json
"""

import json
import sys
from pathlib import Path


DEFAULT_MANIFEST_PATH = Path("data/manifest/latest.jsonl")


def load_manifest(path: Path) -> list[dict]:
    if not path.exists():
        print(f"Manifest not found: {path}")
        print("Run 'python main.py ingest' first.")
        sys.exit(1)

    rows: list[dict] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def ratio(count: int, total: int) -> float:
    return round((count / total) * 100, 2) if total else 0.0


def summarize(records: list[dict]) -> dict:
    total = len(records)
    too_short = 0
    too_long = 0
    title_only = 0
    no_summary = 0
    no_questions = 0
    flagged = 0
    total_chars = 0
    total_tokens = 0
    by_type: dict[str, int] = {}
    by_strategy: dict[str, int] = {}
    by_source_layer: dict[str, int] = {}

    for record in records:
        meta = record.get("meta", {})
        flags = meta.get("quality_flags", {}) or {}
        chunk_type = meta.get("chunk_type", "unknown")
        strategy = meta.get("chunk_strategy", "unknown")
        source_layer = meta.get("source_layer", "unknown")

        by_type[chunk_type] = by_type.get(chunk_type, 0) + 1
        by_strategy[strategy] = by_strategy.get(strategy, 0) + 1
        by_source_layer[source_layer] = by_source_layer.get(source_layer, 0) + 1
        total_chars += int(meta.get("char_count", 0) or 0)
        total_tokens += int(meta.get("token_count_est", 0) or 0)

        if flags.get("too_short"):
            too_short += 1
        if flags.get("too_long"):
            too_long += 1
        if flags.get("title_only"):
            title_only += 1
        if any(bool(v) for v in flags.values()):
            flagged += 1
        if not str(meta.get("summary", "")).strip():
            no_summary += 1
        if len(meta.get("questions", []) or []) == 0:
            no_questions += 1

    return {
        "total_chunks": total,
        "avg_char_count": round(total_chars / total, 2) if total else 0,
        "avg_token_count": round(total_tokens / total, 2) if total else 0,
        "too_short": {"count": too_short, "ratio_pct": ratio(too_short, total)},
        "too_long": {"count": too_long, "ratio_pct": ratio(too_long, total)},
        "title_only": {"count": title_only, "ratio_pct": ratio(title_only, total)},
        "no_summary": {"count": no_summary, "ratio_pct": ratio(no_summary, total)},
        "no_questions": {"count": no_questions, "ratio_pct": ratio(no_questions, total)},
        "flagged": {"count": flagged, "ratio_pct": ratio(flagged, total)},
        "by_type": by_type,
        "by_strategy": by_strategy,
        "by_source_layer": by_source_layer,
    }


def print_summary(summary: dict, manifest_path: Path) -> None:
    print("=== Manifest Evaluation ===")
    print(f"path:            {manifest_path}")
    print(f"total_chunks:    {summary['total_chunks']}")
    print(f"avg_char_count:  {summary['avg_char_count']}")
    print(f"avg_token_count: {summary['avg_token_count']}")
    print()
    print("Key ratios:")
    for field in ("too_short", "too_long", "title_only", "no_summary", "no_questions", "flagged"):
        item = summary[field]
        print(f"  {field:12} {item['count']:>4}  ({item['ratio_pct']:>6.2f}%)")
    print()
    print("By type:")
    for key, value in sorted(summary["by_type"].items()):
        print(f"  {key}: {value}")
    print()
    print("By strategy:")
    for key, value in sorted(summary["by_strategy"].items()):
        print(f"  {key}: {value}")
    print()
    print("By source layer:")
    for key, value in sorted(summary["by_source_layer"].items()):
        print(f"  {key}: {value}")


def resolve_path(args: list[str]) -> Path:
    if "--path" in args:
        idx = args.index("--path")
        if idx + 1 >= len(args):
            raise ValueError("Missing value after --path")
        return Path(args[idx + 1])
    return DEFAULT_MANIFEST_PATH


def main() -> None:
    args = sys.argv[1:]
    json_mode = "--json" in args

    try:
        manifest_path = resolve_path(args)
    except ValueError as exc:
        print(f"error: {exc}")
        sys.exit(1)

    records = load_manifest(manifest_path)
    summary = summarize(records)

    if json_mode:
        print(json.dumps({"manifest_path": str(manifest_path), "summary": summary}, ensure_ascii=False, indent=2))
        return

    print_summary(summary, manifest_path)


if __name__ == "__main__":
    main()
