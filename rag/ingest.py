import hashlib
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

import chromadb
from openai import OpenAI

from rag.chunker import chunk_document
from rag.config import (
    PROJECT_ROOT,
    get_chroma_path,
    get_chunk_hard_limit,
    get_chunk_min_size,
    get_chunk_overlap,
    get_chunk_overlap_ratio,
    get_chunk_size,
    get_chunk_strategy,
    get_collection_name,
    get_embedding_config,
    get_enrich_enabled,
    get_questions_collection_name,
)
from rag.enricher import enrich_chunks
from rag.loader import load_documents

MANIFEST_SCHEMA_VERSION = "chunk_manifest.v1"


def _get_embedding_client() -> tuple[OpenAI, str]:
    cfg = get_embedding_config()
    client = OpenAI(api_key=cfg["api_key"], base_url=cfg["base_url"])
    return client, cfg["model"]


def _build_chunks(documents: list[dict], chunk_size: int, overlap: int) -> list[dict]:
    """
    Build chunks for a list of documents using the configured chunking strategy.
    Delegates to chunker.chunk_document() which supports semantic/heading/paragraph/fixed.
    """
    strategy = get_chunk_strategy()
    hard_limit = get_chunk_hard_limit()
    min_size = get_chunk_min_size()
    overlap_ratio = get_chunk_overlap_ratio()

    all_chunks: list[dict] = []
    for doc in documents:
        doc_chunks = chunk_document(
            doc,
            chunk_size=chunk_size,
            overlap=overlap,
            strategy=strategy,
            hard_limit=hard_limit,
            min_size=min_size,
            overlap_ratio=overlap_ratio,
        )
        all_chunks.extend(doc_chunks)
    return all_chunks


def _embed_texts(texts: list[str], batch_size: int = 10) -> list[list[float]]:
    """Embed texts in batches to respect API limits."""
    if not texts:
        return []
    client, model = _get_embedding_client()
    all_embeddings: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start:start + batch_size]
        response = client.embeddings.create(model=model, input=batch)
        all_embeddings.extend(item.embedding for item in response.data)
    return all_embeddings


def _get_existing_doc_state(collection, doc_id: str) -> tuple[bool, str | None]:
    result = collection.get(where={"doc_id": doc_id}, include=["metadatas"])
    metadatas = result.get("metadatas") or []
    if not metadatas:
        return False, None
    first = metadatas[0] or {}
    return True, first.get("file_hash")


def _delete_doc_chunks(collection, doc_id: str) -> None:
    collection.delete(where={"doc_id": doc_id})


def _to_relative_source(source: str) -> str:
    source_path = Path(source)
    try:
        return str(source_path.resolve().relative_to(PROJECT_ROOT))
    except ValueError:
        return source_path.name


def _classify_source_layer(source: str, source_rel: str = "") -> str:
    rel = (source_rel or source or "").replace("\\", "/").lower()
    if rel.startswith("data/chunks/"):
        return "derived"
    return "original"


