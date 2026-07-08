from __future__ import annotations

from typing import Any

from rag.config import get_search_config, get_tool_flags
from rag.tools.calculator_tool import CalculatorTool
from rag.tools.search_tool import SearchTool
from rag.tools.weather_tool import WeatherTool


class ToolExecutor:
    def __init__(self) -> None:
        flags = get_tool_flags()
        self.enable_calculator = bool(flags["enable_calculator"])
        self.enable_weather = bool(flags["enable_weather"])
        self.enable_search = bool(flags["enable_search"])

        self.calculator_tool = CalculatorTool()
        self.weather_tool = WeatherTool()
        self.search_tool = SearchTool(get_search_config())

    def execute(self, tool_name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        normalized_args = args or {}
        if tool_name == "calculator":
            if not self.enable_calculator:
                return {
                    "success": False,
                    "tool_name": "calculate",
                    "input": normalized_args,
                    "data": None,
                    "error": "计算器工具当前未启用",
                    "raw": None,
                }
            return self.calculator_tool.calculate(expression=str(normalized_args.get("expression", "")))

        if tool_name == "weather":
            if not self.enable_weather:
                return {
                    "success": False,
                    "tool_name": "weather_query",
                    "input": normalized_args,
                    "data": None,
                    "error": "天气工具当前未启用",
                    "raw": None,
                }
            return self.weather_tool.weather_query(city=str(normalized_args.get("city", "")))

        if tool_name == "search":
            if not self.enable_search:
                return {
                    "success": False,
                    "tool_name": "web_search",
                    "input": normalized_args,
                    "data": None,
                    "error": "联网搜索工具当前未启用",
                    "raw": None,
                }
            return self.search_tool.web_search(query=str(normalized_args.get("query", "")))

        return {
            "success": False,
            "tool_name": tool_name,
            "input": normalized_args,
            "data": None,
            "error": f"不支持的工具：{tool_name}",
            "raw": None,
        }


def build_tool_answer(tool_result: dict[str, Any]) -> str:
    if not tool_result.get("success"):
        error = str(tool_result.get("error", "")).strip() or "工具执行失败"
        if str(tool_result.get("tool_name", "")) == "web_search":
            if error.startswith("联网搜索暂时不可用"):
                return error
            return f"联网搜索暂时不可用：{error}"
        return error

    tool_name = str(tool_result.get("tool_name", ""))
    data = tool_result.get("data") or {}

    if tool_name == "calculate":
        return f"结果是 {data.get('result')}。"

    if tool_name == "weather_query":
        city = data.get("city") or (tool_result.get("input") or {}).get("city") or "该城市"
        current = data.get("current") or {}
        temperature = current.get("temperature_c")
        weather_text = current.get("weather_text") or "未知天气"
        suggestions = data.get("suggestions") or {}
        clothing = suggestions.get("clothing")
        if clothing:
            return f"{city}当前 {temperature}°C，{weather_text}。{clothing}"
        return f"{city}当前 {temperature}°C，{weather_text}。"

    if tool_name == "web_search":
        items = data.get("items") or []
        if not items:
            return "没有找到相关搜索结果。"
        titles = [str(item.get("title", "")).strip() for item in items[:3] if str(item.get("title", "")).strip()]
        summary = "；".join(titles) if titles else "已找到相关搜索结果"
        provider = str(data.get("provider", "")).strip()
        provider_suffix = f"（provider={provider}）" if provider else ""
        return f"我找到了 {data.get('result_count', len(items))} 条相关结果{provider_suffix}，重点包括：{summary}。"

    return "工具执行完成。"
