import json
import re
from datetime import datetime
from pathlib import Path

from rag.config import DEFAULT_EVAL_FILE
from rag.query import ask_question


def run_eval_set(
    eval_file: str | Path,
    top_k: int,
    report_file: str | None = None,
) -> dict:
    eval_path = Path(eval_file)
    if not eval_path.exists():
        raise FileNotFoundError(f"Eval file does not exist: {eval_path}")

    rows = [
        json.loads(line)
        for line in eval_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    report_path = resolve_report_path(report_file)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path = resolve_summary_path(report_path)

    report_rows: list[dict] = []
    expected_hit_count = 0
    total_source_count = 0
    total_retrieved_chunk_count = 0
    failed_questions: list[str] = []

    for idx, row in enumerate(rows, start=1):
        question = row["question"]
        result = ask_question(question, top_k=top_k)
        expected_answer = row.get("expected_answer", "")
        expected_hit = bool(expected_answer) and contains_expected_answer(
            expected_answer, result["answer"]
        )
        if expected_hit:
            expected_hit_count += 1
        else:
            failed_questions.append(question)

        total_source_count += len(result["sources"])
        total_retrieved_chunk_count += len(result["retrieved_chunks"])

        report_rows.append(
            {
                "index": idx,
                "question": question,
                "expected_answer": expected_answer,
                "answer": result["answer"],
                "expected_hit": expected_hit,
                "source_count": len(result["sources"]),
                "retrieved_chunk_count": len(result["retrieved_chunks"]),
                "sources": result["sources"],
                "top_chunks": [
                    {
                        "chunk_id": item.get("chunk_id"),
                        "score": item.get("score"),
                        "source": item.get("metadata", {}).get("source", ""),
                        "title": item.get("metadata", {}).get("title", ""),
                        "preview": item.get("text", "")[:160],
                    }
                    for item in result["retrieved_chunks"][: min(3, len(result["retrieved_chunks"]))]
                ],
            }
        )

    report_path.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in report_rows) + "\n",
        encoding="utf-8",
    )

    total = len(rows)
    summary = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "eval_file": str(eval_path.resolve()),
        "report_file": str(report_path.resolve()),
        "total": total,
        "expected_hit_count": expected_hit_count,
        "expected_hit_rate": round(expected_hit_count / total, 4) if total else 0.0,
        "avg_source_count": round(total_source_count / total, 4) if total else 0.0,
        "avg_retrieved_chunk_count": round(total_retrieved_chunk_count / total, 4) if total else 0.0,
        "failed_questions": failed_questions,
    }
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    return {
        "summary": summary,
        "report_rows": report_rows,
        "report_path": str(report_path),
        "summary_path": str(summary_path),
    }


def resolve_report_path(report_file: str | None) -> Path:
    if report_file:
        return Path(report_file)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return DEFAULT_EVAL_FILE.parent / "reports" / f"eval_{timestamp}.jsonl"


def resolve_summary_path(report_path: Path) -> Path:
    if report_path.suffix:
        return report_path.with_suffix(".summary.json")
    return report_path.with_name(report_path.name + ".summary.json")


def contains_expected_answer(expected_answer: str, answer: str) -> bool:
    normalized_expected = normalize_eval_text(expected_answer)
    normalized_answer = normalize_eval_text(answer)
    return bool(normalized_expected) and normalized_expected in normalized_answer


def normalize_eval_text(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[`*_#>\-\s]+", "", text)
    text = re.sub(r"[，。；：、,.!?！？（）()\[\]\"'“”‘’]", "", text)
    return text
