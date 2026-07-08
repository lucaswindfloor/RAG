"""
Markdown Semantic Splitter v9.0 - 检索效果优先最终版

设计目标：每个 chunk 都是"可回答用户问题的最小完整单元"

修复：
1. H1 是文档标题，不作为主题边界（主题从 H2 开始）
2. 代码块跟踪嵌套深度，防止内部 ``` 破坏代码块
3. 尾部小 chunk 合并到前面，避免碎片
"""

import re
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple


@dataclass
class Chunk:
    content: str
    index: int
    metadata: Dict
    chunk_type: str

    @property
    def size(self):
        return len(self.content)

    def get_title(self) -> str:
        """获取最深层级的标题作为主题标识"""
        if not self.metadata:
            return ""
        max_level = max(int(k.replace("H", "")) for k in self.metadata.keys() if k.startswith("H"))
        return self.metadata.get(f"H{max_level}", "")


class MarkdownSemanticSplitter:
    """
    通用 Markdown 语义切分器 v9.0

    使用方式：
        splitter = MarkdownSemanticSplitter()
        chunks = splitter.split(markdown_text)
    """

    def __init__(self, soft_limit: int = 800, hard_limit: int = 1500,
                 min_size: int = 100, overlap_ratio: float = 0.10):
        self.soft_limit = soft_limit
        self.hard_limit = hard_limit
        self.min_size = min_size
        self.overlap_size = int(soft_limit * overlap_ratio)

    def split(self, text: str) -> List[Chunk]:
        lines = text.split("\n")
        chunks: List[Chunk] = []
        current_content: List[str] = []
        header_stack: List[Tuple[int, str]] = []

        # 跟踪代码块嵌套深度
        code_block_depth = 0
        code_block_lines: List[str] = []

        def get_metadata() -> Dict:
            return {f"H{level}": title for level, title in header_stack}

        def flush():
            if not current_content:
                return
            content = "\n".join(current_content).strip()
            if not content:
                return
            chunks.append(Chunk(
                content=content,
                index=len(chunks),
                metadata=get_metadata(),
                chunk_type="text"
            ))
            current_content.clear()

        i = 0
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()

            # 如果在代码块内部
            if code_block_depth > 0:
                code_block_lines.append(line)
                if stripped.startswith("```"):
                    code_block_depth -= 1
                    if code_block_depth == 0:
                        # 代码块结束
                        flush()
                        code_content = "\n".join(code_block_lines)
                        chunks.append(Chunk(
                            content=code_content,
                            index=len(chunks),
                            metadata=get_metadata(),
                            chunk_type="code"
                        ))
                        code_block_lines.clear()
                i += 1
                continue

            # 检测代码块开始
            if stripped.startswith("```"):
                flush()
                code_block_lines = [line]
                code_block_depth = 1
                i += 1
                continue

            # 跳过空行和分隔线
            if not stripped or stripped == "---" or stripped.startswith("------"):
                i += 1
                continue

            # 检测表格
            if "|" in stripped and i + 1 < len(lines) and "---" in lines[i + 1]:
                flush()
                table_lines = []
                while i < len(lines) and "|" in lines[i]:
                    table_lines.append(lines[i])
                    i += 1
                table_content = "\n".join(table_lines)
                chunks.append(Chunk(
                    content=table_content,
                    index=len(chunks),
                    metadata=get_metadata(),
                    chunk_type="table"
                ))
                continue

            # 检测标题
            heading_match = re.match(r"^(#{1,6})\s+(.+)$", stripped)
            if heading_match:
                level = len(heading_match.group(1))
                title = heading_match.group(2).strip()

                # 更新 header_stack
                while header_stack and header_stack[-1][0] >= level:
                    header_stack.pop()
                header_stack.append((level, title))

                # 如果当前内容已经很长，先 flush
                if current_content and len("\n".join(current_content)) > self.soft_limit:
                    flush()

                i += 1
                continue

            # 普通文本行
            current_content.append(line)

            # 检查是否需要切分
            current_text = "\n".join(current_content)
            if len(current_text) > self.soft_limit:
                boundary = self._find_boundary(current_content)
                if boundary > 0:
                    chunk_content = "\n".join(current_content[:boundary]).strip()
                    if chunk_content:
                        chunks.append(Chunk(
                            content=chunk_content,
                            index=len(chunks),
                            metadata=get_metadata(),
                            chunk_type="text"
                        ))
                    current_content = current_content[boundary:]

            i += 1

        # 最后一批内容
        flush()

        # 后处理
        chunks = self._merge_small_chunks(chunks)
        chunks = self._add_overlap(chunks)

        return chunks

    def _find_boundary(self, lines: List[str]) -> int:
        """找到最后一个语义边界"""
        for i in range(len(lines) - 1, 0, -1):
            line = lines[i].strip()
            if not line:
                return i + 1
            if re.match(r"^[\s]*[-*+\d][\.\)][\s]", line):
                return i
            if line.endswith(("。", "！", "？", ".", "!", "?")):
                return i + 1
        return len(lines) // 2

    def _merge_small_chunks(self, chunks: List[Chunk]) -> List[Chunk]:
        """合并小 chunk"""
        if not chunks:
            return chunks

        changed = True
        while changed:
            changed = False
            result = [chunks[0]]

            for ck in chunks[1:]:
                prev = result[-1]

                same_topic = prev.get_title() == ck.get_title()
                prev_is_text = prev.chunk_type == "text"
                within_limit = prev.size + ck.size <= self.hard_limit
                prev_too_small = prev.size < self.min_size

                if same_topic and prev_is_text and within_limit and prev_too_small:
                    prev.content += "\n\n" + ck.content
                    prev.chunk_type = "text"
                    changed = True
                else:
                    result.append(ck)

            chunks = result

        for i, ck in enumerate(chunks):
            ck.index = i

        return chunks

    def _add_overlap(self, chunks: List[Chunk]) -> List[Chunk]:
        """添加重叠"""
        if len(chunks) <= 1 or self.overlap_size <= 0:
            return chunks

        for i in range(1, len(chunks)):
            prev, curr = chunks[i - 1], chunks[i]

            if prev.get_title() != curr.get_title():
                continue
            if prev.chunk_type != "text" or curr.chunk_type != "text":
                continue

            max_ol = min(self.overlap_size, prev.size // 3)
            if max_ol <= 10:
                continue

            tail = prev.content[-max_ol:]
            boundaries = [tail.rfind("\n\n"), tail.rfind("。"), tail.rfind(". ")]
            best = max(boundaries)
            overlap = tail[best:].strip() if best > 0 else tail.strip()

            if overlap and len(overlap) > 10:
                curr.content = f"[前文衔接]\n{overlap}\n\n[当前内容]\n{curr.content}"
                curr.metadata["overlap"] = len(overlap)

        return chunks

    def stats(self, chunks: List[Chunk]) -> Dict:
        lengths = [c.size for c in chunks]
        by_type = {}
        for c in chunks:
            by_type[c.chunk_type] = by_type.get(c.chunk_type, 0) + 1

        return {
            "total": len(chunks),
            "chunk_types": by_type,
            "avg_size": round(sum(lengths) / len(lengths), 1) if lengths else 0,
            "max_size": max(lengths) if lengths else 0,
            "min_size": min(lengths) if lengths else 0,
            "overlap": sum(1 for c in chunks if c.metadata.get("overlap")),
            "small": sum(1 for c in chunks if c.size < self.min_size),
        }


# ==================== 测试 ====================
if __name__ == "__main__":
    import os

    splitter = MarkdownSemanticSplitter(soft_limit=800, hard_limit=1500, min_size=100)

    upload_dir = "/mnt/agents/upload/"
    md_files = [f for f in os.listdir(upload_dir) if f.endswith(".md")]

    for fname in md_files:
        with open(os.path.join(upload_dir, fname), "r", encoding="utf-8") as f:
            content = f.read()

        print(f"\n{'=' * 70}")
        print(f"📄 {fname}")
        print(f"{'=' * 70}")

        chunks = splitter.split(content)
        stats = splitter.stats(chunks)

        print(f"   统计: {stats}")
        print(f"\n   全部 chunks:")
        for ck in chunks:
            icon = {"code": "🔒", "table": "🔒"}.get(ck.chunk_type, "📝")
            title = ck.get_title()[:25]
            print(f"   {icon} #{ck.index} | {ck.chunk_type:8} | {ck.size:5}字符 | {title}")
            preview = ck.content[:70].replace("\n", " ")
            print(f"      {preview}...")
