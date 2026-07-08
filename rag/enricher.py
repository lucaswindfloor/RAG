"""
LLM-based metadata enrichment for RAG chunks.

Generates:
  - summary:  A one-sentence summary of the chunk content
  - questions: 2-3 hypothetical user questions the chunk can answer

These are used to:
  - Improve retrieval quality (questions embeddings match user queries better)
  - Provide richer context to the answerer (summary + headings)
"""

import json
import re
import time

from openai import OpenAI

from rag.config import (
    get_chat_config,
    get_enrich_batch_size,
    get_enrich_enabled,
    get_enrich_num_questions,
    get_enrich_questions,
    get_enrich_summary,
)


def _get_chat_client() -> tuple[OpenAI, str]:
    cfg = get_chat_config()
    client = OpenAI(api_key=cfg["api_key"], base_url=cfg["base_url"])
    return client, cfg["model"]


def _truncate(text: str, limit: int = 1200) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "..."


def _safe_parse_json(raw: str) -> dict:
    """Try to parse JSON from LLM output, handling markdown fences."""
    raw = raw.strip()
    # Strip ```json ... ``` wrappers
    m = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", raw, re.DOTALL)
    if m:
        raw = m.group(1).strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}


class ChunkEnricher:
    """Enrich chunks with LLM-generated summary and hypothetical questions."""

    def __init__(self, model: str | None = None):
        self.client, default_model = _get_chat_client()
        self.model = model or default_model

    def enrich(self, text: str, headings: list[str] = []) -> dict:
        """Generate summary + questions for a single chunk via one LLM call."""
        heading_str = " > ".join(headings) if headings else "(无标题)"
        n = get_enrich_num_questions()

        prompt = (
            f"你是一个文档分析助手。请分析以下文本块，完成两个任务：\n\n"
            f"## 任务\n"
            f"1. **摘要**：用一句简洁的中文概括核心内容（不超过 80 字）。\n"
            f"2. **问题**：列出用户最可能针对这段内容提出的 {n} 个问题，"
            f"每个问题应是用户真实会问的，表述多样，不要太相似。\n\n"
            f"## 所在章节\n{heading_str}\n\n"
            f"## 文本\n{_truncate(text)}\n\n"
            f"## 输出格式（严格 JSON，不要多余文字）\n"
            f'{{"summary": "...", "questions": ["...", "..."]}}'
        )

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "你是文档分析助手，严格按照 JSON 格式输出。"},
                    {"role": "user", "content": prompt},
                ],
                stream=False,
                temperature=0.3,
            )
            content = (response.choices[0].message.content or "").strip()
            parsed = _safe_parse_json(content)
            summary = parsed.get("summary", "")
            questions = [q for q in parsed.get("questions", []) if isinstance(q, str)]
            return {"summary": summary, "questions": questions[:n]}
        except Exception as e:
            print(f"[enricher] LLM error: {e}")
            return {"summary": "", "questions": []}

    def enrich_batch(self, chunks: list[dict], delay: float = 0.0) -> list[dict]:
        """
        Enrich a list of chunks in batches.

        Args:
            chunks: List of chunk dicts (must have 'text' and optionally 'headings')
            delay: Seconds to wait between API calls (rate limit protection)

        Returns:
            Same list with 'summary' and 'questions' fields added
        """
        do_summary = get_enrich_summary()
        do_questions = get_enrich_questions()

        if not do_summary and not do_questions:
            return chunks

        total = len(chunks)
        for idx, chunk in enumerate(chunks, start=1):
            text = chunk.get("text", "")
            headings = chunk.get("headings", [])

            if not text.strip():
                chunk["summary"] = ""
                chunk["questions"] = []
                continue

            result = self.enrich(text, headings)

            if do_summary:
                chunk["summary"] = result.get("summary", "")
            else:
                chunk["summary"] = ""

            if do_questions:
                chunk["questions"] = result.get("questions", [])
            else:
                chunk["questions"] = []

            # Progress indicator
            if idx % 5 == 0 or idx == total:
                print(f"[enricher] {idx}/{total} chunks enriched")

            if delay > 0 and idx < total:
                time.sleep(delay)

        return chunks


def enrich_chunks(chunks: list[dict]) -> list[dict]:
    """
    Top-level convenience function: enrich chunks if ENRICH_ENABLED=true.
    Called from ingest.py after chunking, before embedding.
    """
    if not get_enrich_enabled():
        return chunks

    print(f"[enricher] Enriching {len(chunks)} chunks...")
    enricher = ChunkEnricher()
    return enricher.enrich_batch(chunks)
