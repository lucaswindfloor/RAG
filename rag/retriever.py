import json
import re

import chromadb
from openai import OpenAI

from rag.config import (
    get_adjacent_chunks,
    get_chroma_path,
    get_collection_name,
    get_embedding_config,
    get_multi_retrieval,
    get_questions_collection_name,
    get_top_k,
)


GENERIC_QUERY_TERMS = {
    "什么",
    "怎么",
    "如何",
    "哪些",
    "一下",
    "一个",
    "一些",
    "问题",
    "内容",
    "知识",
    "文档",
    "帮助",
    "有关",
    "那个",
    "这个",
    "前面",
    "刚才",
    "继续",
    "可以",
}

TABLE_QUERY_HINTS = (
    "区别",
    "对比",
    "收费",
    "价格",
    "版本",
    "哪个好",
    "怎么选",
)

CODE_QUERY_HINTS = (
    "代码",
    "命令",
    "配置",
    "脚本",
    "示例",
    "快捷键",
)


def _extract_query_terms(text: str) -> set[str]:
    parts = re.findall(r"[A-Za-z0-9_+-]{3,}|[\u4e00-\u9fff]{2,}", text.lower())
    return {part for part in parts if part not in GENERIC_QUERY_TERMS}


def _count_overlap(terms: set[str], text: str) -> int:
    haystack = text.lower()
    return sum(1 for term in terms if term in haystack)


def _has_any_hint(query: str, hints: tuple[str, ...]) -> bool:
    lowered = query.lower()
    return any(hint in query or hint in lowered for hint in hints)


def _get_embedding_client() -> tuple[OpenAI, str]:
    cfg = get_embedding_config()
    client = OpenAI(api_key=cfg["api_key"], base_url=cfg["base_url"])
    return client, cfg["model"]


def _embed_query(text: str) -> list[float]:
    client, model = _get_embedding_client()
    response = client.embeddings.create(model=model, input=[text])
    return response.data[0].embedding


