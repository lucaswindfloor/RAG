# 当前 RAG 技术总结

本文档用于梳理当前项目的 RAG 技术链路，覆盖数据输入、文档加载、分块、元数据提取、向量化、索引、检索、回答生成、评估、落盘产物与当前限制。内容基于当前代码实现整理，适合作为项目现状说明和后续演进基线。

## 1. 项目目标

当前项目是一个本地可运行的 Markdown/TXT 知识库 RAG 工作台，目标是跑通并持续优化以下闭环：

1. 读取知识文件
2. 切分为适合检索的文本块
3. 生成可解释、可扩展的元数据
4. 计算向量并写入本地向量库
5. 基于用户问题检索相关块
6. 调用聊天模型生成基于上下文的答案
7. 输出评估结果与调试产物，方便持续迭代

项目同时提供：

- CLI 入口：`main.py`
- Web 桥接入口：`bridge.py`
- Python 核心目录：`rag/`
- Web 工作台：`webapp/`

## 2. 当前支持的数据格式

### 2.1 正式入库的数据格式

当前正式入库只读取 `data/` 下的以下文件：

- `.md`
- `.txt`

文档加载逻辑位于 `rag/loader.py`。

### 2.2 默认不正式入库的调试产物

以下内容用于切块预览、人工查看和调试，不默认进入正式向量索引：

- `data/chunks/` 下的分块预览文件
- manifest 导出的 JSONL/JSON 结果文件

这样做的原因是避免“调试说明文档”污染正式知识检索结果。

## 3. 整体技术链路

当前 RAG 链路可概括为：

```text
原始文档
  -> 文档加载
  -> 增量判断
  -> 文本分块
  -> 元数据增强
  -> Embedding
  -> 写入 Chroma 主库
  -> 可选写入 questions 库
  -> 导出 manifest / summary
  -> 检索
  -> 组织上下文
  -> LLM 生成答案
  -> 评估与调试
```

## 4. 文档加载

### 4.1 扫描范围

当前默认递归扫描 `data/` 目录下的 `.md` 和 `.txt` 文件。

### 4.2 文档基础字段

每个原始文档加载后会形成一个基础对象，核心字段包括：

- `doc_id`：基于文件绝对路径计算的稳定文档 ID
- `path`：源文件绝对路径
- `title`：文件名
- `text`：文件全文
- `file_hash`：基于文件内容计算的哈希

### 4.3 增量入库依据

当前增量逻辑主要依赖两个字段：

- `doc_id`：标识“是不是同一个文档”
- `file_hash`：标识“内容是否变化”

增量规则如下：

- 文档不存在于索引中：新增入库
- 文档存在且 `file_hash` 相同：跳过
- 文档存在但 `file_hash` 改变：删除旧块并重建
- 使用 `--sync-delete`：删除索引中已不存在于磁盘的数据

## 5. 分块策略

### 5.1 当前支持的分块策略

项目当前支持四种分块策略：

- `heading`
- `paragraph`
- `fixed`
- `semantic`

默认策略由环境变量 `CHUNK_STRATEGY` 控制，当前默认值为 `semantic`。

### 5.2 当前主用策略：semantic

当前主用方案是 `semantic`，它不是简单固定长度切分，而是面向 Markdown 结构的混合式策略，主要能力包括：

- 识别 Markdown 标题层级
- 识别正文段落边界
- 识别代码块
- 识别表格块
- 按结构边界构造初始块
- 对过小块做合并
- 对过长块做进一步拆分
- 可选添加语义重叠内容

### 5.3 关键分块参数

当前分块相关参数来自环境变量：

- `CHUNK_SIZE`，默认 `800`
- `CHUNK_OVERLAP`，默认 `120`
- `CHUNK_HARD_LIMIT`，默认 `1500`
- `CHUNK_MIN_SIZE`，默认 `100`
- `CHUNK_OVERLAP_RATIO`，默认 `0.10`