def _estimate_token_count(text: str) -> int:
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin_words = len(re.findall(r"[A-Za-z0-9_]+", text))
    other_symbols = len(re.findall(r"[^\sA-Za-z0-9_\u4e00-\u9fff]", text))
    estimate = cjk_chars + latin_words + (other_symbols // 2)
    return max(1, estimate)


def _detect_language(text: str) -> str:
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin_chars = len(re.findall(r"[A-Za-z]", text))
    if cjk_chars and latin_chars:
        return "mixed"
    if cjk_chars:
        return "zh"
    if latin_chars:
        return "en"
    return "unknown"


def _infer_content_kind(chunk: dict) -> str:
    chunk_type = chunk.get("chunk_type", "text")
    text = chunk.get("text", "")
    stripped = text.strip()
    if chunk_type == "code":
        return "code"
    if chunk_type == "table":
        return "table"
    if re.search(r"^\s*[-*+]\s+", text, re.MULTILINE) or re.search(r"^\s*\d+[\.\)]\s+", text, re.MULTILINE):
        return "list"
    if stripped and all(line.strip().startswith("#") for line in stripped.splitlines() if line.strip()):
        return "heading_only"
    return "narrative"


def _build_quality_flags(chunk: dict) -> dict:
    text = chunk.get("text", "").strip()
    char_count = chunk.get("char_count", len(text))
    headings = chunk.get("headings", [])
    strategy = chunk.get("chunk_strategy", "semantic")
    min_size = int(chunk.get("chunk_min_size", 100) or 100)
    hard_limit = int(chunk.get("chunk_hard_limit", 1500) or 1500)

    title_only = bool(text) and bool(headings) and text in headings
    return {
        "too_short": char_count < min_size,
        "too_long": char_count > hard_limit,
        "title_only": title_only,
        "empty_summary": not bool(chunk.get("summary", "").strip()),
        "no_questions": len(chunk.get("questions", [])) == 0,
        "overlap_chunk": "[前文衔接]" in text if strategy == "semantic" else False,
    }


def _annotate_chunks_for_storage(
    chunks: list[dict],
    *,
    ingest_run_id: str,
    created_at: str,
    chunk_config: dict,
) -> list[dict]:
    for chunk in chunks:
        source = chunk.get("source", "")
        source_rel = _to_relative_source(source) if source else ""
        headings = chunk.get("headings", [])
        title = chunk.get("title", "")
        source_layer = _classify_source_layer(source, source_rel)

        chunk["source_rel"] = source_rel
        chunk["source_layer"] = source_layer
        chunk["ext"] = Path(title).suffix.lower() or Path(source).suffix.lower()
        chunk["token_count_est"] = _estimate_token_count(chunk.get("text", ""))
        chunk["heading_path"] = " > ".join(headings) if headings else ""
        chunk["section_level"] = len(headings)
        chunk["has_table"] = chunk.get("chunk_type") == "table"
        chunk["language"] = _detect_language(chunk.get("text", ""))
        chunk["content_kind"] = _infer_content_kind(chunk)
        chunk["created_at"] = created_at
        chunk["ingest_run_id"] = ingest_run_id
        chunk["schema_version"] = MANIFEST_SCHEMA_VERSION
        chunk.update(chunk_config)
        chunk["quality_flags"] = _build_quality_flags(chunk)
    return chunks


def _build_metadata(chunk: dict) -> dict:
    """Build full metadata dict for Chroma storage (main collection)."""
    # Chroma metadata values must be str/int/float/bool — serialize lists as JSON
    headings = chunk.get("headings", [])
    questions = chunk.get("questions", [])

    return {
        "doc_id": chunk["doc_id"],
        "file_hash": chunk["file_hash"],
        "source": chunk["source"],
        "source_rel": chunk.get("source_rel", ""),
        "source_layer": chunk.get("source_layer", "original"),
        "title": chunk["title"],
        "ext": chunk.get("ext", ""),
        "chunk_index": chunk["chunk_index"],
        "chunk_type": chunk.get("chunk_type", "text"),
        "char_count": chunk.get("char_count", 0),
        "token_count_est": chunk.get("token_count_est", 0),
        "is_code_block": chunk.get("is_code_block", False),
        "start_pos": chunk.get("start_pos", 0),
        "end_pos": chunk.get("end_pos", 0),
        "headings": json.dumps(headings, ensure_ascii=False) if headings else "[]",
        "heading_path": chunk.get("heading_path", ""),
        "section_level": chunk.get("section_level", 0),
        "summary": chunk.get("summary", ""),
        "questions": json.dumps(questions, ensure_ascii=False) if questions else "[]",
        "has_table": chunk.get("has_table", False),
        "language": chunk.get("language", "unknown"),
        "content_kind": chunk.get("content_kind", "narrative"),
        "chunk_strategy": chunk.get("chunk_strategy", ""),
        "chunk_size": chunk.get("chunk_size", 0),
        "chunk_overlap": chunk.get("chunk_overlap", 0),
        "chunk_hard_limit": chunk.get("chunk_hard_limit", 0),
        "chunk_min_size": chunk.get("chunk_min_size", 0),
        "chunk_overlap_ratio": chunk.get("chunk_overlap_ratio", 0.0),
        "ingest_run_id": chunk.get("ingest_run_id", ""),
        "schema_version": chunk.get("schema_version", ""),
        "quality_flags": json.dumps(chunk.get("quality_flags", {}), ensure_ascii=False),
    }


def _slugify_doc_name(title: str, doc_id: str) -> str:
    stem = Path(title).stem.strip() or "doc"
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._")
    if not safe_stem:
        safe_stem = "doc"
    return f"{safe_stem}__{doc_id[:8]}"


def _build_manifest_record(chunk: dict) -> dict:
    return {
        "id": chunk["chunk_id"],
        "text": chunk["text"],
        "meta": {
            "doc_id": chunk["doc_id"],
            "source": chunk["source"],
            "source_rel": chunk.get("source_rel", ""),
            "source_layer": chunk.get("source_layer", "original"),
            "title": chunk["title"],
            "ext": chunk.get("ext", ""),
            "file_hash": chunk["file_hash"],
            "chunk_index": chunk["chunk_index"],
            "chunk_type": chunk.get("chunk_type", "text"),
            "char_count": chunk.get("char_count", 0),
            "token_count_est": chunk.get("token_count_est", 0),
            "headings": chunk.get("headings", []),
            "heading_path": chunk.get("heading_path", ""),
            "section_level": chunk.get("section_level", 0),
            "summary": chunk.get("summary", ""),
            "questions": chunk.get("questions", []),
            "has_table": chunk.get("has_table", False),
            "language": chunk.get("language", "unknown"),
            "content_kind": chunk.get("content_kind", "narrative"),
            "is_code_block": chunk.get("is_code_block", False),
            "start_pos": chunk.get("start_pos", 0),
            "end_pos": chunk.get("end_pos", 0),
            "chunk_strategy": chunk.get("chunk_strategy", ""),
            "chunk_size": chunk.get("chunk_size", 0),
            "chunk_overlap": chunk.get("chunk_overlap", 0),
            "chunk_hard_limit": chunk.get("chunk_hard_limit", 0),
            "chunk_min_size": chunk.get("chunk_min_size", 0),
            "chunk_overlap_ratio": chunk.get("chunk_overlap_ratio", 0.0),
            "created_at": chunk.get("created_at", ""),
            "ingest_run_id": chunk.get("ingest_run_id", ""),
            "schema_version": chunk.get("schema_version", MANIFEST_SCHEMA_VERSION),
            "quality_flags": chunk.get("quality_flags", {}),
        },
    }


def _build_manifest_summary(records: list[dict]) -> dict:
    total = len(records)
    total_chars = 0
    total_tokens = 0
    with_summary = 0
    with_questions = 0
    flagged_chunks = 0
    too_short = 0
    too_long = 0
    title_only = 0
    by_type: dict[str, int] = {}
    by_strategy: dict[str, int] = {}
    by_source_layer: dict[str, int] = {}

    for record in records:
        meta = record.get("meta", {})
        flags = meta.get("quality_flags", {}) or {}
        chunk_type = meta.get("chunk_type", "unknown")
        strategy = meta.get("chunk_strategy", "unknown")
        source_layer = meta.get("source_layer", "unknown")

        total_chars += int(meta.get("char_count", 0) or 0)
        total_tokens += int(meta.get("token_count_est", 0) or 0)
        by_type[chunk_type] = by_type.get(chunk_type, 0) + 1
        by_strategy[strategy] = by_strategy.get(strategy, 0) + 1
        by_source_layer[source_layer] = by_source_layer.get(source_layer, 0) + 1

        if str(meta.get("summary", "")).strip():
            with_summary += 1
        if len(meta.get("questions", []) or []) > 0:
            with_questions += 1
        if any(bool(v) for v in flags.values()):
            flagged_chunks += 1
        if flags.get("too_short"):
            too_short += 1
        if flags.get("too_long"):
            too_long += 1
        if flags.get("title_only"):
            title_only += 1

    def _ratio(count: int) -> float:
        return round(count / total, 4) if total else 0.0

    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "total_chunks": total,
        "avg_char_count": round(total_chars / total, 2) if total else 0.0,
        "avg_token_count": round(total_tokens / total, 2) if total else 0.0,
        "with_summary": with_summary,
        "without_summary": total - with_summary,
        "with_questions": with_questions,
        "without_questions": total - with_questions,
        "flagged_chunks": flagged_chunks,
        "too_short_chunks": too_short,
        "too_long_chunks": too_long,
        "title_only_chunks": title_only,
        "too_short_ratio": _ratio(too_short),
        "too_long_ratio": _ratio(too_long),
        "title_only_ratio": _ratio(title_only),
        "without_summary_ratio": _ratio(total - with_summary),
        "without_questions_ratio": _ratio(total - with_questions),
        "flagged_ratio": _ratio(flagged_chunks),
        "by_type": by_type,
        "by_strategy": by_strategy,
        "by_source_layer": by_source_layer,
    }


