from __future__ import annotations

import re
from html import unescape
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import requests

from rag.tool_result import tool_error, tool_success


def _clean_text(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip().strip("`").strip()
    return value


def _strip_html_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", unescape(text)).strip()


def _resolve_duckduckgo_link(link: str) -> str:
    parsed = urlparse(link)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        uddg = parse_qs(parsed.query).get("uddg", [])
        if uddg:
            return unquote(uddg[0])
    if link.startswith("//"):
        return f"https:{link}"
    return link


def _normalize_exception_message(exc: Exception) -> str:
    raw = str(exc).strip()
    lowered = raw.lower()
    if isinstance(exc, ModuleNotFoundError):
        return "搜索依赖未安装，请执行 `python -m pip install google-search-results`。"
    if "10053" in raw or "connection aborted" in lowered:
        return "网络连接被中止，可能被本机网络、代理或安全软件拦截。"
    if "timed out" in lowered or "timeout" in lowered:
        return "搜索请求超时，当前网络状态不稳定。"
    if "proxy" in lowered:
        return "搜索请求受代理配置影响，请检查网络代理。"
    return raw or exc.__class__.__name__


def _dedupe_messages(messages: list[str]) -> list[str]:
    seen: list[str] = []
    for message in messages:
        normalized = message.strip()
        if not normalized or normalized in seen:
            continue
        seen.append(normalized)
    return seen


class SearchTool:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def _search_via_serpapi(self, params: dict[str, Any], final_max: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        attempts: list[str] = []
        retries = max(1, int(self.config.get("retry_count", 2)))
        params = dict(params)
        params["output"] = "json"

        for _ in range(retries):
            try:
                from serpapi import GoogleSearch

                results = GoogleSearch(params).get_dict()
                if results.get("error"):
                    attempts.append(f"SerpApi: {results['error']}")
                    continue
                organic = results.get("organic_results", [])
                items = []
                for item in organic[:final_max]:
                    items.append(
                        {
                            "title": _clean_text(item.get("title")),
                            "link": _clean_text(item.get("link")),
                            "snippet": _clean_text(item.get("snippet")),
                            "source": _clean_text(item.get("source")) or "serpapi",
                            "position": item.get("position"),
                        }
                    )
                return items, {"provider": "serpapi", "response": results, "attempts": attempts}
            except Exception as exc:
                attempts.append(f"SerpApi: {_normalize_exception_message(exc)}")

        attempts = _dedupe_messages(attempts)
        raise RuntimeError("；".join(attempts) or "SerpApi 请求失败")

    def _search_via_duckduckgo(self, query: str, final_max: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        timeout = max(3, int(self.config.get("timeout_sec", 12)))
        response = requests.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            timeout=timeout,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/126.0 Safari/537.36"
                )
            },
        )
        response.raise_for_status()
        html = response.text

        link_matches = re.findall(
            r'<a[^>]*class="[^"]*result__a[^"]*"[^>]*href="(?P<link>[^"]+)"[^>]*>(?P<title>.*?)</a>',
            html,
            flags=re.IGNORECASE | re.DOTALL,
        )
        snippet_matches = re.findall(
            r'<a[^>]*class="[^"]*result__snippet[^"]*"[^>]*>(?P<snippet>.*?)</a>|'
            r'<div[^>]*class="[^"]*result__snippet[^"]*"[^>]*>(?P<snippet_div>.*?)</div>',
            html,
            flags=re.IGNORECASE | re.DOTALL,
        )

        items = []
        for idx, match in enumerate(link_matches[:final_max], start=1):
            link, title_html = match
            snippet_html = ""
            if idx - 1 < len(snippet_matches):
                snippet_html = snippet_matches[idx - 1][0] or snippet_matches[idx - 1][1]
            title = _strip_html_tags(title_html)
            snippet = _strip_html_tags(snippet_html)
            items.append(
                {
                    "title": title,
                    "link": _resolve_duckduckgo_link(link),
                    "snippet": snippet,
                    "source": "duckduckgo",
                    "position": idx,
                }
            )

        if not items:
            raise RuntimeError("DuckDuckGo 未返回可解析的搜索结果")

        return items, {"provider": "duckduckgo_html", "result_count": len(items)}

    def web_search(
        self,
        query: str,
        location: str | None = None,
        hl: str | None = None,
        gl: str | None = None,
        max_results: int | None = None,
    ) -> dict[str, Any]:
        input_data = {
            "query": query,
            "location": location,
            "hl": hl,
            "gl": gl,
            "max_results": max_results,
        }

        if not query.strip():
            return tool_error("web_search", input_data, "搜索词不能为空")

        if not self.config.get("api_key"):
            if not self.config.get("enable_ddg_fallback", True):
                return tool_error("web_search", input_data, "未配置 SERPAPI_API_KEY")

        params = {
            "q": query,
            "location": location or self.config.get("location", ""),
            "hl": hl or self.config.get("hl", "en"),
            "gl": gl or self.config.get("gl", "us"),
            "google_domain": self.config.get("google_domain", "google.com"),
            "api_key": self.config.get("api_key", ""),
        }

        configured_max = int(self.config.get("max_results", 5))
        final_max = min(max_results or configured_max, configured_max)
        attempts: list[str] = []

        if self.config.get("api_key"):
            try:
                items, raw = self._search_via_serpapi(params, final_max)
                return tool_success(
                    "web_search",
                    input_data,
                    data={
                        "query": query,
                        "provider": "serpapi",
                        "result_count": len(items),
                        "items": items,
                    },
                    raw=raw,
                )
            except Exception as exc:
                attempts.append(_normalize_exception_message(exc))

        if self.config.get("enable_ddg_fallback", True):
            try:
                items, raw = self._search_via_duckduckgo(query, final_max)
                return tool_success(
                    "web_search",
                    input_data,
                    data={
                        "query": query,
                        "provider": "duckduckgo_html",
                        "result_count": len(items),
                        "items": items,
                    },
                    raw={
                        "fallback": True,
                        "attempts": attempts,
                        "provider_result": raw,
                    },
                )
            except Exception as exc:
                attempts.append(f"DuckDuckGo: {_normalize_exception_message(exc)}")

        attempts = _dedupe_messages(attempts)
        error_message = "联网搜索暂时不可用"
        if attempts:
            error_message = f"{error_message}：{'；'.join(attempts)}"
        return tool_error(
            "web_search",
            input_data,
            error_message,
            raw={"attempts": attempts},
        )
