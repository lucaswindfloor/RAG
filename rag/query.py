import re

from openai import OpenAI

from rag.answerer import Answerer
from rag.chat_executor import ChatExecutor
from rag.chat_router import CHAT_INTENT_KEYWORDS, KNOWLEDGE_KEYWORDS, route_message
from rag.chat_session import log_chat_turn, normalize_session_id
from rag.config import get_candidate_top_k, get_chat_config, get_top_k
from rag.context_manager import ContextManager
from rag.memory_extractor import extract_memories
from rag.memory_store import MemoryStore
from rag.query_transform import transform_query
from rag.retriever import VectorRetriever
from rag.tool_executor import ToolExecutor, build_tool_answer


GENERIC_QUERY_TERMS = {
    "什么",
    "怎么",
    "如何",
    "哪些",
    "一下",
    "一个",
    "一些",
    "建议",
    "推荐",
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
    "一下子",
}

OPEN_ENDED_HINTS = (
    "值得",
    "值得吗",
    "好不好",
    "怎么样",
    "适合吗",
    "怎么看",
    "你觉得",
    "看法",
    "建议",
    "推荐",
    "怎么学",
    "如何学",
    "学习路线",
    "学习路径",
)


def _get_chat_client() -> tuple[OpenAI, str]:
    cfg = get_chat_config()
    client = OpenAI(api_key=cfg["api_key"], base_url=cfg["base_url"])
    return client, cfg["model"]


def _extract_query_terms(text: str) -> set[str]:
    parts = re.findall(r"[A-Za-z0-9_+-]{3,}|[\u4e00-\u9fff]{2,}", text.lower())
    return {part for part in parts if part not in GENERIC_QUERY_TERMS}


def _is_retrieval_relevant(question: str, retrieval_query: str, hits: list[dict]) -> tuple[bool, str]:
    if not hits:
        return False, "未召回任何知识块"

    terms = _extract_query_terms(question) | _extract_query_terms(retrieval_query)
    if not terms:
        return True, "问题过于泛化，跳过相关性拦截"

    best_overlap = 0
    top_hit = hits[0]
    for hit in hits[:3]:
        metadata = hit.get("metadata", {}) or {}
        searchable_parts = [
            str(metadata.get("title", "")),
            str(metadata.get("summary", "")),
            str(hit.get("matched_question", "")),
            str(hit.get("text", ""))[:400],
            " ".join(metadata.get("headings", []) or []),
        ]
        searchable_text = " ".join(part.lower() for part in searchable_parts if part)
        overlap = sum(1 for term in terms if term in searchable_text)
        if overlap > best_overlap:
            best_overlap = overlap
            top_hit = hit

    if best_overlap > 0:
        return True, f"命中知识块与问题存在关键词重叠（overlap={best_overlap}）"

    top_title = str((top_hit.get("metadata", {}) or {}).get("title", "")) or "未知文档"
    return False, f"召回了知识块，但与问题缺少明显语义重叠，top_title={top_title}"


def _looks_open_ended(question: str) -> bool:
    lowered = question.lower()
    return any(hint in question or hint in lowered for hint in OPEN_ENDED_HINTS) or any(
        keyword in question for keyword in CHAT_INTENT_KEYWORDS
    )


def _mentions_knowledge_entity(question: str) -> bool:
    lowered = question.lower()
    return any(keyword in lowered for keyword in KNOWLEDGE_KEYWORDS)


def _should_use_hybrid(
    question: str,
    router: dict,
    hits: list[dict],
    is_relevant: bool,
) -> tuple[bool, str]:
    if not hits:
        return False, "知识库未召回内容，不进入 hybrid"

    has_knowledge_entity = _mentions_knowledge_entity(question)
    open_ended = _looks_open_ended(question)

    if has_knowledge_entity and open_ended:
        return True, "问题同时包含知识实体和开放式咨询，使用 hybrid 柔性回答"

    if not is_relevant and has_knowledge_entity and router.get("matched_rule") in {"knowledge_keyword", "llm_router"}:
        return True, "命中了知识实体，但召回相关性偏弱，使用 hybrid 让模型自行取舍检索上下文"

    return False, "当前问题更适合继续走严格 RAG 或直接回退 chat"