这些参数会在入库时回填到每个 chunk 的元数据中，便于后续对比不同切分方案。

### 5.4 真实偏移

当前分块结果已记录真实原文偏移：

- `start_pos`
- `end_pos`

这意味着每个块都可以准确映射回原始文档中的字符区间，便于：

- 人工核查切块边界
- 未来做原文高亮
- 邻近块扩展时更准确地理解上下文位置

## 6. Chunk 数据模型

当前项目已经将 chunk 视为检索链路中的核心实体。一个典型 chunk 记录可以理解为：

```json
{
  "id": "chunk 唯一 ID",
  "text": "原始文本块",
  "meta": {
    "doc_id": "文档 ID",
    "source": "绝对路径",
    "source_rel": "相对路径",
    "title": "文件名",
    "file_hash": "文件哈希",
    "chunk_index": 0,
    "chunk_type": "text/table/code",
    "char_count": 123,
    "token_count_est": 90,
    "headings": ["# 一级标题", "## 二级标题"],
    "heading_path": "# 一级标题 > ## 二级标题",
    "section_level": 2,
    "start_pos": 0,
    "end_pos": 123,
    "summary": "一句话摘要",
    "questions": ["该块可回答的问题 1", "问题 2"],
    "source_layer": "original",
    "chunk_strategy": "semantic",
    "schema_version": "chunk_manifest.v1",
    "ingest_run_id": "20260708_141131",
    "quality_flags": {
      "too_short": false,
      "too_long": false,
      "title_only": false
    }
  },
  "vector": null
}
```

说明：

- `vector` 在逻辑上属于 chunk 数据模型的一部分
- 但当前不会把向量直接导出到 manifest 文件中
- 向量主要写入 Chroma，便于检索，不适合作为人工查看字段长期落盘

## 7. 元数据提取与增强

### 7.1 基础元数据

基础元数据主要来自文档加载和分块阶段，包括：

- `doc_id`
- `source`
- `source_rel`
- `title`
- `ext`
- `file_hash`
- `chunk_index`
- `chunk_type`
- `char_count`
- `token_count_est`
- `start_pos`
- `end_pos`
- `headings`
- `heading_path`
- `section_level`
- `is_code_block`
- `has_table`
- `language`
- `content_kind`

### 7.2 LLM 增强元数据

如果启用元数据增强，系统会在切块后调用聊天模型，为每个 chunk 生成：

- `summary`：一句话摘要
- `questions`：若干假设用户会问的问题

增强的目标有两个：

1. 提升检索质量
2. 提升回答阶段的上下文可解释性

其中 `questions` 特别适合处理“用户问法和原文表述不完全一致”的场景。

### 7.3 质量标记

当前已为 manifest 评估视图加入质量标记，例如：

- `too_short`
- `too_long`
- `title_only`
- `empty_summary`
- `no_questions`
- `overlap_chunk`

这些标记目前主要用于：

- 人工筛查异常 chunk
- manifest 质量评估
- 后续检索阶段做过滤或降权的基础

### 7.4 原始文档层与派生说明层

当前为每个 chunk 增加了 `source_layer` 概念，用于区分来源层级：

- `original`：原始知识文档
- `derived`：派生调试说明文档

目前正式入库默认仅处理 `original` 数据源，`derived` 更偏向调试和可视化用途。

## 8. 向量化与索引

### 8.1 向量化方式

每个 chunk 文本会使用 embedding 模型转换为向量。聊天模型与 embedding 模型分开配置，避免把两者耦合在同一个 provider 或模型上。

当前相关配置包括：

- `EMBEDDING_API_KEY`
- `EMBEDDING_BASE_URL`
- `EMBEDDING_MODEL`

### 8.2 向量库

当前向量库存储使用本地 Chroma，默认路径为：

- `./chroma_db`

当前至少包含两个 collection：

