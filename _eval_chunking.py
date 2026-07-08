"""
Offline chunking quality analysis.
Compares heading vs semantic strategy without requiring API calls.
For each test question, checks whether the expected answer content is
actually present (and concentrated) in a single chunk.
"""

import json
import re
from pathlib import Path
from rag.chunker import MarkdownChunker


def tokenize(text: str) -> set[str]:
    """Extract meaningful tokens (Chinese chars + words) from text."""
    text = text.lower()
    # Remove markdown formatting
    text = re.sub(r'[`*_#>|~\-\[\]\(\)]', ' ', text)
    # Split into tokens: Chinese characters individually + English words
    tokens = set()
    for word in re.findall(r'[\u4e00-\u9fff]+|[a-zA-Z0-9_+\-./]+', text):
        if len(word) >= 2:
            tokens.add(word)
        # Also add individual Chinese chars for granular matching
        if any('\u4e00' <= c <= '\u9fff' for c in word):
            for c in word:
                tokens.add(c)
    return tokens


def coverage_score(expected_tokens: set[str], chunk_tokens: set[str]) -> float:
    """What fraction of expected answer tokens appear in this chunk?"""
    if not expected_tokens:
        return 0.0
    hits = expected_tokens & chunk_tokens
    return len(hits) / len(expected_tokens)


def analyze_strategy(
    strategy: str,
    chunks: list,
    questions: list[dict],
) -> list[dict]:
    """Analyze how well chunks from a strategy can answer each question."""
    results = []
    for q in questions:
        question = q["question"]
        expected = q["expected_answer"]
        q_tokens = tokenize(question)
        e_tokens = tokenize(expected)
        combined_tokens = q_tokens | e_tokens

        best_coverage = 0.0
        best_chunk_idx = -1
        best_chunk_text = ""
        all_coverages = []

        for chunk in chunks:
            c_tokens = tokenize(chunk.text if hasattr(chunk, 'text') else chunk["text"])
            cov = coverage_score(combined_tokens, c_tokens)
            all_coverages.append(cov)
            if cov > best_coverage:
                best_coverage = cov
                best_chunk_idx = chunk.chunk_index if hasattr(chunk, 'chunk_index') else chunk.get("chunk_index", -1)
                best_chunk_text = (chunk.text if hasattr(chunk, 'text') else chunk["text"])

        # Also check: does the best chunk actually contain the key answer phrases?
        answer_present = any(
            phrase in best_chunk_text
            for phrase in extract_key_phrases(expected)
        )

        results.append({
            "question": question,
            "expected_answer": expected,
            "best_chunk_index": best_chunk_idx,
            "best_coverage": round(best_coverage, 3),
            "answer_present": answer_present,
            "best_chunk_size": len(best_chunk_text),
            "best_chunk_preview": best_chunk_text[:120].replace('\n', ' '),
            "total_chunks": len(chunks),
        })

    return results


def extract_key_phrases(text: str) -> list[str]:
    """Extract key phrases (2-6 char segments) that MUST appear in a good chunk."""
    text = text.strip()
    phrases = []
    # Split on common delimiters
    parts = re.split(r'[，。；、,;]', text)
    for part in parts:
        part = part.strip()
        if len(part) >= 2:
            phrases.append(part)
    # Also add the full text if short
    if len(text) <= 30:
        phrases.append(text)
    return phrases


def main():
    # Load all markdown files
    data_dir = Path("data")
    md_files = sorted(data_dir.glob("*.md"), key=lambda f: f.stat().st_size, reverse=True)

    # Load questions
    eval_file = Path("eval/qa.jsonl")
    questions = [
        json.loads(line)
        for line in eval_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    print("=" * 70)
    print("  离线切分质量分析：heading vs semantic")
    print("=" * 70)
    print()

    # Process each file
    all_heading_chunks = []
    all_semantic_chunks = []

    for fpath in md_files:
        text = fpath.read_text(encoding="utf-8")
        title = fpath.name

        # Heading strategy
        c1 = MarkdownChunker(chunk_size=800, overlap=120, strategy="heading")
        chunks1 = c1.split_markdown(text, title=title)
        all_heading_chunks.extend(chunks1)

        # Semantic strategy
        c2 = MarkdownChunker(
            chunk_size=800, overlap=120, strategy="semantic",
            hard_limit=1500, min_size=100, overlap_ratio=0.10,
        )
        chunks2 = c2.split_markdown(text, title=title)
        all_semantic_chunks.extend(chunks2)

    print(f"总文档数: {len(md_files)}")
    print(f"heading 总 chunk 数: {len(all_heading_chunks)}")
    print(f"semantic 总 chunk 数: {len(all_semantic_chunks)}")
    print()

    # Analyze both
    heading_results = analyze_strategy("heading", all_heading_chunks, questions)
    semantic_results = analyze_strategy("semantic", all_semantic_chunks, questions)

    # Summary table
    print(f"{'#':>2}  {'问题':<28}  {'heading':>8}  {'semantic':>8}  {'winner':>8}")
    print("-" * 70)

    heading_wins = 0
    semantic_wins = 0
    ties = 0

    heading_present = 0
    semantic_present = 0

    for i, (hr, sr) in enumerate(zip(heading_results, semantic_results), 1):
        q_short = hr["question"][:26]
        h_cov = hr["best_coverage"]
        s_cov = sr["best_coverage"]

        if h_cov > s_cov + 0.01:
            winner = "heading"
            heading_wins += 1
        elif s_cov > h_cov + 0.01:
            winner = "semantic"
            semantic_wins += 1
        else:
            winner = "tie"
            ties += 1

        if hr["answer_present"]:
            heading_present += 1
        if sr["answer_present"]:
            semantic_present += 1

        print(f"{i:>2}  {q_short:<28}  {h_cov:>8.3f}  {s_cov:>8.3f}  {winner:>8}")

    print("-" * 70)
    print()

    # Detailed comparison
    print("=" * 70)
    print("  汇总统计")
    print("=" * 70)
    print(f"  总问题数:              {len(questions)}")
    print(f"  heading 覆盖率胜出:    {heading_wins}")
    print(f"  semantic 覆盖率胜出:   {semantic_wins}")
    print(f"  平局:                  {ties}")
    print()
    print(f"  heading 答案可命中:    {heading_present}/{len(questions)}")
    print(f"  semantic 答案可命中:   {semantic_present}/{len(questions)}")
    print()

    # Show problematic cases
    print("=" * 70)
    print("  详细对比（有差异的题目）")
    print("=" * 70)
    for i, (hr, sr) in enumerate(zip(heading_results, semantic_results), 1):
        diff = abs(hr["best_coverage"] - sr["best_coverage"])
        if diff < 0.02 and hr["answer_present"] == sr["answer_present"]:
            continue

        print(f"\n--- Q{i}: {hr['question']} ---")
        print(f"  期望答案: {hr['expected_answer'][:80]}")
        print()
        print(f"  [heading]")
        print(f"    覆盖率: {hr['best_coverage']:.3f}  答案命中: {hr['answer_present']}")
        print(f"    最佳 chunk #{hr['best_chunk_index']} ({hr['best_chunk_size']} chars)")
        print(f"    预览: {hr['best_chunk_preview'][:100]}")
        print()
        print(f"  [semantic]")
        print(f"    覆盖率: {sr['best_coverage']:.3f}  答案命中: {sr['answer_present']}")
        print(f"    最佳 chunk #{sr['best_chunk_index']} ({sr['best_chunk_size']} chars)")
        print(f"    预览: {sr['best_chunk_preview'][:100]}")


if __name__ == "__main__":
    main()