def _build_relevance_probe(hits: list[dict], limit: int = 3) -> str:
    lines: list[str] = []
    for idx, hit in enumerate(hits[:limit], start=1):
        metadata = hit.get("metadata", {}) or {}
        title = str(metadata.get("title", "")).strip() or "未知标题"
        summary = str(metadata.get("summary", "")).strip()
        headings = " > ".join(metadata.get("headings", []) or [])
        preview = str(hit.get("text", "")).strip().replace("\n", " ")
        preview = preview[:320]
        parts = [f"[{idx}] title={title}"]
        if headings:
            parts.append(f"headings={headings}")
        if summary:
            parts.append(f"summary={summary}")
        parts.append(f"preview={preview}")
        lines.append(" | ".join(parts))
    return "\n".join(lines)


def _llm_relevance_judge(question: str, retrieval_query: str, hits: list[dict]) -> tuple[bool, str]:
    if not hits:
        return False, "llm_judge: 未召回内容，跳过二次判定"

    prompt = (
        "你是知识库检索相关性裁判。请判断这些召回结果，是否包含回答用户问题所需的信息。"
        "请重点参考 retrieval_query，它比原始问题更适合检索。"
        "如果召回结果至少能支持回答问题的关键事实，就判定 relevant=true。"
        "如果召回结果虽然提到同一实体，但不足以支撑回答关键问题，就判定 relevant=false。"
        "严格输出 JSON，不要输出其他内容。\n\n"
        f"用户原问题:\n{question}\n\n"
        f"检索用问题:\n{retrieval_query}\n\n"
        f"召回结果:\n{_build_relevance_probe(hits)}\n\n"
        '输出格式: {"relevant": true, "reason": "..."}'
    )
    try:
        client, model = _get_chat_client()
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "你是检索相关性裁判，严格输出 JSON。"},
                {"role": "user", "content": prompt},
            ],
            stream=False,
            temperature=0.1,
        )
        raw = response.choices[0].message.content or ""
        text = raw.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text)
        import json

        parsed = json.loads(text)
        relevant = bool(parsed.get("relevant", False))
        reason = str(parsed.get("reason", "")).strip() or "LLM 二次判定完成"
        return relevant, f"llm_judge: {reason}"
    except Exception as exc:
        return False, f"llm_judge_error: {exc.__class__.__name__}"