- 主文本库：正式 chunk 向量
- 问题库：假设问题向量

### 8.3 当前索引算法

当前项目没有自己实现 Faiss/IVF/PQ/BM25 等索引结构，而是直接使用 Chroma 的本地向量检索能力。结合当前存储文件形态，可以将底层近邻检索理解为：

- 基于 Chroma 默认近似最近邻方案
- 当前可视为 HNSW 风格的 ANN 检索

### 8.4 为什么选这种方案

当前选择这种方案的原因主要是：

- 实现简单，接入成本低
- 适合本地小中型知识库
- 便于增量更新
- 查询速度与效果较平衡
- 可同时保存向量与 metadata
- 有利于快速迭代 chunk 和元数据设计

## 9. 写库策略

### 9.1 主库

主库保存的是标准 chunk：

- `id`
- `document`
- `embedding`
- `metadata`

主库是正式问答检索的核心来源。

### 9.2 问题库

如果启用问题增强，系统会把每个 chunk 的 `questions` 作为额外索引项写入问题库。

问题库的作用是：

- 让“用户问题”直接匹配“该块可能回答的问题”
- 提升口语化提问、改写提问和弱关键词提问下的召回率

## 10. 检索策略

### 10.1 基础检索

用户提问后，系统会先把问题整理成 `retrieval_query`，再转换为 embedding，然后去主库中按候选数查询相似 chunk。

当前已区分两层数量控制：

- `RAG_TOP_K`：最终送进 Prompt 的目标块数
- `RAG_CANDIDATE_K_MULTIPLIER / RAG_CANDIDATE_K_MIN_EXTRA`：控制候选召回数 `candidate_k`

### 10.2 多路检索

如果开启 `MULTI_RETRIEVAL`，系统会在主文本库之外，再去问题库执行一次向量检索，然后把两路结果合并。

这意味着当前检索不是单一路径，而是：

1. query -> 主文本库
2. query -> 问题库
3. 合并结果

如果同一个 `chunk_id` 同时命中主库和问题库，会保留更高分结果，并标记为 `merged` 命中路径。

### 10.3 相邻块扩展

如果设置 `ADJACENT_CHUNKS > 0`，系统会在命中 chunk 周围继续扩展前后相邻块，构造更完整的上下文。

这个机制的作用是：

- 降低单块切分带来的语义断裂
- 让回答阶段获得更完整的连续上下文

### 10.4 轻量重排

当前项目已经加入一层轻量 rerank，位于“主库/问题库结果合并之后、最终上下文选择之前”。

当前参与轻量重排的信号包括：

- 原始向量分数 `score`
- `matched_question`
- `title`
- `headings / heading_path`
- `summary`
- `chunk_type`
- `source_layer`
- `quality_flags`

同时，系统会根据问题特征做简单意图加权，例如：

- “收费 / 区别 / 对比 / 怎么选”这类问题，会更偏向把 `table` 类型块排前
- “代码 / 命令 / 配置 / 示例 / 快捷键”这类问题，会对相应块做适度加权

### 10.5 检索后相关性校验

当前系统在检索结束后，不会直接无条件进入严格 RAG，而是会再做一层相关性校验：

1. 先做轻量关键词重叠判断
2. 如果首判失败但有召回结果，再调用 LLM 做二次相关性裁决
3. 最终决定走：
   - `rag_global`
   - `hybrid`
   - 或回退到 `chat`

### 10.6 ContextManager 与最终上下文选择

当前项目在检索与相关性判断之后，已经补入一层 `ContextManager`，用于控制本轮真正送进模型的上下文。

它当前承担两类工作：

1. **历史上下文选择**
   - 不再把全部历史原样送给模型
   - 优先保留最近轮次、与当前问题重叠高的轮次和上一轮助手回答
   - 对“更早、且与当前问题缺少重叠”的旧主题历史做降权
   - 长会话下，把较早且未被选中的历史压成 `session_summary`