def ingest_directory(data_dir: str | Path, sync_delete: bool = False) -> dict:
    data_path = Path(data_dir)
    if not data_path.exists():
        raise FileNotFoundError(f"Data directory does not exist: {data_path}")

    documents = load_documents(data_path)
    summary = {
        "docs_total": len(documents),
        "docs_new": 0,
        "docs_updated": 0,
        "docs_unchanged": 0,
        "docs_deleted": 0,
        "chunks_added": 0,
        "questions_added": 0,
        "enriched": False,
    }

    chunk_size = get_chunk_size()
    chunk_overlap = get_chunk_overlap()

    client = chromadb.PersistentClient(path=get_chroma_path())
    collection = client.get_or_create_collection(name=get_collection_name())

    # Questions collection for multi-path retrieval
    questions_collection = None
    if get_enrich_enabled():
        questions_collection = client.get_or_create_collection(
            name=get_questions_collection_name()
        )

    active_doc_ids = {doc["doc_id"] for doc in documents}
    if sync_delete:
        existing = collection.get(include=["metadatas"])
        stale_doc_ids = {
            item.get("doc_id")
            for item in (existing.get("metadatas") or [])
            if item and item.get("doc_id") not in active_doc_ids
        }
        for stale_doc_id in stale_doc_ids:
            if stale_doc_id:
                _delete_doc_chunks(collection, stale_doc_id)
                # Also clean up questions collection
                if questions_collection is not None:
                    questions_collection.delete(where={"doc_id": stale_doc_id})
                summary["docs_deleted"] += 1

    pending_chunks: list[dict] = []
    for doc in documents:
        doc_exists, existing_hash = _get_existing_doc_state(collection, doc["doc_id"])
        if not doc_exists:
            summary["docs_new"] += 1
            pending_chunks.extend(
                _build_chunks([doc], chunk_size=chunk_size, overlap=chunk_overlap)
            )
            continue

        if existing_hash == doc["file_hash"]:
            summary["docs_unchanged"] += 1
            continue

        _delete_doc_chunks(collection, doc["doc_id"])
        if questions_collection is not None:
            questions_collection.delete(where={"doc_id": doc["doc_id"]})
        summary["docs_updated"] += 1
        pending_chunks.extend(_build_chunks([doc], chunk_size=chunk_size, overlap=chunk_overlap))

    if not pending_chunks:
        return summary

    # ── LLM Enrichment: generate summary + questions ─────────────────────
    pending_chunks = enrich_chunks(pending_chunks)
    summary["enriched"] = get_enrich_enabled()
    ingest_started_at = datetime.now()
    ingest_run_id = ingest_started_at.strftime("%Y%m%d_%H%M%S")
    created_at = ingest_started_at.isoformat(timespec="seconds")
    chunk_config = {
        "chunk_strategy": get_chunk_strategy(),
        "chunk_size": chunk_size,
        "chunk_overlap": chunk_overlap,
        "chunk_hard_limit": get_chunk_hard_limit(),
        "chunk_min_size": get_chunk_min_size(),
        "chunk_overlap_ratio": get_chunk_overlap_ratio(),
    }
    pending_chunks = _annotate_chunks_for_storage(
        pending_chunks,
        ingest_run_id=ingest_run_id,
        created_at=created_at,
        chunk_config=chunk_config,
    )
    summary["ingest_run_id"] = ingest_run_id
    summary["manifest_schema_version"] = MANIFEST_SCHEMA_VERSION

    # ── Embed original chunk texts ────────────────────────────────────────
    embeddings = _embed_texts([chunk["text"] for chunk in pending_chunks])

    collection.add(
        ids=[chunk["chunk_id"] for chunk in pending_chunks],
        embeddings=embeddings,
        documents=[chunk["text"] for chunk in pending_chunks],
        metadatas=[_build_metadata(chunk) for chunk in pending_chunks],
    )
    summary["chunks_added"] = len(pending_chunks)

    # ── Save human-readable manifest ──────────────────────────────────────
    manifest_path = _save_manifest(pending_chunks, ingest_run_id=ingest_run_id)
    summary["manifest"] = str(manifest_path)
    manifest_summary_path = _save_manifest_summary(
        [_build_manifest_record(chunk) for chunk in pending_chunks],
        ingest_run_id,
        MANIFEST_DIR,
    )
    summary["manifest_summary"] = str(manifest_summary_path)
    manifest_views = _save_manifest_views(pending_chunks, ingest_run_id=ingest_run_id)
    summary["manifest_views"] = manifest_views
    doc_manifest_results = _save_doc_manifests(pending_chunks, ingest_run_id=ingest_run_id)
    summary["doc_manifest_count"] = len(doc_manifest_results)
    summary["doc_manifests_dir"] = str(DOC_MANIFEST_DIR)
    summary["doc_manifests"] = doc_manifest_results
    print(f"[manifest] saved {len(pending_chunks)} chunks -> {manifest_path}")

    # ── Embed hypothetical questions into separate collection ─────────────
    if questions_collection is not None:
        question_items: list[dict] = []
        for chunk in pending_chunks:
            for q_idx, question in enumerate(chunk.get("questions", [])):
                question_items.append({
                    "question_id": f"{chunk['chunk_id']}__q{q_idx}",
                    "question": question,
                    "doc_id": chunk["doc_id"],
                    "chunk_id": chunk["chunk_id"],
                    "source": chunk["source"],
                    "title": chunk["title"],
                    "chunk_index": chunk["chunk_index"],
                })

        if question_items:
            q_embeddings = _embed_texts([q["question"] for q in question_items])
            questions_collection.add(
                ids=[q["question_id"] for q in question_items],
                embeddings=q_embeddings,
                documents=[q["question"] for q in question_items],
                metadatas=[
                    {
                        "doc_id": q["doc_id"],
                        "chunk_id": q["chunk_id"],
                        "source": q["source"],
                        "title": q["title"],
                        "chunk_index": q["chunk_index"],
                    }
                    for q in question_items
                ],
            )
            summary["questions_added"] = len(question_items)

    return summary