def ask_question(
    question: str,
    top_k: int | None = None,
    history: list[dict] | None = None,
    session_id: str | None = None,
) -> dict:
    resolved_session_id = normalize_session_id(session_id)
    current_turn = len(history or []) + 1
    resolved_final_prompt_k = top_k or get_top_k()
    resolved_candidate_k = get_candidate_top_k(resolved_final_prompt_k)
    executor = ChatExecutor()
    context_manager = ContextManager()
    memory_store = MemoryStore()
    recalled_memory = memory_store.recall(
        session_id=resolved_session_id,
        question=question,
        current_turn=current_turn,
    )
    router = route_message(question, history=history)
    mode = router["mode"]

    if mode == "tool_call":
        tool_plan = router.get("tool_plan") or {}
        tool_name = str(tool_plan.get("tool_name", "")).strip()
        tool_args = tool_plan.get("args", {}) or {}
        tool_executor = ToolExecutor()
        tool_result = tool_executor.execute(tool_name=tool_name, args=tool_args)
        result = {
            "mode": "tool_call",
            "answer": build_tool_answer(tool_result),
            "answer_style": "brief",
            "answer_composition": "tool_only",
            "hybrid_used_sources": False,
            "sources": [],
            "retrieved_chunks": [],
            "retrieval_query": question,
            "query_transform": {
                "original_question": question,
                "retrieval_query": question,
                "rewritten": False,
                "used_history": False,
                "history_messages": 0,
                "reason": "tool_mode_no_rag",
            },
            "router": router,
            "relevance_decision": "not_applicable",
            "relevance_reason": "tool_call 分支未进行知识库检索",
            "relevance_guard": "not_applicable",
            "context_plan": {
                "policy": "tool_call",
                "question_type": "tool",
                "used_session_summary": False,
                "session_summary": "",
                "selected_history_ids": [],
                "dropped_history_ids": [],
                "selected_chunk_ids": [],
                "dropped_chunk_ids": [],
                "selected_chunk_titles": [],
                "candidate_chunk_count": 0,
                "selected_chunk_count": 0,
                "final_prompt_k": 0,
                "history_budget_chars": 0,
                "retrieval_budget_chars": 0,
            },
            "tool_result": tool_result,
            "tool_name": tool_name,
            "tool_success": bool(tool_result.get("success")),
        }
        written_memory = memory_store.write(
            session_id=resolved_session_id,
            entries=extract_memories(
                question=question,
                result=result,
                retrieval_query=result.get("retrieval_query"),
                store=memory_store,
                current_turn=current_turn,
            ),
        )
        result["memory"] = memory_store.build_bundle(
            recalled=recalled_memory["entries"],
            written=written_memory,
        )
        result["session"] = log_chat_turn(
            session_id=resolved_session_id,
            question=question,
            history=history,
            top_k=resolved_final_prompt_k,
            result=result,
        )
        return result

    if mode == "chat":
        context_result = context_manager.prepare(
            question=question,
            mode="chat",
            history=history if router.get("need_history") else None,
            final_prompt_k=resolved_final_prompt_k,
        )
        result = executor.answer(
            question,
            history=context_result["selected_history"],
            session_summary=context_result["context_plan"].get("session_summary", ""),
            memory_summary=recalled_memory["summary"],
        )
        result["mode"] = "chat"
        result["router"] = router
        result["relevance_decision"] = "not_applicable"
        result["relevance_reason"] = "chat 分支未进行知识库检索"
        result["relevance_guard"] = "not_applicable"
        result["context_plan"] = context_result["context_plan"]
        written_memory = memory_store.write(
            session_id=resolved_session_id,
            entries=extract_memories(
                question=question,
                result=result,
                retrieval_query=result.get("retrieval_query"),
                store=memory_store,
                current_turn=current_turn,
            ),
        )
        result["memory"] = memory_store.build_bundle(
            recalled=recalled_memory["entries"],
            written=written_memory,
        )
        result["session"] = log_chat_turn(
            session_id=resolved_session_id,
            question=question,
            history=history,
            top_k=resolved_final_prompt_k,
            result=result,
        )
        return result

    query_transform = transform_query(question, history=history if router.get("need_query_transform") else None)
    retrieval_query = query_transform["retrieval_query"]
    retriever = VectorRetriever(top_k=resolved_candidate_k)
    hits = retriever.retrieve(retrieval_query)
    is_relevant, relevance_reason = _is_retrieval_relevant(question, retrieval_query, hits)
    relevance_guard = "keyword_overlap"

    if hits and not is_relevant:
        llm_relevant, llm_reason = _llm_relevance_judge(question, retrieval_query, hits)
        if llm_relevant:
            is_relevant = True
            relevance_reason = f"{relevance_reason}；{llm_reason}"
            relevance_guard = "llm_second_pass"
        else:
            relevance_reason = f"{relevance_reason}；{llm_reason}"
            relevance_guard = "llm_second_fail"

    should_use_hybrid, hybrid_reason = _should_use_hybrid(question, router, hits, is_relevant)

    if not hits:
        context_result = context_manager.prepare(
            question=question,
            mode="chat",
            history=history if router.get("need_history") else None,
            retrieval_query=retrieval_query,
            final_prompt_k=resolved_final_prompt_k,
        )
        result = executor.answer(
            question,
            history=context_result["selected_history"],
            session_summary=context_result["context_plan"].get("session_summary", ""),
            memory_summary=recalled_memory["summary"],
        )
        result["mode"] = "chat"
        result["router"] = router
        result["retrieval_query"] = retrieval_query
        result["query_transform"] = query_transform
        result["relevance_decision"] = "fail"
        result["relevance_reason"] = relevance_reason
        result["relevance_guard"] = relevance_guard
        result["fallback"] = {
            "triggered": True,
            "from_mode": "rag_global",
            "reason": "知识库未召回任何内容，回退到普通聊天",
            "probe_reason": relevance_reason,
        }
        result["context_plan"] = context_result["context_plan"]
        written_memory = memory_store.write(
            session_id=resolved_session_id,
            entries=extract_memories(
                question=question,
                result=result,
                retrieval_query=retrieval_query,
                store=memory_store,
                current_turn=current_turn,
            ),
        )
        result["memory"] = memory_store.build_bundle(
            recalled=recalled_memory["entries"],
            written=written_memory,
        )
        result["session"] = log_chat_turn(
            session_id=resolved_session_id,
            question=question,
            history=history,
            top_k=resolved_final_prompt_k,
            result=result,
        )
        return result

    if should_use_hybrid:
        context_result = context_manager.prepare(
            question=question,
            mode="hybrid",
            history=history if router.get("need_history") else None,
            retrieved_chunks=hits,
            retrieval_query=retrieval_query,
            final_prompt_k=resolved_final_prompt_k,
        )
        answerer = Answerer()
        result = answerer.answer(
            question,
            context_result["selected_chunks"],
            retrieval_query=retrieval_query,
            history=context_result["selected_history"],
            session_summary=context_result["context_plan"].get("session_summary", ""),
            memory_summary=recalled_memory["summary"],
            answer_mode="hybrid",
        )
        result["mode"] = "hybrid"
        result["router"] = router
        result["query_transform"] = query_transform
        result["relevance_decision"] = "pass" if is_relevant else "weak_pass"
        result["relevance_reason"] = relevance_reason
        result["relevance_guard"] = relevance_guard
        result["hybrid_reason"] = hybrid_reason
        result["context_plan"] = context_result["context_plan"]
        written_memory = memory_store.write(
            session_id=resolved_session_id,
            entries=extract_memories(
                question=question,
                result=result,
                retrieval_query=retrieval_query,
                store=memory_store,
                current_turn=current_turn,
            ),
        )
        result["memory"] = memory_store.build_bundle(
            recalled=recalled_memory["entries"],
            written=written_memory,
        )
        result["session"] = log_chat_turn(
            session_id=resolved_session_id,
            question=question,
            history=history,
            top_k=resolved_final_prompt_k,
            result=result,
        )
        return result

    if not is_relevant:
        context_result = context_manager.prepare(
            question=question,
            mode="chat",
            history=history if router.get("need_history") else None,
            retrieval_query=retrieval_query,
            final_prompt_k=resolved_final_prompt_k,
        )
        result = executor.answer(
            question,
            history=context_result["selected_history"],
            session_summary=context_result["context_plan"].get("session_summary", ""),
            memory_summary=recalled_memory["summary"],
        )
        result["mode"] = "chat"
        result["router"] = router
        result["retrieval_query"] = retrieval_query
        result["query_transform"] = query_transform
        result["relevance_decision"] = "fail"
        result["relevance_reason"] = relevance_reason
        result["relevance_guard"] = relevance_guard
        result["fallback"] = {
            "triggered": True,
            "from_mode": "rag_global",
            "reason": "知识库召回结果与问题关联较弱，回退到普通聊天",
            "probe_reason": relevance_reason,
            "candidate_titles": [
                str((hit.get("metadata", {}) or {}).get("title", ""))
                for hit in hits[:3]
                if str((hit.get("metadata", {}) or {}).get("title", ""))
            ],
        }
        result["context_plan"] = context_result["context_plan"]
        written_memory = memory_store.write(
            session_id=resolved_session_id,
            entries=extract_memories(
                question=question,
                result=result,
                retrieval_query=retrieval_query,
                store=memory_store,
                current_turn=current_turn,
            ),
        )
        result["memory"] = memory_store.build_bundle(
            recalled=recalled_memory["entries"],
            written=written_memory,
        )
        result["session"] = log_chat_turn(
            session_id=resolved_session_id,
            question=question,
            history=history,
            top_k=resolved_final_prompt_k,
            result=result,
        )
        return result

    context_result = context_manager.prepare(
        question=question,
        mode="rag_global",
        history=history if router.get("need_history") else None,
        retrieved_chunks=hits,
        retrieval_query=retrieval_query,
        final_prompt_k=resolved_final_prompt_k,
    )
    answerer = Answerer()
    result = answerer.answer(
        question,
        context_result["selected_chunks"],
        retrieval_query=retrieval_query,
        history=context_result["selected_history"],
        session_summary=context_result["context_plan"].get("session_summary", ""),
        memory_summary=recalled_memory["summary"],
    )
    result["mode"] = "rag_global"
    result["router"] = router
    result["query_transform"] = query_transform
    result["relevance_decision"] = "pass"
    result["relevance_reason"] = relevance_reason
    result["relevance_guard"] = relevance_guard
    result["context_plan"] = context_result["context_plan"]
    written_memory = memory_store.write(
        session_id=resolved_session_id,
        entries=extract_memories(
            question=question,
            result=result,
            retrieval_query=retrieval_query,
            store=memory_store,
            current_turn=current_turn,
        ),
    )
    result["memory"] = memory_store.build_bundle(
        recalled=recalled_memory["entries"],
        written=written_memory,
    )
    result["session"] = log_chat_turn(
        session_id=resolved_session_id,
        question=question,
        history=history,
        top_k=resolved_final_prompt_k,
        result=result,
    )
    return result
