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


def get_search_config() -> dict:
    return {
        "api_key": os.getenv("SERPAPI_API_KEY", "").strip(),
        "location": os.getenv("SEARCH_DEFAULT_LOCATION", "").strip().strip('"'),
        "hl": os.getenv("SEARCH_DEFAULT_HL", "en").strip(),
        "gl": os.getenv("SEARCH_DEFAULT_GL", "us").strip(),
        "google_domain": os.getenv("SEARCH_GOOGLE_DOMAIN", "google.com").strip(),
        "max_results": int(os.getenv("SEARCH_MAX_RESULTS", "5")),
        "timeout_sec": int(os.getenv("SEARCH_TIMEOUT_SEC", "12")),
        "retry_count": int(os.getenv("SEARCH_RETRY_COUNT", "2")),
        "enable_ddg_fallback": os.getenv("SEARCH_ENABLE_DDG_FALLBACK", "true").lower() in ("true", "1", "yes"),
    }


def get_tool_flags() -> dict:
    return {
        "enable_search": os.getenv("TOOLS_ENABLE_SEARCH", "true").lower() in ("true", "1", "yes"),
        "enable_weather": os.getenv("TOOLS_ENABLE_WEATHER", "true").lower() in ("true", "1", "yes"),
        "enable_calculator": os.getenv("TOOLS_ENABLE_CALCULATOR", "true").lower() in ("true", "1", "yes"),
        "enable_mysql": os.getenv("TOOLS_ENABLE_MYSQL", "false").lower() in ("true", "1", "yes"),
    }


def get_mysql_config() -> dict:
    return {
        "host": os.getenv("MYSQL_HOST", "127.0.0.1").strip(),
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER", "root").strip(),
        "password": os.getenv("MYSQL_PASSWORD", ""),
        "database": os.getenv("MYSQL_DATABASE", "").strip(),
        "connect_timeout": int(os.getenv("MYSQL_CONNECT_TIMEOUT", "5")),
        "read_timeout": int(os.getenv("MYSQL_READ_TIMEOUT", "10")),
        "max_rows": int(os.getenv("MYSQL_MAX_ROWS", "50")),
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