2. **检索上下文选择**
   - 检索先拿到较大的 `candidate_k`
   - 再从候选块中按 `final_prompt_k` 选择真正进入 Prompt 的块
   - 会继续限制 `adjacent` 块数量，避免邻接块淹没主命中块

3. **问题类型感知**
   - 当前会粗分 `comparison / tutorial / code / overview / factual`
   - 会根据问题类型动态调整 `final_prompt_k`
   - 并对 `table / text / code` 做最终 Prompt 上下文偏好

因此当前真实链路已经不是“检索 Top-K 后直接拼 Prompt”，而是：

```text
retrieval_query
  -> candidate_k 检索
  -> multi-retrieval
  -> lightweight rerank
  -> relevance guard
  -> ContextManager
      -> selected_history
      -> session_summary
      -> selected_chunks(final_prompt_k)
  -> Prompt
```

### 10.7 当前检索排序特点

当前项目当前的检索排序已经不是“只按向量分数排”，而是：

- 多路结果合并
- 轻量 rerank
- 相邻块扩展
- 检索后相关性校验
- ContextManager 最终上下文选择

当前已经实际参与排序/过滤的 metadata 包括：

- `source_layer`
- `chunk_type`
- `quality_flags`
- `heading_path`
- `summary`

当前仍然还没有做到的包括：

- BM25 或关键词召回
- 真正独立的 reranker
- 基于更大候选集的二阶段精排
- 显式 metadata 过滤表达式

## 11. 回答生成

### 11.1 Prompt 组织方式

系统会把召回的 chunk 拼成一个结构化上下文，每个块头部尽量带上可解释信息，例如：

- `source`
- `title`
- `chunk_type`
- `headings`
- `summary`
- `matched_question`
- 是否为相邻块

对于较长会话，当前还会把更早历史压成 `session_summary` 注入到 Prompt 中，避免一直堆原始消息。

当前还会把召回到的轻量记忆整理成 `memory_summary` 注入 Prompt，用于补充稳定偏好、当前主题和任务状态。

### 11.2 生成约束

当前回答器要求模型：

- 严格基于检索上下文回答
- 不要补充上下文外的事实
- 如果上下文不足，要明确说不知道

### 11.3 输出内容

当前输出主要包括：

- `answer`
- `sources`
- `retrieved_chunks`
- `answer_style`
- `answer_composition`
- `relevance_guard`
- `relevance_decision`
- `context_plan`
- `memory`

其中 `sources` 会按 `source + title` 去重，避免来源信息重复。

## 12. 轻量记忆系统

### 12.1 当前定位

当前项目已经引入 `Memory v1 / v1.1`，但定位仍然是轻量记忆层，不是长期语义记忆库。

这层主要服务于“助手连续协作”，而不是替代知识库 RAG。

### 12.2 当前记忆类型

当前已实现三类结构化记忆：

- `user_profile`
- `session_facts`
- `task_state`

### 12.3 当前存储位置

当前记忆文件落在：

- 全局偏好：`eval/memory/user_profile.json`
- 会话记忆：`eval/memory/sessions/<session_id>.json`

### 12.4 当前链路

当前真实链路是：

```text
问题进入
  -> recall memory
  -> 生成 memory_summary
  -> memory_summary 注入 chat / rag / hybrid prompt
  -> 回答完成后 extract memories
  -> write memories
```

### 12.5 v1.1 规则

当前已实现的关键规则包括：

- **稳定偏好 vs 一次性指令**
  - 命中“以后都 / 默认 / 一直 / 长期 / 记住 / 后面都”才写成稳定 `user_profile`
  - “这次 / 先 / 本轮 / 当前先”这类更偏一次性指令，会写成带时效的 `task_state`

- **回合级时效**
  - 每条记忆带 `source_turn`
  - 可选带 `expire_after_turn`
  - `session_facts / task_state` 会按回合自然失效

