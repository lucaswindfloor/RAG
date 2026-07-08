import os
from pathlib import Path

from dotenv import load_dotenv


load_dotenv(override=True)


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_EVAL_FILE = PROJECT_ROOT / "eval" / "qa.jsonl"


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def get_chat_config() -> dict:
    return {
        "api_key": _require_env("CHAT_API_KEY"),
        "base_url": _require_env("CHAT_BASE_URL"),
        "model": _require_env("CHAT_MODEL"),
    }


def get_embedding_config() -> dict:
    return {
        "api_key": _require_env("EMBEDDING_API_KEY"),
        "base_url": _require_env("EMBEDDING_BASE_URL"),
        "model": _require_env("EMBEDDING_MODEL"),
    }


def get_collection_name() -> str:
    return os.getenv("CHROMA_COLLECTION", "kb")


def get_chroma_path() -> str:
    return os.getenv("CHROMA_PATH", "./chroma_db")


def get_top_k() -> int:
    return int(os.getenv("RAG_TOP_K", "5"))


def get_candidate_top_k(final_top_k: int | None = None) -> int:
    resolved = final_top_k or get_top_k()
    multiplier = float(os.getenv("RAG_CANDIDATE_K_MULTIPLIER", "2.0"))
    min_extra = int(os.getenv("RAG_CANDIDATE_K_MIN_EXTRA", "2"))
    candidate = max(resolved + min_extra, int(round(resolved * multiplier)))
    return max(resolved, candidate)


def get_chunk_size() -> int:
    return int(os.getenv("CHUNK_SIZE", "800"))


def get_chunk_overlap() -> int:
    return int(os.getenv("CHUNK_OVERLAP", "120"))


def get_chunk_strategy() -> str:
    return os.getenv("CHUNK_STRATEGY", "semantic")


def get_chunk_hard_limit() -> int:
    return int(os.getenv("CHUNK_HARD_LIMIT", "1500"))


def get_chunk_min_size() -> int:
    return int(os.getenv("CHUNK_MIN_SIZE", "100"))


def get_chunk_overlap_ratio() -> float:
    return float(os.getenv("CHUNK_OVERLAP_RATIO", "0.10"))


# ── Metadata Enrichment ────────────────────────────────────────────────────

def get_enrich_enabled() -> bool:
    return os.getenv("ENRICH_ENABLED", "false").lower() in ("true", "1", "yes")


def get_enrich_summary() -> bool:
    return os.getenv("ENRICH_SUMMARY", "false").lower() in ("true", "1", "yes")


def get_enrich_questions() -> bool:
    return os.getenv("ENRICH_QUESTIONS", "false").lower() in ("true", "1", "yes")


def get_enrich_num_questions() -> int:
    return int(os.getenv("ENRICH_NUM_QUESTIONS", "3"))


def get_enrich_batch_size() -> int:
    return int(os.getenv("ENRICH_BATCH_SIZE", "10"))


# ── Retrieval Enhancement ──────────────────────────────────────────────────

def get_adjacent_chunks() -> int:
    return int(os.getenv("ADJACENT_CHUNKS", "0"))


def get_multi_retrieval() -> bool:
    return os.getenv("MULTI_RETRIEVAL", "false").lower() in ("true", "1", "yes")


def get_questions_collection_name() -> str:
    return os.getenv("QUESTIONS_COLLECTION", "kb_questions")