class VectorRetriever:
    def __init__(self, top_k: int | None = None):
        self.top_k = top_k or get_top_k()
        self.client = chromadb.PersistentClient(path=get_chroma_path())
        self.collection = self.client.get_or_create_collection(name=get_collection_name())
        self.adjacent_n = get_adjacent_chunks()
        self.multi_retrieval = get_multi_retrieval()

        # Questions collection (lazy load)
        self._questions_collection = None

    def _get_questions_collection(self):
        if self._questions_collection is None:
            try:
                self._questions_collection = self.client.get_collection(
                    name=get_questions_collection_name()
                )
            except Exception:
                self._questions_collection = False  # Mark as unavailable
        return self._questions_collection if self._questions_collection else None

    def retrieve(self, query: str) -> list[dict]:
        """Main retrieval entry point. Combines multi-path + adjacent expansion."""
        query_embedding = _embed_query(query)

        # ── Path 1: standard text similarity search ──────────────────────
        hits = self._search_collection(
            self.collection, query_embedding, n_results=self.top_k
        )

        # ── Path 2: hypothetical questions search (if enabled) ───────────
        if self.multi_retrieval:
            q_collection = self._get_questions_collection()
            if q_collection is not None:
                q_hits = self._search_questions(q_collection, query_embedding, n_results=self.top_k)
                hits = self._merge_hits(hits, q_hits)

        hits = self._annotate_initial_ranks(hits)
        hits = self._rerank_hits(query, hits)
        hits = hits[: self.top_k]

        # ── Adjacent chunk expansion ─────────────────────────────────────
        if self.adjacent_n > 0:
            hits = self._expand_adjacent(hits)

        return hits

    def _search_collection(
        self, collection, query_embedding: list[float], n_results: int
    ) -> list[dict]:
        """Search a single collection and return normalized hits."""
        result = collection.query(
            query_embeddings=[query_embedding], n_results=n_results
        )

        hits: list[dict] = []
        ids = result.get("ids", [[]])[0]
        documents = result.get("documents", [[]])[0]
        metadatas = result.get("metadatas", [[]])[0]
        distances = result.get("distances", [[]])[0] if result.get("distances") else []

        for idx, (chunk_id, text, metadata) in enumerate(zip(ids, documents, metadatas)):
            distance = distances[idx] if idx < len(distances) else None
            score = None if distance is None else 1 - float(distance)
            hits.append({
                "chunk_id": chunk_id,
                "text": text,
                "score": score,
                "retrieval_path": "text",
                "metadata": self._normalize_metadata(metadata or {}),
            })
        return hits

    def _search_questions(
        self, collection, query_embedding: list[float], n_results: int
    ) -> list[dict]:
        """
        Search the questions collection. Returns hits where chunk_id points
        back to the original chunk in the main collection.
        """
        result = collection.query(
            query_embeddings=[query_embedding], n_results=n_results
        )

        # Resolve question hits back to original chunks
        hits: list[dict] = []
        seen_chunk_ids: set[str] = set()
        ids = result.get("ids", [[]])[0]
        documents = result.get("documents", [[]])[0]
        metadatas = result.get("metadatas", [[]])[0]
        distances = result.get("distances", [[]])[0] if result.get("distances") else []

        for idx, (q_id, question_text, metadata) in enumerate(zip(ids, documents, metadatas)):
            metadata = metadata or {}
            chunk_id = metadata.get("chunk_id", "")
            if not chunk_id or chunk_id in seen_chunk_ids:
                continue
            seen_chunk_ids.add(chunk_id)

            distance = distances[idx] if idx < len(distances) else None
            score = None if distance is None else 1 - float(distance)

            # Fetch the original chunk from main collection
            original = self._fetch_chunk(chunk_id)
            if original is None:
                continue

            hits.append({
                "chunk_id": chunk_id,
                "text": original["text"],
                "score": score,
                "retrieval_path": "question",
                "metadata": original["metadata"],
                "matched_question": question_text,  # Which question matched
            })

        return hits

    def _fetch_chunk(self, chunk_id: str) -> dict | None:
        """Fetch a single chunk from the main collection by ID."""
        try:
            result = self.collection.get(ids=[chunk_id], include=["documents", "metadatas"])
            if not result.get("ids"):
                return None
            text = (result.get("documents") or [""])[0]
            metadata = (result.get("metadatas") or [{}])[0]
            return {"text": text, "metadata": self._normalize_metadata(metadata or {})}
        except Exception:
            return None

    def _expand_adjacent(self, hits: list[dict]) -> list[dict]:
        """
        For each hit, also fetch N adjacent chunks (chunk_index +/- n).
        Adjacent chunks are inserted after the original hit in order.
        """
        expanded: list[dict] = []
        seen_ids: set[str] = {h["chunk_id"] for h in hits}

        for hit in hits:
            expanded.append(hit)
            metadata = hit.get("metadata", {})
            doc_id = metadata.get("doc_id", "")
            chunk_index = metadata.get("chunk_index")

            if not doc_id or chunk_index is None:
                continue

            for offset in range(1, self.adjacent_n + 1):
                for delta in (-offset, +offset):
                    target_idx = chunk_index + delta
                    neighbor = self._fetch_chunk_by_doc_index(doc_id, target_idx)
                    if neighbor and neighbor["chunk_id"] not in seen_ids:
                        seen_ids.add(neighbor["chunk_id"])
                        neighbor["is_adjacent"] = True
                        neighbor["adjacent_offset"] = delta
                        neighbor["retrieval_path"] = "adjacent"
                        neighbor["initial_rank"] = None
                        neighbor["reranked_rank"] = None
                        neighbor["rerank_score"] = None
                        neighbor["rerank_reasons"] = ["adjacent_expansion"]
                        expanded.append(neighbor)

        return expanded

    def _fetch_chunk_by_doc_index(self, doc_id: str, chunk_index: int) -> dict | None:
        """Fetch a chunk by doc_id + chunk_index combination."""
        try:
            result = self.collection.get(
                where={"$and": [
                    {"doc_id": {"$eq": doc_id}},
                    {"chunk_index": {"$eq": chunk_index}},
                ]},
                include=["documents", "metadatas"],
            )
            ids = result.get("ids", [])
            if not ids:
                return None
            text = (result.get("documents") or [""])[0]
            metadata = (result.get("metadatas") or [{}])[0]
            return {
                "chunk_id": ids[0],
                "text": text,
                "score": None,
                "metadata": self._normalize_metadata(metadata or {}),
            }
        except Exception:
            return None

    @staticmethod
    def _annotate_initial_ranks(hits: list[dict]) -> list[dict]:
        for idx, hit in enumerate(hits, start=1):
            hit["initial_rank"] = idx
        return hits

    def _rerank_hits(self, query: str, hits: list[dict]) -> list[dict]:
        terms = _extract_query_terms(query)
        query_has_table_intent = _has_any_hint(query, TABLE_QUERY_HINTS)
        query_has_code_intent = _has_any_hint(query, CODE_QUERY_HINTS)

        for hit in hits:
            metadata = hit.get("metadata", {}) or {}
            quality_flags = metadata.get("quality_flags", {}) or {}
            title = str(metadata.get("title", "")).strip()
            heading_path = str(metadata.get("heading_path", "")).strip()
            headings = " ".join(metadata.get("headings", []) or [])
            summary = str(metadata.get("summary", "")).strip()
            preview = str(hit.get("text", ""))[:320]
            matched_question = str(hit.get("matched_question", "")).strip()
            chunk_type = str(metadata.get("chunk_type", "")).strip().lower()
            source_layer = str(metadata.get("source_layer", "")).strip().lower()

            base_score = float(hit.get("score") or 0.0)
            rerank_score = base_score
            reasons = [f"base={base_score:.3f}"]

            if terms:
                title_overlap = _count_overlap(terms, title)
                if title_overlap:
                    bonus = min(0.06 * title_overlap, 0.18)
                    rerank_score += bonus
                    reasons.append(f"title_overlap+{bonus:.2f}")

                heading_overlap = _count_overlap(terms, f"{heading_path} {headings}")
                if heading_overlap:
                    bonus = min(0.05 * heading_overlap, 0.15)
                    rerank_score += bonus
                    reasons.append(f"heading_overlap+{bonus:.2f}")

                summary_overlap = _count_overlap(terms, summary)
                if summary_overlap:
                    bonus = min(0.04 * summary_overlap, 0.12)
                    rerank_score += bonus
                    reasons.append(f"summary_overlap+{bonus:.2f}")

                preview_overlap = _count_overlap(terms, preview)
                if preview_overlap:
                    bonus = min(0.02 * preview_overlap, 0.08)
                    rerank_score += bonus
                    reasons.append(f"preview_overlap+{bonus:.2f}")

                question_overlap = _count_overlap(terms, matched_question)
                if question_overlap:
                    bonus = min(0.05 * question_overlap, 0.15)
                    rerank_score += bonus
                    reasons.append(f"question_overlap+{bonus:.2f}")

            if matched_question:
                rerank_score += 0.08
                reasons.append("matched_question+0.08")

            if query_has_table_intent and chunk_type == "table":
                rerank_score += 0.14
                reasons.append("table_intent+0.14")

            if query_has_code_intent and chunk_type == "code":
                rerank_score += 0.08
                reasons.append("code_intent+0.08")

            if source_layer == "original":
                rerank_score += 0.02
                reasons.append("original_source+0.02")
            elif source_layer == "derived":
                rerank_score -= 0.08
                reasons.append("derived_source-0.08")

            if quality_flags.get("title_only"):
                rerank_score -= 0.20
                reasons.append("title_only-0.20")
            if quality_flags.get("too_short"):
                rerank_score -= 0.08
                reasons.append("too_short-0.08")
            if quality_flags.get("too_long"):
                rerank_score -= 0.04
                reasons.append("too_long-0.04")
            if quality_flags.get("empty_summary"):
                rerank_score -= 0.03
                reasons.append("empty_summary-0.03")

            hit["rerank_score"] = round(rerank_score, 4)
            hit["rerank_reasons"] = reasons

        hits.sort(
            key=lambda h: (
                h.get("rerank_score") or 0,
                h.get("score") or 0,
                -(h.get("initial_rank") or 9999),
            ),
            reverse=True,
        )
        for idx, hit in enumerate(hits, start=1):
            hit["reranked_rank"] = idx
        return hits

    @staticmethod
    def _merge_hits(primary: list[dict], secondary: list[dict]) -> list[dict]:
        """Merge two hit lists, deduplicating by chunk_id. Keep higher score."""
        by_id: dict[str, dict] = {}
        for hit in primary:
            by_id[hit["chunk_id"]] = hit
        for hit in secondary:
            cid = hit["chunk_id"]
            if cid in by_id:
                existing_score = by_id[cid].get("score") or 0
                new_score = hit.get("score") or 0
                by_id[cid]["retrieval_path"] = "merged"
                if hit.get("matched_question") and not by_id[cid].get("matched_question"):
                    by_id[cid]["matched_question"] = hit.get("matched_question")
                if new_score > existing_score:
                    by_id[cid] = hit
                    by_id[cid]["retrieval_path"] = "merged"
            else:
                by_id[cid] = hit
        # Sort by score descending
        merged = list(by_id.values())
        merged.sort(key=lambda h: h.get("score") or 0, reverse=True)
        return merged

    @staticmethod
    def _normalize_metadata(metadata: dict) -> dict:
        """Deserialize JSON-encoded fields (headings, questions) from Chroma."""
        for field in ("headings", "questions", "quality_flags"):
            val = metadata.get(field)
            if isinstance(val, str) and val[:1] in "[{":
                try:
                    metadata[field] = json.loads(val)
                except json.JSONDecodeError:
                    pass
        return metadata
