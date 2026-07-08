from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import cast
from uuid import uuid4

from rag.config import PROJECT_ROOT
from rag.memory_types import (
    InstructionScope,
    MemoryBundle,
    MemoryEntry,
    MemoryRecallResult,
    MemoryScope,
    MemoryStability,
    MemoryType,
)


MEMORY_DIR = PROJECT_ROOT / "eval" / "memory"
SESSION_MEMORY_DIR = MEMORY_DIR / "sessions"
GLOBAL_PROFILE_FILE = MEMORY_DIR / "user_profile.json"


GENERIC_MEMORY_TERMS = {
    "什么",
    "怎么",
    "如何",
    "一下",
    "问题",
    "内容",
    "系统",
    "详细",
    "继续",
    "当前",
}


def _extract_terms(text: str) -> set[str]:
    parts = re.findall(r"[A-Za-z0-9_+-]{3,}|[\u4e00-\u9fff]{2,}", text.lower())
    return {part for part in parts if part not in GENERIC_MEMORY_TERMS}


def _normalize_tags(tags: list[str] | tuple[str, ...] | set[str] | None) -> list[str]:
    seen: set[str] = set()
    normalized: list[str] = []
    for item in tags or []:
        value = str(item).strip().lower()
        if not value or value in seen:
            continue
        seen.add(value)
        normalized.append(value)
    return normalized


