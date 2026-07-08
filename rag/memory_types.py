from __future__ import annotations

from typing import Literal, TypedDict


MemoryType = Literal["user_profile", "session_facts", "task_state"]
MemoryScope = Literal["global", "session"]
MemoryStability = Literal["stable", "ephemeral"]
InstructionScope = Literal["default", "current_task", "current_turn"]


class MemoryEntry(TypedDict):
    memory_id: str
    memory_type: MemoryType
    key: str
    value: str
    tags: list[str]
    source: str
    write_reason: str
    confidence: float
    created_at: str
    updated_at: str
    scope: MemoryScope
    stability: MemoryStability
    instruction_scope: InstructionScope
    source_turn: int
    expire_after_turn: int | None


class MemoryRecallResult(TypedDict):
    entries: list[MemoryEntry]
    summary: str


class MemoryBundle(TypedDict):
    recalled: list[MemoryEntry]
    written: list[MemoryEntry]
    recall_summary: str
    written_summary: str