- **覆盖规则**
  - 同一 `memory_type + key` 采用 upsert
  - 新的 `current_task` 会覆盖旧的 `current_task`
  - 新的 `active_topic` 会覆盖旧的 `active_topic`

- **召回排序**
  - 先过滤已过期记忆
  - `current_turn / current_task` 指令优先级更高
  - `ephemeral` 记忆会随着回合增长自动降权
  - 旧主题、零重叠的会话事实会明显降权

当前 `Memory v1.2` 在这套规则上又补了三点：

- **标签化记忆**
  - 每条记忆会附带轻量 `tags`，例如主题词、语言偏好、当前任务标签
  - 召回时不再只看 `key/value`，也会结合标签做重叠判断

- **写入原因**
  - 每条记忆会记录 `write_reason`
  - 这样在 transcript 或调试时，可以区分它是“显式长期偏好”“一次性指令”还是“主题跟踪”

- **更严格的召回与写入门控**
  - `current_turn` 指令会更快衰减，避免污染后续多轮回答
  - `current_task` 会更依赖新鲜度和问题重叠
  - `current_task` 的写入也不再只靠“继续/开始”字样，而会要求更像真实任务指令

### 12.6 当前局限

当前尚未实现：

- 记忆向量化
- 跨会话语义召回
- 基于 LLM 的结构化记忆抽取
- 更复杂的遗忘与冲突解决策略

## 13. 评估机制

### 13.1 问答评估

项目提供本地评测集：

- `eval/qa.jsonl`

评估流程为：

1. 逐题调用问答链路
2. 拿回答与 `expected_answer` 做规范化匹配
3. 生成逐题报告和汇总结果

当前输出包括：

- 逐题 JSONL 报告
- summary JSON
- 会话级 JSONL / summary / transcript

### 13.2 Manifest 评估

当前项目还加入了针对 chunk/metadata 的落盘评估机制，方便从“数据层”而不是只从“答案层”观察效果。

支持的评估维度包括：

- 短块占比
- 长块占比
- 无摘要块占比
- 无问题块占比
- flagged 块占比
- 按类型分布
- 按策略分布
- 按 source layer 分布

这部分适合回答如下问题：

- 当前 chunk 是否切得太碎
- 哪些文档摘要质量偏差大
- 派生说明文档是否混入正式数据层
- 不同策略下 chunk 质量是否有明显差异

### 13.3 会话日志评估

当前项目还加入了多轮对话会话日志，用于观察真实聊天链路中的路由、检索和回答行为。

当前每轮可记录的信息包括：

- `mode`
- `router`
- `retrieval_query`
- `query_transform`
- `relevance_guard`
- `relevance_decision`
- `answer_composition`
- `context_plan`
- `memory`
- `retrieved_chunks`

并且 `retrieved_chunks` 中已包含：

- `retrieval_path`
- `initial_rank`
- `reranked_rank`
- `rerank_score`
- `rerank_reasons`

这使得当前项目已经可以直接评估：

- 关键词首判与 LLM 二次判定谁在起作用
- `hybrid` 是否承接了模糊问题
- 轻量 rerank 是否把更合适的块顶到前面
- `text / question / merged / adjacent` 四类命中路径的分布是否合理
- `candidate_k -> final_prompt_k` 的收缩是否合理
- `session_summary` 是否在长会话里提升了稳定性
- 历史主题切换后，旧主题消息是否被有效降权
- 长期偏好是否只在明确指令下写入
- 一次性指令是否会按回合失效，不污染后续回答
- `active_topic / current_task` 是否会被新任务自然覆盖

## 14. Manifest 与落盘产物

### 14.1 总 manifest

当前会生成总 manifest，例如：

- `data/manifest/latest.jsonl`
- `data/manifest/manifest_<ingest_run_id>.jsonl`

### 14.2 Two Views

