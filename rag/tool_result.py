from __future__ import annotations

from typing import Any


def tool_success(tool_name: str, input_data: dict[str, Any], data: Any, raw: Any = None) -> dict[str, Any]:
    return {
        "success": True,
        "tool_name": tool_name,
        "input": input_data,
        "data": data,
        "error": None,
        "raw": raw,
    }


def tool_error(tool_name: str, input_data: dict[str, Any], error: str, raw: Any = None) -> dict[str, Any]:
    return {
        "success": False,
        "tool_name": tool_name,
        "input": input_data,
        "data": None,
        "error": error,
        "raw": raw,
    }