# ── Manifest export ─────────────────────────────────────────────────────

MANIFEST_DIR = Path("data/manifest")
DOC_MANIFEST_DIR = MANIFEST_DIR / "by_doc"
MANIFEST_VIEWS_DIR = MANIFEST_DIR / "views"


def _save_doc_manifests(
    chunks: list[dict],
    ingest_run_id: str,
    *,
    output_dir: Path = DOC_MANIFEST_DIR,
) -> list[dict]:
    grouped: dict[str, list[dict]] = {}
    for chunk in chunks:
        grouped.setdefault(chunk["doc_id"], []).append(chunk)

    results: list[dict] = []
    for doc_chunks in grouped.values():
        if not doc_chunks:
            continue

        first = doc_chunks[0]
        doc_slug = _slugify_doc_name(first.get("title", "doc"), first["doc_id"])
        doc_dir = output_dir / doc_slug
        doc_dir.mkdir(parents=True, exist_ok=True)

        manifest_path = _save_manifest(
            doc_chunks,
            ingest_run_id=ingest_run_id,
            output_dir=doc_dir,
        )
        records = [_build_manifest_record(chunk) for chunk in doc_chunks]
        summary_data = _build_manifest_summary(records)
        summary_data.update(
            {
                "doc_id": first["doc_id"],
                "title": first.get("title", ""),
                "source": first.get("source", ""),
                "source_rel": first.get("source_rel", ""),
                "source_layer": first.get("source_layer", "original"),
                "ingest_run_id": ingest_run_id,
                "manifest_file": str(manifest_path),
            }
        )

        summary_archive_path = doc_dir / f"summary_{ingest_run_id}.json"
        summary_latest_path = doc_dir / "summary.json"
        summary_text = json.dumps(summary_data, ensure_ascii=False, indent=2) + "\n"
        summary_archive_path.write_text(summary_text, encoding="utf-8")
        shutil.copy2(summary_archive_path, summary_latest_path)

        results.append(
            {
                "doc_id": first["doc_id"],
                "title": first.get("title", ""),
                "manifest": str(manifest_path),
                "summary": str(summary_archive_path),
                "doc_dir": str(doc_dir),
                "chunk_count": len(doc_chunks),
            }
        )

    return results