当前会额外生成 two views：

- 原始文档层视图
- 派生说明层视图

这样做的目的是把正式知识层和调试说明层拆开评估。

### 14.3 按文档落盘

当前还支持按文档导出 manifest 和 summary：

- `data/manifest/by_doc/<doc_slug>/latest.jsonl`
- `data/manifest/by_doc/<doc_slug>/manifest_<ingest_run_id>.jsonl`
- `data/manifest/by_doc/<doc_slug>/summary.json`
- `data/manifest/by_doc/<doc_slug>/summary_<ingest_run_id>.json`

这种设计特别适合：

- 对比同一文档在不同切分策略下的结果
- 单独检查某篇文档的 headings/summary/questions 效果
- 文档级质量回归分析

## 15. 当前支持的运行入口

### 15.1 CLI

当前 CLI 入口是 `main.py`，主要命令包括：

- `python main.py ingest`
- `python main.py ingest --sync-delete`
- `python main.py ask "问题"`
- `python main.py eval`

### 15.2 Web Bridge

Web 层通过 `bridge.py` 调 Python 能力，主要支持：

- `ingest`
- `ask`
- `eval`
- `preview`

其中 `preview` 可单独预览某个文件的切块结果，并把调试产物输出到 `data/chunks/`。

## 16. 当前技术特点

### 16.1 优点

- 结构清晰，模块职责明确
- 已支持增量入库
- 分块逻辑不再是最简单的固定窗口
- 元数据层已经具备较好的扩展性
- 已支持摘要和问题增强
- 已支持主库 + 问题库双路召回
- 已支持轻量 rerank
- 已支持检索后相关性 guard 与 `hybrid` 软分支
- 已支持轻量记忆 recall / write 与回合级时效控制
- 已具备 manifest 级别的数据评估能力
- 已具备会话级 transcript 与检索轨迹评估能力
- 已把原始文档层和派生说明层拆分开管理

### 16.2 当前不足

- 当前轻量 rerank 仍是启发式规则，尚未进入独立 reranker 阶段
- 缺少关键词检索或混合检索
- 缺少专门 reranker
- 当前记忆层仍是规则型，不是长期语义记忆系统
- 当前质量标记已部分进入重排，但还没有形成系统化过滤机制
- 目前正式数据格式仍较少，主要是 Markdown/TXT

## 17. 目前元数据对检索的实际帮助

当前元数据不仅用于可视化，也已经具备直接服务检索的基础能力：

- `source_layer`：避免调试说明文档污染正式检索
- `headings` / `heading_path`：帮助定位正确章节
- `chunk_type`：区分正文、表格、代码块
- `summary`：适合做检索后轻量重排
- `questions`：帮助匹配用户真实问法
- `start_pos` / `end_pos`：支持精确回跳原文和邻近上下文扩展
- `quality_flags`：可用于过滤低质量块

当前代码里这些字段已经被完整生成和落盘，后续可以继续接入检索排序和过滤环节。

## 18. 当前索引与检索规则总结

截至当前版本，正式索引规则可以总结为：

1. 扫描 `data/` 下 `.md` / `.txt`
2. 默认跳过 `data/chunks/` 调试产物
3. 基于 `doc_id + file_hash` 做增量更新
4. 使用 `semantic` 为主的 Markdown 感知切块
5. 可选生成 `summary + questions`
6. 写入 Chroma 主库
7. 可选写入 questions 库
8. 导出 manifest、two views 和 by_doc summary

当前检索规则可以总结为：

1. 当前消息在需要时先做 query rewrite
2. `retrieval_query` 转 embedding
3. 查询主库 Top-K
4. 可选查询问题库
5. 合并两路结果
6. 做轻量 rerank
7. 可选扩展相邻块
8. 做相关性 guard
9. 根据结果进入 `rag_global / hybrid / chat`
10. ContextManager 组装最终上下文
11. Recall 轻量记忆并注入 Prompt
12. 将上下文喂给聊天模型生成答案
13. 回答后 extract + write 轻量记忆

