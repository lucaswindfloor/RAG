"""
Markdown-aware chunking strategies for RAG systems.
Supports both fixed-window and semantic chunking based on document structure.
"""

import re
from dataclasses import dataclass, field
from typing import Literal, Tuple


@dataclass
class Chunk:
    """Represents a single text chunk with metadata."""
    text: str
    start_pos: int
    end_pos: int
    chunk_index: int
    # Markdown-specific metadata
    headings: list[str] = field(default_factory=list)  # Hierarchical headings
    is_code_block: bool = False
    chunk_type: str = "text"  # text, code, or table
    char_count: int = 0
    
    def __post_init__(self):
        self.char_count = len(self.text)


class MarkdownChunker:
    """
    Smart chunking for Markdown documents.
    
    Uses a line-by-line scanning approach with header_stack tracking
    (inspired by LangChain's MarkdownHeaderTextSplitter), combined with
    chunk_size control, table awareness, and code block integrity.
    
    Strategies:
    1. Heading-based: Split at heading boundaries with header_stack context
    2. Paragraph-based: Keep paragraphs together
    3. Fixed-window: Fallback for non-Markdown or very long sections
    """
    
    # Minimum content chars for a standalone chunk; below this, merge with neighbor
    MIN_CHUNK_CHARS = 50
    
    def __init__(
        self,
        chunk_size: int = 800,
        overlap: int = 120,
        strategy: Literal["heading", "paragraph", "fixed", "semantic"] = "semantic",
        hard_limit: int = 1500,
        min_size: int = 100,
        overlap_ratio: float = 0.10,
    ):
        self.chunk_size = chunk_size
        self.overlap = overlap
        self.strategy = strategy
        self.hard_limit = hard_limit
        self.min_size = min_size
        self.overlap_ratio = overlap_ratio
    
    def split_markdown(self, text: str, title: str = "") -> list[Chunk]:
        """
        Split Markdown text into semantic chunks.
        
        Args:
            text: The markdown content
            title: Document title (used as implicit H0)
            
        Returns:
            List of Chunk objects with metadata
        """
        if not text.strip():
            return []
        
        if self.strategy == "semantic":
            return self._split_semantic(text, title)
        elif self.strategy == "heading":
            return self._split_by_headings(text, title)
        elif self.strategy == "paragraph":
            return self._split_by_paragraphs(text)
        else:
            return self._split_fixed_window(text)
    
    # ── Heading-based splitting (core algorithm) ──────────────────────
    
    def _split_by_headings(self, text: str, title: str = "") -> list[Chunk]:
        """
        Split markdown by heading hierarchy using line-by-line scanning.
        
        Algorithm (3 phases):
        1. Parse: scan lines → build sections with header_stack context
        2. Merge: merge header-only sections into their first child
        3. Build: create final chunks with size control & table awareness
        """
        sections = self._parse_sections(text)
        
        if not sections:
            return self._split_by_paragraphs(text)
        
        # Merge tiny / header-only sections into children
        sections = self._merge_sections(sections)
        
        # Build final chunks with size control
        return self._build_chunks(sections)
    
    def _parse_sections(self, text: str) -> list[dict]:
        """
        Phase 1: Line-by-line scan to parse document into sections.
        Each section has a header_stack (hierarchical headings) and content.
        """
        lines = text.split('\n')
        sections = []
        header_stack: list[dict] = []  # [{level, text, full_line}]
        current_content_lines: list[str] = []
        in_code_block = False
        code_fence = ""
        char_pos = 0
        section_start = 0
        
        for line in lines:
            stripped = line.strip()
            
            # ── Code block detection ──
            if not in_code_block:
                if stripped.startswith('```') and stripped.count('```') == 1:
                    in_code_block = True
                    code_fence = '```'
                elif stripped.startswith('~~~') and stripped.count('~~~') == 1:
                    in_code_block = True
                    code_fence = '~~~'
            elif stripped.startswith(code_fence):
                in_code_block = False
                code_fence = ""
            
            if in_code_block:
                current_content_lines.append(line)
                char_pos += len(line) + 1
                continue
            
            # ── Header detection ──
            header_match = re.match(r'^(#{1,6})\s+(.+)$', stripped)
            
            if header_match:
                level = len(header_match.group(1))
                heading_text = header_match.group(2).strip()
                full_line = stripped
                
                # Flush accumulated content as a section
                content = '\n'.join(current_content_lines).strip()
                if content:
                    sections.append({
                        'header_stack': [h.copy() for h in header_stack],
                        'content': content,
                        'start_pos': section_start,
                        'end_pos': char_pos,
                    })
                current_content_lines = []
                
                # Update header stack: pop same or higher level
                while header_stack and header_stack[-1]['level'] >= level:
                    header_stack.pop()
                
                header_stack.append({
                    'level': level,
                    'text': heading_text,
                    'full_line': full_line,
                })
                section_start = char_pos
                char_pos += len(line) + 1
                continue
            
            current_content_lines.append(line)
            char_pos += len(line) + 1
        
        # Flush last section
        content = '\n'.join(current_content_lines).strip()
        if content:
            sections.append({
                'header_stack': [h.copy() for h in header_stack],
                'content': content,
                'start_pos': section_start,
                'end_pos': char_pos,
            })
        
        return sections
    
    def _merge_sections(self, sections: list[dict]) -> list[dict]:
        """
        Phase 2: Merge header-only or very short sections into their
        first child section. This eliminates empty heading chunks like
        '## 三、Cursor 免费与收费区别及充值' (22 chars, no body).
        """
        if len(sections) <= 1:
            return sections
        
        merged = []
        i = 0
        while i < len(sections):
            sec = sections[i]
            content_len = len(sec['content'])
            
            # Check if this is a header-only / tiny section that should merge
            # into the next section
            is_tiny = content_len < self.MIN_CHUNK_CHARS
            is_parent_of_next = (
                i + 1 < len(sections)
                and len(sections[i + 1]['header_stack']) > len(sec['header_stack'])
            )
            
            if is_tiny and is_parent_of_next:
                # This section is a parent header with no real content.
                # Prepend its header line + content into the first child section.
                child = sections[i + 1]
                # Build the prefix: header line + any content
                prefix_parts = []
                for h in sec['header_stack']:
                    if h not in child['header_stack']:
                        prefix_parts.append(h['full_line'])
                if sec['content']:
                    prefix_parts.append(sec['content'])
                
                if prefix_parts:
                    child['content'] = '\n\n'.join(prefix_parts) + '\n\n' + child['content']
                    child['start_pos'] = sec['start_pos']
                
                # Skip this section, child will be processed next iteration
                i += 1
                continue
            
            merged.append(sec)
            i += 1
        
        return merged
    
    def _build_chunks(self, sections: list[dict]) -> list[Chunk]:
        """
        Phase 3: Build final chunks from sections.
        - Small sections → one chunk
        - Large sections → sub-split with paragraph & table awareness
        """
        chunks: list[Chunk] = []
        chunk_idx = 0
        
        for section in sections:
            heading_hierarchy = [
                f"{'#' * h['level']} {h['text']}" for h in section['header_stack']
            ]
            
            content = section['content']
            content_len = len(content)
            
            if content_len <= self.chunk_size:
                # Section fits in one chunk
                chunks.append(Chunk(
                    text=content,
                    start_pos=section['start_pos'],
                    end_pos=section['end_pos'],
                    chunk_index=chunk_idx,
                    headings=heading_hierarchy,
                    is_code_block=self._is_code_block(content),
                ))
                chunk_idx += 1
            else:
                # Section too large, need to sub-split
                sub_chunks = self._sub_split_section(
                    section, heading_hierarchy, chunk_idx
                )
                chunks.extend(sub_chunks)
                chunk_idx += len(sub_chunks)
        
        return chunks
    
    def _sub_split_section(
        self, section: dict, heading_hierarchy: list[str], start_idx: int
    ) -> list[Chunk]:
        """
        Sub-split a large section into smaller chunks.
        Respects paragraph boundaries and table integrity.
        Adds heading context to each sub-chunk.
        """
        content = section['content']
        
        # Extract leading heading line(s) from content for context prefix
        heading_prefix = self._extract_heading_prefix(content)
        body = content[len(heading_prefix):].lstrip('\n') if heading_prefix else content
        
        # Split body into blocks (paragraphs, tables, code blocks)
        blocks = self._split_into_blocks(body)
        
        chunks: list[Chunk] = []
        current_lines: list[str] = []
        current_length = 0
        sub_idx = 0
        base_pos = section['start_pos']
        
        # Budget = chunk_size minus heading prefix overhead
        prefix_text = heading_prefix + '\n\n' if heading_prefix else ''
        budget = self.chunk_size - len(prefix_text)
        
        for block in blocks:
            block_len = len(block)
            
            # If this single block (e.g. a table) exceeds budget
            if block_len > budget and not current_lines:
                # Large block: split at paragraph boundaries within it
                large_chunks = self._split_large_block(block, budget)
                for part in large_chunks:
                    ctx = heading_prefix if sub_idx == 0 else (
                        f"{heading_prefix} (continued)" if heading_prefix else ''
                    )
                    text = f"{ctx}\n\n{part}" if ctx else part
                    chunks.append(Chunk(
                        text=text,
                        start_pos=base_pos,
                        end_pos=base_pos + len(text),
                        chunk_index=start_idx + sub_idx,
                        headings=heading_hierarchy,
                        is_code_block=self._is_code_block(part),
                    ))
                    sub_idx += 1
                    base_pos += len(text)
                continue
            
            # If adding this block exceeds budget, flush current
            if current_length + block_len + 1 > budget and current_lines:
                combined = '\n'.join(current_lines)
                ctx = heading_prefix if sub_idx == 0 else (
                    f"{heading_prefix} (continued)" if heading_prefix else ''
                )
                text = f"{ctx}\n\n{combined}" if ctx else combined
                chunks.append(Chunk(
                    text=text,
                    start_pos=base_pos,
                    end_pos=base_pos + len(text),
                    chunk_index=start_idx + sub_idx,
                    headings=heading_hierarchy,
                    is_code_block=self._is_code_block(combined),
                ))
                sub_idx += 1
                base_pos += len(text) - (self.overlap if self.overlap < len(text) else 0)
                
                # Overlap: keep tail of previous chunk
                if self.overlap > 0 and current_lines:
                    overlap_text = '\n'.join(current_lines)
                    if len(overlap_text) > self.overlap:
                        overlap_text = overlap_text[-self.overlap:]
                    current_lines = [overlap_text]
                    current_length = len(overlap_text)
                else:
                    current_lines = []
                    current_length = 0
            
            current_lines.append(block)
            current_length += block_len + 1  # +1 for \n
        
        # Flush remaining
        if current_lines:
            combined = '\n'.join(current_lines)
            ctx = heading_prefix if sub_idx == 0 else (
                f"{heading_prefix} (continued)" if heading_prefix else ''
            )
            text = f"{ctx}\n\n{combined}" if ctx else combined
            chunks.append(Chunk(
                text=text,
                start_pos=base_pos,
                end_pos=section['end_pos'],
                chunk_index=start_idx + sub_idx,
                headings=heading_hierarchy,
                is_code_block=self._is_code_block(combined),
            ))
        
        return chunks
    
    # ── Block-level helpers ───────────────────────────────────────────
    
    def _extract_heading_prefix(self, content: str) -> str:
        """Extract leading heading line(s) from content."""
        lines = content.split('\n')
        heading_lines = []
        for line in lines:
            if re.match(r'^#{1,6}\s+', line.strip()):
                heading_lines.append(line.strip())
            else:
                break
        return '\n'.join(heading_lines) if heading_lines else ''
    
    def _split_into_blocks(self, text: str) -> list[str]:
        """
        Split text into semantic blocks: paragraphs, tables, code blocks.
        Tables are kept as single blocks (not split mid-table).
        """
        blocks: list[str] = []
        current_block_lines: list[str] = []
        in_code_block = False
        in_table = False
        
        for line in text.split('\n'):
            stripped = line.strip()
            
            # Code block boundaries
            if stripped.startswith('```') or stripped.startswith('~~~'):
                if in_code_block:
                    # End of code block
                    current_block_lines.append(line)
                    blocks.append('\n'.join(current_block_lines))
                    current_block_lines = []
                    in_code_block = False
                    continue
                else:
                    # Start of code block: flush current paragraph
                    if current_block_lines:
                        blocks.append('\n'.join(current_block_lines))
                        current_block_lines = []
                    current_block_lines.append(line)
                    in_code_block = True
                    continue
            
            if in_code_block:
                current_block_lines.append(line)
                continue
            
            # Table detection (lines starting with |)
            is_table_line = stripped.startswith('|') and '|' in stripped[1:]
            
            if is_table_line and not in_table:
                # Entering table: flush paragraph
                if current_block_lines:
                    blocks.append('\n'.join(current_block_lines))
                    current_block_lines = []
                in_table = True
            elif not is_table_line and in_table:
                # Leaving table: flush table block
                if current_block_lines:
                    blocks.append('\n'.join(current_block_lines))
                    current_block_lines = []
                in_table = False
            
            # Empty line = paragraph boundary (but not inside tables)
            if not stripped and not in_table:
                if current_block_lines:
                    blocks.append('\n'.join(current_block_lines))
                    current_block_lines = []
                continue
            
            current_block_lines.append(line)
        
        # Flush remaining
        if current_block_lines:
            blocks.append('\n'.join(current_block_lines))
        
        return [b.strip() for b in blocks if b.strip()]
    
    def _split_large_block(self, block: str, budget: int) -> list[str]:
        """
        Split a block that exceeds budget.
        For tables: split at row boundaries, keeping header row.
        For text: split at paragraph boundaries.
        """
        lines = block.split('\n')
        
        # Check if it's a table
        if any(l.strip().startswith('|') for l in lines[:3]):
            return self._split_table_block(lines, budget)
        
        # Otherwise split at paragraph boundaries
        return self._split_at_paragraphs(block, budget)
    
    def _split_table_block(self, lines: list[str], budget: int) -> list[str]:
        """
        Split a markdown table at row boundaries.
        Always includes the header row + separator row in each part.
        """
        if len(lines) < 3:
            return ['\n'.join(lines)]
        
        # Header = first two lines (header row + separator row)
        header_rows = lines[:2]
        data_rows = lines[2:]
        
        parts: list[str] = []
        current_rows = list(header_rows)
        current_len = sum(len(r) + 1 for r in current_rows)
        
        for row in data_rows:
            row_len = len(row) + 1
            if current_len + row_len > budget and len(current_rows) > 2:
                parts.append('\n'.join(current_rows))
                current_rows = list(header_rows)  # Re-include header
                current_len = sum(len(r) + 1 for r in current_rows)
            
            current_rows.append(row)
            current_len += row_len
        
        if len(current_rows) > 2:  # More than just header
            parts.append('\n'.join(current_rows))
        
        return parts if parts else ['\n'.join(lines)]
    
    def _split_at_paragraphs(self, text: str, budget: int) -> list[str]:
        """Split text at paragraph boundaries to fit within budget."""
        paragraphs = re.split(r'\n\n+', text)
        parts: list[str] = []
        current_parts: list[str] = []
        current_len = 0
        
        for para in paragraphs:
            para = para.strip()
            if not para:
                continue
            para_len = len(para) + 2  # +2 for \n\n
            
            if current_len + para_len > budget and current_parts:
                parts.append('\n\n'.join(current_parts))
                current_parts = []
                current_len = 0
            
            current_parts.append(para)
            current_len += para_len
        
        if current_parts:
            parts.append('\n\n'.join(current_parts))
        
        return parts if parts else [text]
    
    def _split_by_paragraphs(self, text: str) -> list[Chunk]:
        """
        Split by paragraphs, combining small ones until reaching chunk_size.
        """
        # Split by double newline (paragraphs)
        paragraphs = re.split(r'\n\n+', text)
        paragraphs = [p.strip() for p in paragraphs if p.strip()]
        
        chunks = []
        current_chunk = []
        current_length = 0
        chunk_idx = 0
        start_pos = 0
        
        for para in paragraphs:
            para_len = len(para)
            
            # If adding this paragraph exceeds chunk_size
            if current_length + para_len > self.chunk_size and current_chunk:
                # Save current chunk
                combined = '\n\n'.join(current_chunk)
                chunks.append(Chunk(
                    text=combined,
                    start_pos=start_pos,
                    end_pos=start_pos + len(combined),
                    chunk_index=chunk_idx,
                    headings=[],
                    is_code_block=self._is_code_block(combined)
                ))
                
                # Start new chunk with overlap
                if self.overlap > 0 and current_chunk:
                    # Take last part of previous chunk as overlap
                    last_para = current_chunk[-1]
                    if len(last_para) <= self.overlap:
                        current_chunk = [last_para, para]
                        start_pos = start_pos + len(combined) - len(last_para)
                    else:
                        current_chunk = [para]
                        start_pos = start_pos + len(combined) - self.overlap
                else:
                    current_chunk = [para]
                    start_pos = start_pos + len(combined)
                
                current_length = sum(len(p) for p in current_chunk)
                chunk_idx += 1
            else:
                current_chunk.append(para)
                current_length += para_len + 2  # +2 for \n\n
        
        # Don't forget the last chunk
        if current_chunk:
            combined = '\n\n'.join(current_chunk)
            chunks.append(Chunk(
                text=combined,
                start_pos=start_pos,
                end_pos=start_pos + len(combined),
                chunk_index=chunk_idx,
                headings=[],
                is_code_block=self._is_code_block(combined)
            ))
        
        return chunks
    
    def _split_fixed_window(self, text: str) -> list[Chunk]:
        """
        Simple fixed-window chunking (original behavior).
        Used as fallback or for non-Markdown text.
        """
        clean_text = text.strip()
        if not clean_text:
            return []
        
        if self.overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        
        chunks = []
        start = 0
        step = self.chunk_size - self.overlap
        min_tail_size = max(80, self.chunk_size // 5)
        
        while start < len(clean_text):
            end = start + self.chunk_size
            if end >= len(clean_text):
                piece = clean_text[start:].strip()
                if piece and (len(piece) >= min_tail_size or not chunks):
                    chunks.append(Chunk(
                        text=piece,
                        start_pos=start,
                        end_pos=len(clean_text),
                        chunk_index=len(chunks),
                        headings=[],
                        is_code_block=self._is_code_block(piece)
                    ))
                break
            
            piece = clean_text[start:end].strip()
            if piece:
                chunks.append(Chunk(
                    text=piece,
                    start_pos=start,
                    end_pos=end,
                    chunk_index=len(chunks),
                    headings=[],
                    is_code_block=self._is_code_block(piece)
                ))
            start += step
        
        return chunks
    
    def _is_code_block(self, text: str) -> bool:
        """Check if text contains code blocks."""
        return bool(re.search(r'```[\s\S]*?```', text))
    
    def get_preview(self, text: str, title: str = "", max_chunks: int = 10) -> dict:
        """
        Get a preview of how the text will be chunked.
        
        Returns:
            Dictionary with chunk statistics and sample chunks
        """
        chunks = self.split_markdown(text, title)
        
        # Calculate statistics
        stats = {
            'total_chunks': len(chunks),
            'avg_chunk_size': sum(c.char_count for c in chunks) / len(chunks) if chunks else 0,
            'min_chunk_size': min((c.char_count for c in chunks), default=0),
            'max_chunk_size': max((c.char_count for c in chunks), default=0),
            'chunks_with_headings': sum(1 for c in chunks if c.headings),
            'chunks_with_code': sum(1 for c in chunks if c.is_code_block),
        }
        
        # Sample chunks for preview
        sample_chunks = []
        for chunk in chunks[:max_chunks]:
            sample_chunks.append({
                'index': chunk.chunk_index,
                'text': chunk.text[:300] + '...' if len(chunk.text) > 300 else chunk.text,
                'char_count': chunk.char_count,
                'headings': chunk.headings,
                'is_code_block': chunk.is_code_block,
                'start_pos': chunk.start_pos,
                'end_pos': chunk.end_pos,
            })
        
        return {
            'stats': stats,
            'chunks': sample_chunks,
            'strategy': self.strategy,
            'parameters': {
                'chunk_size': self.chunk_size,
                'overlap': self.overlap
            }
        }

    # ── Semantic splitting (v9-inspired) ────────────────────────────────

    def _split_semantic(self, text: str, title: str = "") -> list[Chunk]:
        """
        Semantic Markdown splitter inspired by v9.

        Design goal: each chunk is a "minimal complete unit that can answer a
        user's question".  Features:
          - H1 = document title, not a topic boundary (topics start at H2)
          - Code block nesting depth tracking (inner ``` won't break blocks)
          - Table extraction as separate chunk_type
          - Sentence / list boundary detection for soft-limit splits
          - Small-chunk merging to avoid fragments
          - Topic-aware semantic overlap with [前文衔接] markers
        """
        lines = text.split("\n")
        raw_chunks: list[dict] = []  # [{content, chunk_type, header_stack, start_pos, end_pos}]
        current_segments: list[tuple[str, int, int]] = []
        header_stack: list[Tuple[int, str]] = []  # (level, title_text)

        code_block_depth = 0
        code_block_segments: list[tuple[str, int, int]] = []
        char_pos = 0

        def _get_metadata() -> dict:
            return {f"H{level}": t for level, t in header_stack}

        def _get_headings_list() -> list[str]:
            return [f"{'#' * lv} {t}" for lv, t in header_stack]

        def _segments_to_span(segments: list[tuple[str, int, int]]) -> tuple[str, int, int]:
            raw_text = "\n".join(line for line, _, _ in segments)
            content = raw_text.strip()
            if not content:
                return "", 0, 0

            first_start = segments[0][1]
            last_end = segments[-1][2]
            leading_trim = len(raw_text) - len(raw_text.lstrip())
            trailing_trim = len(raw_text) - len(raw_text.rstrip())
            start_pos = first_start + leading_trim
            end_pos = last_end - trailing_trim
            if end_pos < start_pos:
                end_pos = start_pos
            return content, start_pos, end_pos

        def _append_raw_chunk(
            segments: list[tuple[str, int, int]],
            *,
            chunk_type: str,
        ) -> None:
            content, start_pos, end_pos = _segments_to_span(segments)
            if not content:
                return

            raw_chunks.append({
                "content": content,
                "chunk_type": chunk_type,
                "header_stack": list(header_stack),
                "headings": _get_headings_list(),
                "metadata": _get_metadata(),
                "start_pos": start_pos,
                "end_pos": end_pos,
            })

        def _flush_text():
            if not current_segments:
                return
            _append_raw_chunk(current_segments, chunk_type="text")
            current_segments.clear()

        i = 0
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            line_start = char_pos
            line_end = line_start + len(line)
            line_break_len = 1 if i < len(lines) - 1 else 0

            # ── Inside a code block ──
            if code_block_depth > 0:
                code_block_segments.append((line, line_start, line_end))
                if stripped.startswith("```"):
                    code_block_depth -= 1
                    if code_block_depth == 0:
                        _flush_text()
                        _append_raw_chunk(code_block_segments, chunk_type="code")
                        code_block_segments.clear()
                char_pos += len(line) + line_break_len
                i += 1
                continue

            # ── Code block start ──
            if stripped.startswith("```"):
                _flush_text()
                code_block_segments = [(line, line_start, line_end)]
                code_block_depth = 1
                char_pos += len(line) + line_break_len
                i += 1
                continue

            # ── Skip blank lines and horizontal rules ──
            if not stripped or stripped == "---" or stripped.startswith("------"):
                char_pos += len(line) + line_break_len
                i += 1
                continue

            # ── Table detection ──
            if "|" in stripped and i + 1 < len(lines) and "---" in lines[i + 1]:
                _flush_text()
                table_segments: list[tuple[str, int, int]] = []
                while i < len(lines) and "|" in lines[i]:
                    table_line = lines[i]
                    table_start = char_pos
                    table_end = table_start + len(table_line)
                    table_segments.append((table_line, table_start, table_end))
                    table_break_len = 1 if i < len(lines) - 1 else 0
                    char_pos += len(table_line) + table_break_len
                    i += 1
                _append_raw_chunk(table_segments, chunk_type="table")
                continue

            # ── Heading detection ──
            heading_match = re.match(r'^(#{1,6})\s+(.+)$', stripped)
            if heading_match:
                level = len(heading_match.group(1))
                heading_text = heading_match.group(2).strip()

                # Always flush BEFORE updating header stack so that
                # accumulated content stays tagged with its own heading,
                # not the new one.
                _flush_text()

                # Update header stack: pop same or higher level
                while header_stack and header_stack[-1][0] >= level:
                    header_stack.pop()
                header_stack.append((level, heading_text))

                char_pos += len(line) + line_break_len
                i += 1
                continue

            # ── Regular text line ──
            current_segments.append((line, line_start, line_end))
            char_pos += len(line) + line_break_len

            # Check if we should split at a semantic boundary
            current_text = "\n".join(segment[0] for segment in current_segments)
            if len(current_text) > self.chunk_size:
                boundary = self._find_semantic_boundary([segment[0] for segment in current_segments])
                if boundary > 0:
                    _append_raw_chunk(current_segments[:boundary], chunk_type="text")
                    current_segments = current_segments[boundary:]

            i += 1

        # Flush remaining text
        _flush_text()

        # ── Post-processing: merge small chunks & add overlap ──
        raw_chunks = self._merge_small_semantic_chunks(raw_chunks)
        raw_chunks = self._add_semantic_overlap(raw_chunks)

        # ── Convert to Chunk dataclass list ──
        chunks: list[Chunk] = []
        for idx, rc in enumerate(raw_chunks):
            chunks.append(Chunk(
                text=rc["content"],
                start_pos=rc.get("start_pos", 0),
                end_pos=rc.get("end_pos", len(rc["content"])),
                chunk_index=idx,
                headings=rc.get("headings", []),
                is_code_block=(rc["chunk_type"] == "code"),
                chunk_type=rc["chunk_type"],
            ))

        return chunks

    def _find_semantic_boundary(self, lines: list[str]) -> int:
        """Find the last semantic boundary (sentence end, list item, blank line)."""
        for i in range(len(lines) - 1, 0, -1):
            line = lines[i].strip()
            if not line:
                return i + 1
            if re.match(r'^[\s]*[-*+\d][\.\)][\s]', line):
                return i
            if line.endswith(("。", "！", "？", ".", "!", "?")):
                return i + 1
        return len(lines) // 2

    def _merge_small_semantic_chunks(self, raw_chunks: list[dict]) -> list[dict]:
        """Merge small chunks into neighbors on the same topic (avoid fragments)."""
        if not raw_chunks:
            return raw_chunks

        def _get_h2(rc: dict) -> str:
            """Get the H2-level heading as the topic identifier."""
            meta = rc.get("metadata", {})
            return meta.get("H2", "")

        def _get_title(rc: dict) -> str:
            meta = rc.get("metadata", {})
            if not meta:
                return ""
            max_level = max(
                (int(k.replace("H", "")) for k in meta if k.startswith("H")),
                default=0,
            )
            return meta.get(f"H{max_level}", "") if max_level else ""

        changed = True
        while changed:
            changed = False
            result = [raw_chunks[0]]
            for rc in raw_chunks[1:]:
                prev = result[-1]
                # Same topic: share the same H2 parent heading
                same_section = _get_h2(prev) == _get_h2(rc) and _get_h2(prev) != ""
                same_topic = same_section or (_get_title(prev) == _get_title(rc))
                within_limit = len(prev["content"]) + len(rc["content"]) <= self.hard_limit
                prev_too_small = len(prev["content"]) < self.min_size
                curr_is_text = rc["chunk_type"] == "text"
                curr_too_small = len(rc["content"]) < self.min_size

                # Merge conditions:
                # 1. Previous chunk is text and too small → absorb current
                # 2. Current chunk is text and too small → absorb into previous
                should_merge = (
                    same_topic
                    and within_limit
                    and curr_is_text
                    and (
                        (prev["chunk_type"] == "text" and prev_too_small)
                        or curr_too_small
                    )
                )

                if should_merge:
                    prev["content"] += "\n\n" + rc["content"]
                    prev["headings"] = rc.get("headings", prev["headings"])
                    prev["start_pos"] = min(
                        prev.get("start_pos", 0),
                        rc.get("start_pos", prev.get("start_pos", 0)),
                    )
                    prev["end_pos"] = max(
                        prev.get("end_pos", 0),
                        rc.get("end_pos", prev.get("end_pos", 0)),
                    )
                    # If prev was a table/code but absorbed text, keep original type
                    # unless prev was text and now has mixed content
                    changed = True
                else:
                    result.append(rc)
            raw_chunks = result

        return raw_chunks

    def _add_semantic_overlap(self, raw_chunks: list[dict]) -> list[dict]:
        """
        Add topic-aware overlap: only between consecutive text chunks on the
        same topic.  Uses [前文衔接] / [当前内容] markers for clarity.
        """
        if len(raw_chunks) <= 1:
            return raw_chunks

        def _get_title(rc: dict) -> str:
            meta = rc.get("metadata", {})
            if not meta:
                return ""
            max_level = max(
                (int(k.replace("H", "")) for k in meta if k.startswith("H")),
                default=0,
            )
            return meta.get(f"H{max_level}", "") if max_level else ""

        overlap_size = int(self.chunk_size * self.overlap_ratio)

        for i in range(1, len(raw_chunks)):
            prev, curr = raw_chunks[i - 1], raw_chunks[i]

            if _get_title(prev) != _get_title(curr):
                continue
            if prev["chunk_type"] != "text" or curr["chunk_type"] != "text":
                continue

            max_ol = min(overlap_size, len(prev["content"]) // 3)
            if max_ol <= 10:
                continue

            tail = prev["content"][-max_ol:]
            boundaries = [tail.rfind("\n\n"), tail.rfind("。"), tail.rfind(". ")]
            best = max(boundaries)
            overlap = tail[best:].strip() if best > 0 else tail.strip()

            if overlap and len(overlap) > 10:
                overlap_start = max(
                    prev.get("end_pos", 0) - len(overlap),
                    prev.get("start_pos", 0),
                )
                curr["content"] = (
                    f"[前文衔接]\n{overlap}\n\n[当前内容]\n{curr['content']}"
                )
                curr["metadata"]["overlap"] = len(overlap)
                curr["start_pos"] = min(curr.get("start_pos", overlap_start), overlap_start)

        return raw_chunks

    def get_semantic_stats(self, chunks: list[Chunk]) -> dict:
        """Compute statistics for semantic chunks."""
        lengths = [c.char_count for c in chunks]
        by_type: dict[str, int] = {}
        for c in chunks:
            by_type[c.chunk_type] = by_type.get(c.chunk_type, 0) + 1

        return {
            "total": len(chunks),
            "chunk_types": by_type,
            "avg_size": round(sum(lengths) / len(lengths), 1) if lengths else 0,
            "max_size": max(lengths) if lengths else 0,
            "min_size": min(lengths) if lengths else 0,
            "small": sum(1 for c in chunks if c.char_count < self.min_size),
        }


def chunk_document(
    doc: dict,
    chunk_size: int = 800,
    overlap: int = 120,
    strategy: Literal["heading", "paragraph", "fixed", "semantic"] = "semantic",
    hard_limit: int = 1500,
    min_size: int = 100,
    overlap_ratio: float = 0.10,
) -> list[dict]:
    """
    Chunk a single document using the specified strategy.

    Args:
        doc: Document dict with 'text', 'doc_id', 'file_hash', 'path', 'title'
        chunk_size: Target chunk size in characters (soft limit for semantic)
        overlap: Overlap between chunks in characters (used by heading/paragraph/fixed)
        strategy: Chunking strategy ('heading', 'paragraph', 'fixed', or 'semantic')
        hard_limit: Maximum chunk size for semantic strategy (merging ceiling)
        min_size: Minimum chunk size for semantic strategy (below this, merge)
        overlap_ratio: Ratio of chunk_size used as overlap size in semantic strategy

    Returns:
        List of chunk dicts ready for embedding
    """
    import hashlib

    chunker = MarkdownChunker(
        chunk_size=chunk_size,
        overlap=overlap,
        strategy=strategy,
        hard_limit=hard_limit,
        min_size=min_size,
        overlap_ratio=overlap_ratio,
    )
    chunks = chunker.split_markdown(doc['text'], title=doc.get('title', ''))

    result = []
    for chunk in chunks:
        chunk_seed = f'{doc["doc_id"]}:{chunk.chunk_index}:{chunk.text[:80]}'
        chunk_id = hashlib.sha256(chunk_seed.encode("utf-8")).hexdigest()

        result.append({
            "chunk_id": chunk_id,
            "doc_id": doc["doc_id"],
            "file_hash": doc["file_hash"],
            "text": chunk.text,
            "source": doc["path"],
            "title": doc["title"],
            "chunk_index": chunk.chunk_index,
            # Additional metadata from smart chunking
            "headings": chunk.headings,
            "is_code_block": chunk.is_code_block,
            "chunk_type": chunk.chunk_type,
            "char_count": chunk.char_count,
            "start_pos": chunk.start_pos,
            "end_pos": chunk.end_pos,
        })

    return result


def preview_chunking(
    text: str,
    title: str = "",
    chunk_size: int = 800,
    overlap: int = 120,
    strategy: Literal["heading", "paragraph", "fixed", "semantic"] = "semantic",
    hard_limit: int = 1500,
    min_size: int = 100,
    overlap_ratio: float = 0.10,
    save_to_file: bool = False,
    output_dir: str = "data/chunks",
    save_format: Literal["json", "md"] = "md",
) -> dict:
    """
    Preview how a document will be chunked without actually creating chunks.

    Useful for testing different strategies before committing to ingestion.

    Args:
        text: Document text
        title: Document title
        chunk_size: Target chunk size
        overlap: Overlap between chunks
        strategy: Chunking strategy ('heading', 'paragraph', 'fixed', or 'semantic')
        hard_limit: Maximum chunk size for semantic strategy
        min_size: Minimum chunk size for semantic strategy
        overlap_ratio: Overlap ratio for semantic strategy
        save_to_file: Whether to save chunks to a file
        output_dir: Directory to save chunk files (default: data/chunks)
        save_format: Output format when saving — 'json' or 'md' (default: 'md')

    Returns:
        Dictionary with chunk statistics and sample chunks
    """
    chunker = MarkdownChunker(
        chunk_size=chunk_size,
        overlap=overlap,
        strategy=strategy,
        hard_limit=hard_limit,
        min_size=min_size,
        overlap_ratio=overlap_ratio,
    )
    result = chunker.get_preview(text, title)

    if save_to_file:
        import os
        import json
        from datetime import datetime

        # Create output directory if it doesn't exist
        os.makedirs(output_dir, exist_ok=True)

        # Generate filename
        base_name = title.rsplit('.', 1)[0] if '.' in title else title
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_strategy = strategy
        ext = "md" if save_format == "md" else "json"
        output_filename = f"{base_name}_{timestamp}_{safe_strategy}.{ext}"
        output_path = os.path.join(output_dir, output_filename)

        # Prepare full chunk data for saving
        chunks_data = []
        chunks = chunker.split_markdown(text, title)
        for chunk in chunks:
            chunks_data.append({
                'index': chunk.chunk_index,
                'text': chunk.text,
                'char_count': chunk.char_count,
                'headings': chunk.headings,
                'is_code_block': chunk.is_code_block,
                'chunk_type': chunk.chunk_type,
                'start_pos': chunk.start_pos,
                'end_pos': chunk.end_pos,
            })

        if save_format == "md":
            # ── Markdown output: human-readable chunks ──
            lines: list[str] = []
            # Document frontmatter
            lines.append("---")
            lines.append(f"source: \"{title}\"")
            lines.append(f"strategy: {strategy}")
            lines.append(f"chunk_size: {chunk_size}")
            lines.append(f"overlap: {overlap}")
            lines.append(f"hard_limit: {hard_limit}")
            lines.append(f"min_size: {min_size}")
            lines.append(f"total_chunks: {len(chunks_data)}")
            stats = result['stats']
            lines.append(f"avg_size: {round(stats.get('avg_chunk_size', 0), 1)}")
            lines.append(f"min_chunk: {stats.get('min_chunk_size', 0)}")
            lines.append(f"max_chunk: {stats.get('max_chunk_size', 0)}")
            lines.append(f"generated: {datetime.now().isoformat(timespec='seconds')}")
            lines.append("---")
            lines.append("")

            for ck in chunks_data:
                # Chunk header
                headings_str = " > ".join(ck['headings']) if ck['headings'] else "(no heading)"
                lines.append(f"<!-- chunk #{ck['index']} | {ck['chunk_type']} | {ck['char_count']} chars -->")
                lines.append(f"**#{ck['index']}** `{ck['chunk_type']}` · {ck['char_count']} chars")
                lines.append(f"📌 {headings_str}")
                lines.append("")
                lines.append(ck['text'])
                lines.append("")
                lines.append("---")
                lines.append("")

            with open(output_path, 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines))
        else:
            # ── JSON output (original behavior) ──
            file_data = {
                'metadata': {
                    'original_file': title,
                    'generated_at': datetime.now().isoformat(),
                    'strategy': strategy,
                    'parameters': {
                        'chunk_size': chunk_size,
                        'overlap': overlap,
                        'hard_limit': hard_limit,
                        'min_size': min_size,
                    }
                },
                'statistics': result['stats'],
                'chunks': chunks_data
            }

            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(file_data, f, ensure_ascii=False, indent=2)

        result['saved_to'] = output_path
        result['total_chunks_saved'] = len(chunks_data)

    return result
