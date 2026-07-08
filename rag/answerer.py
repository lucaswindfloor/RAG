import re

from openai import OpenAI

from rag.answer_style import wants_detailed_answer
from rag.config import get_chat_config


def _get_chat_client() -> tuple[OpenAI, str]:
    cfg = get_chat_config()
    client = OpenAI(api_key=cfg["api_key"], base_url=cfg["base_url"])
    return client, cfg["model"]


class Answerer:
    def __init__(self, model: str | None = None):
        self.client, default_model = _get_chat_client()
        self.model = model or default_model

    @staticmethod
    def _format_history(history: list[dict] | None) -> str:
        lines: list[str] = []
        for idx, item in enumerate(history or [], start=1):
            role = item.get("role", "")
            content = str(item.get("content", "")).strip()
            if role not in {"user", "assistant"} or not content:
                continue
            speaker = "User" if role == "user" else "Assistant"
            lines.append(f"{idx}. {speaker}: {content}")
        return "\n".join(lines)

    @staticmethod
    def _wants_detailed_answer(query: str) -> bool:
        return wants_detailed_answer(query)

    @staticmethod
    def _extract_answer_composition(content: str, answer_mode: str) -> tuple[str, str]:
        match = re.search(r"(?im)^Answer-Composition:\s*(kb_only|kb_plus_model|model_only)\s*$", content)
        if not match:
            default = "kb_only" if answer_mode == "strict" else "kb_plus_model"
            return content.strip(), default
        cleaned = re.sub(r"(?im)^Answer-Composition:\s*(kb_only|kb_plus_model|model_only)\s*$", "", content).strip()
        return cleaned, match.group(1).lower()

    @staticmethod
    def make_prompt(
        query: str,
        contexts: list[dict],
        retrieval_query: str | None = None,
        history: list[dict] | None = None,
        session_summary: str | None = None,
        memory_summary: str | None = None,
        answer_mode: str = "strict",
    ) -> str:
        context_blocks: list[str] = []
        for idx, item in enumerate(contexts, start=1):
            metadata = item.get("metadata", {})
            source = metadata.get("source", "unknown")
            title = metadata.get("title", "")
            chunk_type = metadata.get("chunk_type", "text")

            # Build enriched header line
            parts = [f"source={source}", f"title={title}", f"type={chunk_type}"]

            # Headings hierarchy (if available)
            headings = metadata.get("headings", [])
            if isinstance(headings, list) and headings:
                heading_str = " > ".join(headings)
                parts.append(f"chapter={heading_str}")

            # Adjacent chunk marker
            if item.get("is_adjacent"):
                offset = item.get("adjacent_offset", 0)
                direction = "prev" if offset < 0 else "next"
                parts.append(f"[{direction}]")

            header = " | ".join(parts)

            # Summary (if available)
            summary = metadata.get("summary", "")
            summary_line = f"\nsummary: {summary}" if summary else ""

            # Matched question (from multi-retrieval)
            matched_q = item.get("matched_question", "")
            question_line = f"\nmatched_question: {matched_q}" if matched_q else ""

            context_blocks.append(
                f"[{idx}] {header}{summary_line}{question_line}\n{item.get('text', '')}"
            )

        context_text = "\n\n".join(context_blocks)
        history_text = Answerer._format_history(history)
        session_summary_block = (
            f"Conversation summary:\n{session_summary}\n\n"
            if session_summary
            else ""
        )
        memory_summary_block = (
            f"Memory summary:\n{memory_summary}\n\n"
            if memory_summary
            else ""
        )
        retrieval_block = (
            f"Resolved retrieval question:\n{retrieval_query}\n\n"
            if retrieval_query and retrieval_query != query
            else ""
        )
        history_block = f"Conversation history:\n{history_text}\n\n" if history_text else ""
        detailed_mode = Answerer._wants_detailed_answer(query)
        if answer_mode == "hybrid":
            if detailed_mode:
                answer_instructions = (
                    "You are a Chinese assistant with optional retrieved context. "
                    "The retrieved context may be fully relevant, partially relevant, or not useful.\n"
                    "The user is asking for a systematic and detailed explanation.\n"
                    "Please answer in Chinese and follow these rules:\n"
                    "1. If the retrieved context directly helps, use it first.\n"
                    "2. If the retrieved context only covers part of the question, first explain the knowledge-base facts, then add your own补充判断.\n"
                    "3. If the retrieved context is not useful, ignore it and answer naturally.\n"
                    "4. Organize the answer with clear sections and sufficient detail.\n"
                    "5. If you mix knowledge-base facts and your own knowledge, clearly distinguish them.\n"
                    "6. Keep the final line as Sources: source1; source2, or Sources: none if no retrieved facts are used.\n"
                    "7. Add one more final line exactly as: Answer-Composition: kb_only | kb_plus_model | model_only\n\n"
                )
            else:
                answer_instructions = (
                    "You are a Chinese assistant with optional retrieved context. "
                    "The retrieved context may be fully relevant, partially relevant, or not useful.\n"
                    "Please answer in Chinese and follow these rules:\n"
                    "1. If the retrieved context directly helps, use it first.\n"
                    "2. If the retrieved context only covers part of the question, answer with retrieved facts first, then add brief supplemental judgement.\n"
                    "3. If the retrieved context is not useful, ignore it and answer naturally.\n"
                    "4. If you use retrieved facts, keep the final line as Sources: source1; source2. Otherwise use Sources: none.\n"
                    "5. Add one more final line exactly as: Answer-Composition: kb_only | kb_plus_model | model_only\n\n"
                )
        elif detailed_mode:
            answer_instructions = (
                "You are a RAG assistant. Answer strictly based on the given context. "
                "Do not add facts beyond the context.\n"
                "The user is asking for a systematic and detailed explanation.\n"
                "Please organize the answer with clear sections in Chinese:\n"
                "1. 先给整体概览。\n"
                "2. 再按主题分点展开，例如：基础介绍、核心功能、使用步骤、模式说明、收费/适用场景、注意事项。\n"
                "3. 尽量覆盖命中上下文中的多个要点，而不是只给两段摘要。\n"
                "4. 如果上下文缺少某个细节，要明确说明“根据当前知识库，未提供该细节”。\n"
                "5. 最后一行保留 Sources: source1; source2\n\n"
            )
        else:
            answer_instructions = (
                "You are a RAG assistant. "
                "Answer strictly based on the given context. "
                "Do not add facts beyond the context.\n"
                "If the context is insufficient, clearly say: I don't know.\n"
                "Format:\n"
                "1. First paragraph: direct conclusion.\n"
                "2. Second paragraph: brief explanation.\n"
                "3. Last line: Sources: source1; source2\n\n"
            )
        return answer_instructions + (
            f"{memory_summary_block}"
            f"{session_summary_block}"
            f"{history_block}"
            f"{retrieval_block}"
            f"Context:\n{context_text}\n\n"
            f"Question:\n{query}"
        )

    def answer(
        self,
        query: str,
        contexts: list[dict],
        retrieval_query: str | None = None,
        history: list[dict] | None = None,
        session_summary: str | None = None,
        memory_summary: str | None = None,
        answer_mode: str = "strict",
    ) -> dict:
        prompt = self.make_prompt(
            query,
            contexts,
            retrieval_query=retrieval_query,
            history=history,
            session_summary=session_summary,
            memory_summary=memory_summary,
            answer_mode=answer_mode,
        )
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": "You are a precise retrieval-augmented assistant."},
                {"role": "user", "content": prompt},
            ],
            stream=False,
        )
        content = response.choices[0].message.content or ""
        content, answer_composition = self._extract_answer_composition(content, answer_mode=answer_mode)
        sources = [] if answer_composition == "model_only" else self._collect_sources(contexts)
        return {
            "answer": content.strip(),
            "sources": sources,
            "retrieved_chunks": contexts,
            "retrieval_query": retrieval_query or query,
            "answer_composition": answer_composition,
            "hybrid_used_sources": answer_composition != "model_only",
            "answer_style": "detailed" if self._wants_detailed_answer(query) else "brief",
        }

    @staticmethod
    def _collect_sources(contexts: list[dict]) -> list[dict]:
        sources: list[dict] = []
        seen: set[tuple[str, str]] = set()
        for item in contexts:
            if item.get("is_adjacent"):
                continue  # Don't list adjacent chunks as primary sources
            metadata = item.get("metadata", {})
            source = metadata.get("source", "unknown")
            title = metadata.get("title", "")
            source_key = (source, title)
            if source_key in seen:
                continue
            seen.add(source_key)
            sources.append({"source": source, "title": title})
        return sources