## 19. 后续演进建议

如果后续继续优化，优先建议如下：

1. 继续增强 `ContextManager`，让上下文装配更细化
2. 把轻量记忆层继续演进成更稳的 `Memory v1.2+`
3. 继续增强轻量 rerank，并视效果接入独立 reranker
4. 增加关键词检索或混合检索能力
5. 扩展正式支持的数据格式，例如 PDF、DOCX、HTML
6. 进一步细化文档级、chunk 级、会话级评估指标
7. 在 Web 页面中增加更直接的 manifest 对比和评估面板

## 20. 与 LangChain 的关系

当前项目与 LangChain 在设计思想上有明显相通之处，但两者并不处在同一层。

LangChain 更偏向：

- 通用组件与抽象层，例如模型、消息、retriever、tool、agent loop
- 面向多 provider、多工具、多工作流的可复用框架
- 帮开发者快速拼装 LLM 应用，而不是直接给出某个具体助手产品的业务策略

当前项目更偏向：

- 一个面向本地知识库助手的具体应用骨架
- 明确的 `chat / rag_global / hybrid` 业务分支
- 明确的 query transform、relevance guard、ContextManager、Memory、transcript 评估链路
- 更强调“这个助手到底应该怎么判断、怎么回退、怎么选上下文、怎么记住用户状态”

更准确地说：

- LangChain 解决的是“通用能力如何标准化组合”
- 当前项目解决的是“这个具体助手产品应该如何工作”

因此，当前这套实现不能简单理解为“重复造了一个 LangChain”。它更像是在没有引入大框架前，先把本项目最关键的业务策略层和评估链路独立搭起来。

当前项目里最有价值、也最不容易被通用框架直接替代的部分包括：

- `chat_router` 的路由规则与 LLM 兜底
- `query_transform` 的多轮追问改写
- `relevance guard` 的关键词首判 + LLM 二次判定
- `ContextManager` 的历史裁剪、主题切换降权、问题类型感知与最终 chunk 选择
- `Memory` 的结构化 recall / write、回合级时效与覆盖规则
- `chat_session` 的 transcript / summary / retrieval trace 落盘

这些能力即使未来接入 LangChain 或 LangGraph，也依然更适合作为本项目自己的业务层保留。

## 21. 现阶段是否需要切到 LangChain

从当前阶段看，不建议因为“LangChain 更通用”就整体迁移。

原因主要有三点：

1. 当前项目最重要的任务仍然是把产品行为策略打磨清楚，而不是先引入更大的抽象层
2. 现有主链路已经清晰，继续直接迭代 `router / context / memory / eval` 的成本更低
3. 如果过早整体切换到 LangChain，短期更可能增加心智负担和调试复杂度，而不是立刻提升效果

更合理的策略是：

- 业务层继续保持自研，包括路由、上下文管理、记忆策略、相关性 guard 和评估落盘
- 当后续真的进入多工具、多 provider、多节点编排阶段，再有选择地吸收 LangChain 的通用抽象

后续如果要与 LangChain 结合，优先考虑吸收的层包括：

- 模型适配层
- tool 抽象层
- retriever 抽象层
- graph / middleware / tracing 等运行时编排层

而不建议优先替换的层包括：

- `chat / rag_global / hybrid` 业务路由
- `ContextManager`
- `Memory`
- transcript / 评估日志结构

## 22. 一句话总结

当前项目已经从“最小可运行 RAG”演进为一个支持 Markdown/TXT 原始文档、语义分块、结构化元数据、向量索引、双路检索、可解释落盘和本地评估的本地 RAG 工作台。当前最有价值的基础设施已经不是单一问答能力，而是“可迭代的 chunk 与 metadata 数据层”，这也是后续继续提升检索质量的核心抓手。