def _save_manifest_summary(records: list[dict], ingest_run_id: str, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    summary_archive_path = output_dir / f"summary_{ingest_run_id}.json"
    summary_latest_path = output_dir / "summary.json"
    summary_text = json.dumps(
        _build_manifest_summary(records),
        ensure_ascii=False,
        indent=2,
    ) + "\n"
    summary_archive_path.write_text(summary_text, encoding="utf-8")
    shutil.copy2(summary_archive_path, summary_latest_path)
    return summary_archive_path


def _save_manifest_views(
    chunks: list[dict],
    ingest_run_id: str,
    *,
    output_dir: Path = MANIFEST_VIEWS_DIR,
) -> dict:
    grouped = {
        "original": [chunk for chunk in chunks if chunk.get("source_layer") != "derived"],
        "derived": [chunk for chunk in chunks if chunk.get("source_layer") == "derived"],
    }

    results: dict[str, dict] = {}
    for layer, layer_chunks in grouped.items():
        layer_dir = output_dir / layer
        manifest_path = _save_manifest(
            layer_chunks,
            ingest_run_id=ingest_run_id,
            output_dir=layer_dir,
        )
        records = [_build_manifest_record(chunk) for chunk in layer_chunks]
        summary_path = _save_manifest_summary(records, ingest_run_id, layer_dir)
        results[layer] = {
            "manifest": str(manifest_path),
            "summary": str(summary_path),
            "chunk_count": len(layer_chunks),
            "output_dir": str(layer_dir),
        }

    return results


def _save_manifest(
    chunks: list[dict],
    ingest_run_id: str,
    output_dir: Path = MANIFEST_DIR,
) -> Path:
    """
    Export ingested chunks to a human-readable JSONL manifest.

    Each line is one chunk record:
        {
            "id": "<chunk_id>",
            "text": "<raw text>",
            "meta": {
                "doc_id", "source", "title", "file_hash",
                "chunk_index", "chunk_type", "char_count",
                "headings", "summary", "questions",
                "is_code_block", "created_at"
            }
        }

    Vectors are NOT stored in the manifest (only in Chroma).

    Two files are written:
      - manifest_<ingest_run_id>.jsonl  (archived)
      - latest.jsonl                    (always points to most recent)
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_path = output_dir / f"manifest_{ingest_run_id}.jsonl"
    latest_path = output_dir / "latest.jsonl"

    with open(archive_path, "w", encoding="utf-8") as f:
        for chunk in chunks:
            record = _build_manifest_record(chunk)
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    # Update latest.jsonl
    shutil.copy2(archive_path, latest_path)

    return archive_path
