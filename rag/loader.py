import hashlib
from pathlib import Path


SUPPORTED_SUFFIXES = {".md", ".txt"}
DERIVED_DEBUG_DIRS = {"chunks"}


class TextLoader:
    def load(self, path: Path) -> list[dict]:
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            return []

        doc_id = hashlib.sha256(str(path.resolve()).encode("utf-8")).hexdigest()
        file_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return [
            {
                "doc_id": doc_id,
                "path": str(path.resolve()),
                "title": path.name,
                "text": text,
                "file_hash": file_hash,
            }
        ]


def _is_derived_debug_doc(path: Path, data_dir: Path) -> bool:
    try:
        relative_parts = path.resolve().relative_to(data_dir.resolve()).parts
    except ValueError:
        return False
    return bool(relative_parts) and relative_parts[0] in DERIVED_DEBUG_DIRS


def load_documents(data_dir: Path, *, include_derived_debug_docs: bool = False) -> list[dict]:
    loader = TextLoader()
    documents: list[dict] = []

    # Files in data/ directory are uploaded via webapp, which ensures UTF-8 encoding.
    # We can safely use rglob to scan all files. By default, skip generated
    # debug artifacts such as data/chunks/, so preview outputs do not enter
    # the formal ingestion pipeline.
    for path in sorted(data_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        if not include_derived_debug_docs and _is_derived_debug_doc(path, data_dir):
            continue
        try:
            documents.extend(loader.load(path))
        except (UnicodeDecodeError, UnicodeEncodeError) as e:
            print(f"Warning: Skipping file with encoding issue: {path.name} - {e}")

    return documents