class MemoryStore:
    def __init__(self) -> None:
        MEMORY_DIR.mkdir(parents=True, exist_ok=True)
        SESSION_MEMORY_DIR.mkdir(parents=True, exist_ok=True)

    def recall(self, *, session_id: str, question: str, current_turn: int, limit: int = 6) -> MemoryRecallResult:
        entries = self._load_global_profile_entries() + self._load_session_entries(session_id)
        if not entries:
            return {"entries": [], "summary": ""}

        active_entries = [entry for entry in entries if not self._is_expired(entry, current_turn=current_turn)]
        if not active_entries:
            return {"entries": [], "summary": ""}

        question_terms = _extract_terms(question)
        scored: list[tuple[float, MemoryEntry]] = []
        for entry in active_entries:
            overlap = self._entry_overlap(question_terms, entry)
            score = self._score_entry(
                entry,
                overlap=overlap,
                question_terms=question_terms,
                current_turn=current_turn,
            )
            if self._should_include_in_recall(
                entry,
                overlap=overlap,
                score=score,
                current_turn=current_turn,
            ):
                scored.append((score, entry))

        if not scored:
            scored = [
                (
                    0.2 if entry["memory_type"] == "user_profile" else 0.05 if entry.get("instruction_scope") != "default" else 0.0,
                    entry,
                )
                for entry in active_entries
            ]

        selected = [entry for _, entry in sorted(scored, key=lambda item: item[0], reverse=True)[:limit] if _]
        if not selected:
            return {"entries": [], "summary": ""}

        return {"entries": selected, "summary": self._summarize(selected)}

    def write(self, *, session_id: str, entries: list[MemoryEntry]) -> list[MemoryEntry]:
        if not entries:
            return []

        global_entries = self._load_global_profile_entries()
        session_entries = self._load_session_entries(session_id)
        written: list[MemoryEntry] = []

        for entry in entries:
            if entry["memory_type"] == "user_profile":
                self._upsert(global_entries, entry)
            else:
                self._upsert(session_entries, entry)
            written.append(entry)

        self._save_global_profile_entries(global_entries)
        self._save_session_entries(session_id, session_entries)
        return written

    def build_bundle(self, *, recalled: list[MemoryEntry], written: list[MemoryEntry]) -> MemoryBundle:
        return {
            "recalled": recalled,
            "written": written,
            "recall_summary": self._summarize(recalled),
            "written_summary": self._summarize(written),
        }

    def make_entry(
        self,
        *,
        memory_type: MemoryType,
        key: str,
        value: str,
        tags: list[str] | None = None,
        source: str,
        write_reason: str = "manual_entry",
        confidence: float = 0.7,
        scope: MemoryScope = "session",
        stability: MemoryStability = "ephemeral",
        instruction_scope: InstructionScope = "default",
        source_turn: int = 0,
        expire_after_turn: int | None = None,
    ) -> MemoryEntry:
        now = datetime.now().isoformat(timespec="seconds")
        return {
            "memory_id": f"mem_{uuid4().hex[:10]}",
            "memory_type": memory_type,
            "key": key,
            "value": value,
            "tags": _normalize_tags(tags),
            "source": source,
            "write_reason": write_reason,
            "confidence": round(confidence, 2),
            "created_at": now,
            "updated_at": now,
            "scope": scope,
            "stability": stability,
            "instruction_scope": instruction_scope,
            "source_turn": source_turn,
            "expire_after_turn": expire_after_turn,
        }

    def _session_file(self, session_id: str) -> Path:
        return SESSION_MEMORY_DIR / f"{session_id}.json"

    def _load_global_profile_entries(self) -> list[MemoryEntry]:
        if not GLOBAL_PROFILE_FILE.exists():
            return []
        data = json.loads(GLOBAL_PROFILE_FILE.read_text(encoding="utf-8"))
        entries = [self._normalize_entry(item) for item in data.get("entries", [])]
        return cast(list[MemoryEntry], entries)

    def _save_global_profile_entries(self, entries: list[MemoryEntry]) -> None:
        payload = {
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "entries": entries,
        }
        GLOBAL_PROFILE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def _load_session_entries(self, session_id: str) -> list[MemoryEntry]:
        path = self._session_file(session_id)
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = [self._normalize_entry(item) for item in data.get("entries", [])]
        return cast(list[MemoryEntry], entries)

    def _save_session_entries(self, session_id: str, entries: list[MemoryEntry]) -> None:
        path = self._session_file(session_id)
        payload = {
            "session_id": session_id,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "entries": entries,
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    @staticmethod
    def _upsert(bucket: list[MemoryEntry], incoming: MemoryEntry) -> None:
        for idx, existing in enumerate(bucket):
            if existing["memory_type"] == incoming["memory_type"] and existing["key"] == incoming["key"]:
                updated = dict(existing)
                updated["value"] = incoming["value"]
                updated["tags"] = _normalize_tags([*existing.get("tags", []), *incoming.get("tags", [])])
                updated["source"] = incoming["source"]
                updated["write_reason"] = incoming.get("write_reason", "") or existing.get("write_reason", "")
                updated["confidence"] = max(existing["confidence"], incoming["confidence"])
                updated["updated_at"] = incoming["updated_at"]
                updated["scope"] = incoming["scope"]
                updated["stability"] = incoming["stability"]
                updated["instruction_scope"] = incoming["instruction_scope"]
                updated["source_turn"] = incoming["source_turn"]
                updated["expire_after_turn"] = incoming["expire_after_turn"]
                bucket[idx] = cast(MemoryEntry, updated)
                return
        bucket.append(incoming)

    @staticmethod
    def _normalize_entry(raw: dict) -> MemoryEntry:
        memory_type = str(raw.get("memory_type", "session_facts"))
        scope = str(raw.get("scope", "global" if memory_type == "user_profile" else "session"))
        stability = str(raw.get("stability", "stable" if memory_type == "user_profile" else "ephemeral"))
        tags_raw = raw.get("tags", [])
        if isinstance(tags_raw, str):
            tags = _normalize_tags(tags_raw.split(","))
        else:
            tags = _normalize_tags(cast(list[str] | tuple[str, ...] | set[str] | None, tags_raw))
        return cast(
            MemoryEntry,
            {
                "memory_id": str(raw.get("memory_id", f"mem_{uuid4().hex[:10]}")),
                "memory_type": cast(MemoryType, memory_type),
                "key": str(raw.get("key", "")),
                "value": str(raw.get("value", "")),
                "tags": tags,
                "source": str(raw.get("source", "")),
                "write_reason": str(raw.get("write_reason", "legacy_entry")),
                "confidence": float(raw.get("confidence", 0.5)),
                "created_at": str(raw.get("created_at", datetime.now().isoformat(timespec="seconds"))),
                "updated_at": str(raw.get("updated_at", datetime.now().isoformat(timespec="seconds"))),
                "scope": cast(MemoryScope, scope),
                "stability": cast(MemoryStability, stability),
                "instruction_scope": cast(InstructionScope, str(raw.get("instruction_scope", "default"))),
                "source_turn": int(raw.get("source_turn", 0) or 0),
                "expire_after_turn": (
                    int(raw["expire_after_turn"])
                    if raw.get("expire_after_turn") is not None
                    else None
                ),
            },
        )

    @staticmethod
    def _entry_overlap(question_terms: set[str], entry: MemoryEntry) -> int:
        haystack = " ".join(
            [
                entry["key"],
                entry["value"],
                entry["source"],
                " ".join(entry.get("tags", [])),
            ]
        ).lower()
        return sum(1 for term in question_terms if term in haystack)

    @staticmethod
    def _is_expired(entry: MemoryEntry, *, current_turn: int) -> bool:
        expire_after_turn = entry.get("expire_after_turn")
        return bool(expire_after_turn is not None and current_turn > expire_after_turn)

    @staticmethod
    def _score_entry(
        entry: MemoryEntry,
        *,
        overlap: int,
        question_terms: set[str],
        current_turn: int,
    ) -> float:
        age = max(0, current_turn - int(entry.get("source_turn", 0) or 0))
        if entry["memory_type"] == "user_profile":
            base = 2.0 if entry.get("stability") == "stable" else 0.8
        elif entry["memory_type"] == "task_state":
            base = 2.4
        else:
            base = 1.4

        if entry.get("instruction_scope") == "current_turn":
            base += 1.6
        elif entry.get("instruction_scope") == "current_task":
            base += 1.0

        if entry.get("tags") and overlap > 0:
            base += 0.35

        if entry.get("stability") == "ephemeral":
            base -= min(age * 0.35, 1.8)
        else:
            base -= min(age * 0.05, 0.5)

        if entry.get("instruction_scope") == "current_turn" and age > 1:
            base -= min(age * 0.8, 2.8)
        elif entry.get("instruction_scope") == "current_task" and age > 3:
            base -= min((age - 3) * 0.45, 1.6)

        if overlap == 0 and entry["memory_type"] != "user_profile" and age > 2:
            base -= 0.8
        if overlap == 0 and entry.get("instruction_scope") == "default" and entry["memory_type"] == "session_facts":
            base -= 0.6

        return base + overlap * 2.5 + min(float(entry.get("confidence", 0.0)) * 0.2, 0.2) + (
            0.2 if question_terms else 0.0
        )

    @staticmethod
    def _should_include_in_recall(
        entry: MemoryEntry,
        *,
        overlap: int,
        score: float,
        current_turn: int,
    ) -> bool:
        age = max(0, current_turn - int(entry.get("source_turn", 0) or 0))
        if entry["memory_type"] == "user_profile":
            return score >= 0.35
        if entry.get("instruction_scope") == "current_turn":
            return age <= 1 and score >= 0.4
        if entry.get("instruction_scope") == "current_task":
            return (overlap > 0 and score >= 0.5) or (age <= 3 and score >= 1.0)
        return overlap > 0 or score >= 1.25

    @staticmethod
    def _summarize(entries: list[MemoryEntry]) -> str:
        if not entries:
            return ""
        parts: list[str] = []
        for entry in entries[:5]:
            label = {
                "user_profile": "用户偏好",
                "session_facts": "会话事实",
                "task_state": "任务状态",
            }.get(entry["memory_type"], "记忆")
            scope = {
                "default": "",
                "current_task": "（当前任务）",
                "current_turn": "（本轮）",
            }.get(entry.get("instruction_scope", "default"), "")
            parts.append(f"{label}{scope}：{entry['key']}={entry['value']}")
        return "；".join(parts)
