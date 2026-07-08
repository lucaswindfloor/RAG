# 一期技术方案：统一聊天入口与按需 RAG 助手

本文档定义当前项目下一阶段的一期技术方案，目标不是一次性覆盖记忆系统、工具调用、任务规划等所有能力，而是先建立一个稳定、可扩展的助手主干架构。后续代码实现将以本方案为准逐步落地。

本期方案聚焦五个核心主题：

1. 统一聊天入口
2. Chat / RAG 路由
3. 多轮查询转换
4. 会话日志与评估
5. 后续扩展骨架

---

## 1. 背景与问题定义

当前项目已经具备本地知识库 RAG 的基础能力，包括：

- 文档加载与增量入库
- 多策略分块与元数据增强
- 向量检索与问题库检索
- 多轮历史感知的查询转换雏形
- 会话日志落盘能力

但当前整体产品形态仍偏“知识库问答工具”，还不是一个真正的统一聊天助手。主要问题包括：

- 入口上仍偏向“问知识库”，而不是“统一聊天”
- 每条消息是否需要 RAG，缺少明确路由层
- 多轮对话虽然已有基础，但尚未形成清晰的系统边界
- 会话、检索、生成、评估之间缺少统一抽象
- 后续要扩展记忆、工具调用、任务规划时，容易重复改动现有链路

因此，本期的核心目标不是继续堆功能，而是先把助手的主干架构定下来。

---

## 2. 一期目标

### 2.1 目标

本期目标是把系统从“知识库问答页”升级为“统一聊天入口的智能助手第一版”，实现以下能力：

- 用户只面对一个统一聊天窗口
- 默认表现为大模型聊天助手
- 系统自动判断当前消息是否需要触发 RAG
- 需要时走全局知识库检索
- 多轮追问场景下支持查询转换
- 每轮消息、路由结果、检索结果和回答都可落盘评估

### 2.2 非目标

本期明确不追求一步到位，以下能力不作为本期必须交付项：

- 长期记忆召回
- 会话附件临时检索
- 多工具调用
- 复杂任务规划
- 多跳检索
- 自反思与自动重试
- 线上行为反馈闭环

这些能力需要在架构层面预留扩展位置，但不在本期强实现。

---

## 3. 产品形态

### 3.1 用户视角

用户看到的是一个类似 DeepSeek / ChatGPT 官网的大模型聊天窗口：

- 消息一轮轮向下累积
- 可以多轮追问
- 系统像普通大模型一样自然回复
- 当命中知识库问题时，系统内部自动切换到 RAG
- 在需要时展示引用来源、检索问题、召回块等调试信息

### 3.2 系统视角

系统内部不是“每句话都查库”，而是先做一次消息路由判断，再决定走哪条链路。

也就是说，产品层是统一聊天入口，系统层是按需检索。

补充说明：

- 高置信普通对话，直接走 `chat`
- 高置信知识问答，走 `rag_global`
- 模糊地带不再简单“一次判断定生死”，而是在相关性校验后进入 `hybrid` 软分支或再回退 `chat`
- 相关性校验采用“轻量关键词重叠首判 + LLM 二次裁决”组合策略，优先控制成本，再提升边界场景稳定性

---

## 4. 一期总体架构

### 4.1 总体链路

本期建议采用以下消息处理主链路：

```text
用户输入
  -> 会话管理
  -> 路由判断
  -> (可选) 查询转换
  -> (可选) 相关性判断 / Hybrid 软分支
  -> ContextManager
      -> History Selector
      -> Retrieval Selector
      -> Session Summary Builder
      -> Context Budget Planner
  -> 执行分支
      -> ChatOnly
      -> RAGGlobal
      -> HybridSoft
  -> 上下文组装
  -> 大模型生成
  -> 会话日志落盘
  -> 前端展示
```

### 4.2 两个主执行分支

本期只保留两个正式主执行分支：

- `chat`
- `rag_global`

含义如下：

- `chat`：普通模型聊天，不检索知识库
- `rag_global`：走全局知识库检索，再让模型基于检索结果回答

当前实现中，已经在这两个主分支之上补充一个轻量的 `hybrid` 软分支，用于处理“知识实体 + 开放式咨询”或“已召回但相关性偏弱”的模糊场景。它的定位不是新的长期正式主分支，而是本期为了提升鲁棒性和对话体验，引入的过渡策略：

- `hybrid`：先保留检索结果，再允许模型自行判断这些结果是否值得使用；适合回答既需要知识库事实、又需要模型补充建议或判断的问题

后续扩展分支先预留，不在本期落地：

- `rag_session`
- `memory_recall`
- `tool_call`
- `planner`

---

## 5. 核心模块划分

### 5.1 Conversation Orchestrator

统一消息入口层，负责协调一次消息处理过程。

输入：

- `session_id`
- `history`
- `user_message`
- 前端上下文参数，例如 `top_k`

职责：

- 创建或续用会话
- 调用路由器判断当前消息走向
- 若进入 RAG，则调用查询转换
- 调用对应执行器
- 收集回答、来源、日志信息
- 形成统一响应返回前端

这层后续会成为记忆、工具调用、任务规划的统一入口，因此本期要把它的边界先确立。

### 5.2 Router

路由器负责判断：当前用户消息应该走普通聊天，还是走知识库检索。

本期路由输出至少包含以下字段：

```json
{
  "mode": "chat | rag_global",
  "need_history": true,
  "need_query_transform": true,
  "reason": "..."
}
```

路由器本期建议采用“规则 + 模型判断”的混合方案：

- 规则负责低成本识别高置信模式
- 模型负责模糊场景语义判断

规则优先识别的典型场景：

- 闲聊、寒暄、感谢
- 明显的知识库主题词
- 明显的追问型表达

模型判断适合处理：

- 消息是否在询问知识内容
- 是否需要结合历史补全
- 当前问题是否适合检索

### 5.3 Query Transformer

查询转换器负责把“当前消息 + 历史对话”转成适合检索的独立问题。

本期只对 `rag_global` 分支启用查询转换，不对普通聊天分支启用。

输入：

- 当前消息
- 若干轮历史消息

输出：

- `retrieval_query`
- 是否发生改写
- 改写原因

典型要解决的问题包括：

- 代词补全
- 省略补全
- 主题延续
- 上下文指代

例如：

- 用户：`Cursor 有哪些模式？`
- 追问：`那 Ask 呢？`
- 转换结果：`Cursor 的 Ask 模式适合什么场景？`

### 5.4 Executors

本期定义两个执行器：

#### ChatExecutor

职责：

- 不走检索
- 直接调用聊天模型回答
- 仍然可以利用有限历史对话构造回答上下文

#### RAGGlobalExecutor

职责：

- 接收 `retrieval_query`
- 检索全局知识库
- 返回召回块
- 调用生成器基于检索结果回答

本期全局知识库是唯一正式接入的检索目标。

#### HybridSoftExecutor（当前实现为轻量软分支）

职责：

- 仍然使用 `rag_global` 的检索结果
- 但不强制模型“只能基于检索块作答”
- 允许模型把检索块视为“可选上下文”
- 若检索块只能覆盖部分问题，可在回答中区分“知识库事实”和“模型补充判断”

这一层本期不要求拆成独立复杂执行器，也可以先通过统一执行器下的不同 Prompt 策略实现。

### 5.5 Response Builder

这一层负责把不同执行分支的结果整理成统一响应结构，方便前端统一渲染。

建议统一响应至少包含：

```json
{
  "mode": "chat | rag_global | hybrid",
  "answer": "...",
  "sources": [],
  "retrieved_chunks": [],
  "retrieval_query": "...",
  "query_transform": {},
  "router": {},
  "relevance_guard": "keyword_overlap | llm_second_pass | llm_second_fail | not_applicable",
  "relevance_decision": "pass | weak_pass | fail | not_applicable",
  "answer_composition": "kb_only | kb_plus_model | model_only",
  "context_plan": {},
  "memory": {},
  "session": {}
}
```

这样前端不需要区分多套返回格式。

### 5.6 ContextManager（v1.2 已落地）

当前实现中，已经在“相关性判断 / Hybrid 软分支”之后、“最终执行器调用”之前加入一层轻量 `ContextManager`，专门负责控制本轮真正送进模型的上下文。

当前已落地的能力包括：

- `History Selector`：不再机械携带全部历史，而是优先保留最近轮次、与当前问题明显相关的轮次，以及上一轮助手回答
- `主题切换降权`：如果更早历史与当前问题缺少明显词重叠，且最近已出现新的主题命中点，则对旧主题历史降权，减少长会话串话
- `Session Summary Builder`：会话变长后，把更早且未被选中的历史压成简短 `session_summary`，降低历史长度
- `Retrieval Selector`：检索结果不会全部进入最终 Prompt，而是从候选块里再筛一层最终上下文
- `Context Budget Planner`：当前先用历史消息数、字符数、最终块数做粗预算，还不是 token 级精确预算

在 `v1.2` 中，这层又补充了两点：

- `问题类型识别`：当前会粗分 `comparison / tutorial / code / overview / factual`
- `动态上下文装配`：会根据问题类型动态调整 `final_prompt_k`，并对 `table / text / code` 做块类型偏好

当前这一层仍属于规则型 `v1.2`，还没有做到：

- LLM 驱动的历史选择
- token 级精确预算器
- 跨会话记忆召回

### 5.7 Memory Layer（v1.1 已落地）

当前实现中，已经在 `query -> prompt -> session log` 主链路上补入一层轻量记忆能力。它的定位不是“长期语义记忆库”，而是一个可控、可落盘、可调试的记忆最小骨架。

当前已落地的记忆类型包括：

- `user_profile`：稳定偏好，例如回答语言、偏好的回答风格
- `session_facts`：当前会话中的临时事实，例如当前讨论主题
- `task_state`：当前任务状态，例如“下一步开始做什么”

当前记忆层已实现的能力包括：

- `Recall`：每轮回答前，先从全局偏好和当前会话记忆中做轻量召回
- `Prompt 注入`：把召回结果整理成 `memory_summary`，作为系统补充上下文送进 `chat` 或 `rag/hybrid` prompt
- `Extract + Write`：回答后按规则抽取新记忆并落盘
- `时效与覆盖规则`：区分长期稳定偏好与一次性指令；会话事实和任务状态支持按回合过期；同一 `key` 采用 upsert 覆盖
- `旧数据兼容`：旧的 memory 文件即使没有新字段，也会在读取时归一化

当前这层仍属于 `Memory v1.1`，还没有做到：

- 向量化长期记忆库
- 跨会话语义召回
- 记忆可信度学习或自动遗忘策略
- 基于 LLM 的结构化记忆抽取

---

## 6. 一期数据结构

### 6.1 会话模型

本期建议明确区分三类结构：

#### ChatMessage

最小消息单元：

```json
{
  "role": "user | assistant",
  "content": "..."
}
```

#### ChatTurn

一次用户输入及其系统响应的组合：

```json
{
  "turn_id": 3,
  "user": {...},
  "assistant": {...},
  "mode": "chat | rag_global"
}
```

#### ChatSession

一个完整会话：

```json
{
  "session_id": "session_20260708_xxx",
  "created_at": "...",
  "updated_at": "...",
  "turns": [...]
}
```

### 6.2 路由结果模型

建议路由结果标准化为：

```json
{
  "mode": "chat | rag_global",
  "need_history": true,
  "need_query_transform": false,
  "confidence": 0.91,
  "reason": "命中知识主题词 Cursor"
}
```

### 6.3 查询转换结果模型

建议固定为：

```json
{
  "original_question": "...",
  "retrieval_query": "...",
  "rewritten": true,
  "used_history": true,
  "history_messages": 4,
  "reason": "补全前文省略主语"
}
```

### 6.4 一次响应结果模型

建议前后端统一使用：

```json
{
  "mode": "chat | rag_global | hybrid",
  "answer": "...",
  "sources": [],
  "retrieved_chunks": [],
  "retrieval_query": "...",
  "query_transform": {},
  "router": {},
  "relevance_guard": "keyword_overlap | llm_second_pass | llm_second_fail | not_applicable",
  "relevance_decision": "pass | weak_pass | fail | not_applicable",
  "answer_composition": "kb_only | kb_plus_model | model_only",
  "context_plan": {},
  "memory": {},
  "session": {}
}
```

其中 `context_plan` 当前建议至少包含：

```json
{
  "policy": "rag_detailed",
  "used_session_summary": true,
  "session_summary": "前文摘要：...",
  "selected_history_ids": [5, 6, 7],
  "dropped_history_ids": [1, 2, 3, 4],
  "selected_chunk_ids": ["chunk_a", "chunk_b"],
  "selected_chunk_titles": ["Cursor 保姆级使用指南要点整理-1783411922620.md"],
  "candidate_chunk_count": 10,
  "selected_chunk_count": 4,
  "final_prompt_k": 4,
  "history_budget_chars": 1200,
  "retrieval_budget_chars": 2800
}
```

`memory` 当前建议至少包含：

```json
{
  "recalled": [],
  "written": [],
  "recall_summary": "用户偏好：preferred_language=中文；任务状态（当前任务）：current_task=下一步开始做工具调用增强",
  "written_summary": "会话事实（当前任务）：active_topic=cursor / 收费"
}
```

---

## 7. 路由策略设计

### 7.1 为什么要先路由

并不是每一句用户消息都值得触发检索。如果每句话都强行走 RAG，会带来：

- 延迟变高
- 成本变高
- 简单闲聊被无意义检索干扰
- 不必要的噪音上下文进入回答

因此必须先做一次路由。

### 7.2 本期路由原则

本期路由原则如下：

- 明显闲聊：走 `chat`
- 明显知识问答：走 `rag_global`
- 多轮追问且上下文明显指向知识问题：走 `rag_global`
- 模糊不清的场景：优先让模型判断

### 7.3 路由实现建议

本期建议采用两段式：

#### 第一层：规则快速筛选

低成本处理高置信场景，例如：

- 寒暄类：`你好`、`谢谢`、`你是谁`
- 明显主题词：`Cursor`、`Markdown`、`VSCode`
- 明显追问：`那`、`这个`、`它`、`刚才那个`

#### 第二层：模型判断

当规则无法高置信判断时，调用聊天模型输出结构化路由结果。

例如：

```json
{
  "mode": "rag_global",
  "need_history": true,
  "need_query_transform": true,
  "confidence": 0.84,
  "reason": "用户在追问前文知识点，适合结合历史进行检索"
}
```

---

## 8. 一期 RAGGlobal 分支

### 8.1 输入

- `session_id`
- `user_question`
- `history`
- `top_k`

### 8.2 执行步骤

建议执行顺序如下：

```text
用户消息
  -> Router 判定为 rag_global
  -> Query Transformer 生成 retrieval_query
  -> 以 candidate_k 检索全局知识库
  -> 轻量 rerank
  -> 返回候选召回块
  -> 相关性校验
      -> 首判通过：严格 RAG 回答
      -> 首判失败：调用 LLM 做二次相关性裁决
      -> 二次判定通过：进入严格 RAG 或 Hybrid 软分支
      -> 弱相关但问题属于模糊地带：进入 Hybrid 软分支
      -> 无召回或明显不相关：回退到 chat
  -> ContextManager 选择最终 history / chunks / session_summary
  -> 按 final_prompt_k 组装最终上下文
  -> 组装 Prompt
  -> 调用聊天模型生成答案
  -> 写会话日志
```

### 8.3 一期检索范围

本期只检索：

- 已提前上传并正式入库的全局知识库文档

本期不检索：

- 会话临时附件
- 长期记忆库
- 外部工具结果

---

## 9. 一期 Chat 分支

### 9.1 定义

`chat` 分支表示：当前消息更适合作为普通大模型对话处理，不需要知识库检索。

### 9.2 执行逻辑

```text
用户消息
  -> Router 判定为 chat
  -> 不做知识库检索
  -> 直接调用聊天模型回答
  -> 写会话日志
```

### 9.3 为什么本期必须保留 Chat 分支

如果没有这个分支，系统仍然只是一个“问知识库工具”，不是真正的聊天助手。

保留 Chat 分支后，用户可以自然地：

- 寒暄
- 追问表达方式
- 要求换种说法
- 总结上一轮内容

这会让整体体验更接近真实大模型网站。

---

## 10. 会话日志与评估设计

### 10.1 为什么本期必须做日志

当前项目已经进入“多轮对话 + 查询转换”阶段，单看页面效果已经不足以评估系统质量。必须把每轮的关键中间结果记录下来，才能判断：

- 路由是否判断正确
- 查询转换是否合理
- 检索是否命中正确块
- 回答是否基于正确上下文

### 10.2 建议落盘内容

每轮至少落以下字段：

```json
{
  "session_id": "...",
  "turn_id": 3,
  "logged_at": "...",
  "mode": "chat | rag_global | hybrid",
  "router": {},
  "user_question": "...",
  "history": [],
  "retrieval_query": "...",
  "query_transform": {},
  "relevance_guard": "keyword_overlap | llm_second_pass | llm_second_fail | not_applicable",
  "relevance_decision": "pass | weak_pass | fail | not_applicable",
  "relevance_reason": "...",
  "answer_composition": "kb_only | kb_plus_model | model_only",
  "context_plan.policy": "rag_detailed",
  "context_plan.used_session_summary": true,
  "context_plan.candidate_chunk_count": 10,
  "context_plan.selected_chunk_count": 4,
  "context_plan.final_prompt_k": 4,
  "memory.recall_summary": "...",
  "memory.written_summary": "...",
  "answer": "...",
  "sources": [],
  "retrieved_chunk_count": 4,
  "retrieved_chunks[0].retrieval_path": "text | question | merged | adjacent",
  "retrieved_chunks[0].initial_rank": 1,
  "retrieved_chunks[0].reranked_rank": 1,
  "retrieved_chunks[0].rerank_score": 0.82,
  "retrieved_chunks[0].rerank_reasons": [],
  "retrieved_chunks": []
}
```

### 10.3 本期评估重点

本期最重要的评估不是“工具调用是否成功”，而是以下几项：

- `chat` 与 `rag_global` 的路由是否合理
- `hybrid` 是否准确承接了模糊问题
- 多轮追问场景下 `retrieval_query` 是否补全正确
- 改写后召回块是否更相关
- `candidate_k -> final_prompt_k` 的收缩是否合理
- `session_summary` 是否在长会话里提升了稳定性
- 历史主题切换后，旧主题消息是否被有效降权
- 长期偏好是否只在明确指令下写入
- 一次性指令是否会按回合失效，不污染后续回答
- `active_topic / current_task` 是否会被新任务自然覆盖
- 空召回率是否下降
- `keyword_overlap` 与 `llm_second_pass` 的占比是否符合预期
- `kb_only / kb_plus_model / model_only` 的分布是否合理
- 轻量 rerank 是否把更合适的 chunk 顶到前面
- `text / question / merged / adjacent` 四类命中路径的占比是否合理
- 哪些追问类型最容易失败

---

## 11. 前端方案

### 11.1 统一聊天窗口

前端应从“问答页”升级为“统一聊天窗口”，表现形式参考主流大模型网站：

- 消息流按轮次向下累积
- 输入框固定在底部
- 可以连续追问
- 默认就是聊天体验

### 11.2 调试信息展示

虽然用户体验要尽量自然，但为了当前研发阶段的评估需要，本期建议保留可展开的调试信息：

- 当前路由模式
- 检索用问题
- 相关性判定链路
- top1 轻量 rerank 结果
- 来源文档
- 召回块详情
- 会话日志文件路径

这样既能保证像聊天网站一样自然，又能支持我们当前阶段的技术调试。

---

## 12. 一期与后续能力的边界

本期方案不是终局，而是为后续能力预留结构。

### 12.1 后续可扩展的分支

后续可扩展的执行分支包括：

- `rag_session`
- `memory_recall`
- `tool_call`
- `planner`

未来总链路可以演进成：

```text
用户输入
  -> 会话管理
  -> 路由判断
  -> 查询转换
  -> 相关性判断 / Hybrid 软分支
  -> 分支执行
      -> chat
      -> rag_global
      -> hybrid
      -> rag_session
      -> memory_recall
      -> tool_call
      -> planner
  -> 汇总结果
  -> 回答生成
```

### 12.2 本期要特别避免的事情

为了保证可扩展性，本期要避免：

- 把聊天逻辑和 RAG 逻辑耦合在一个函数里
- 前端依赖后端多套不一致响应结构
- 会话状态只存在前端、不落盘
- 查询转换逻辑散落在多个位置
- 用临时 if/else 把后续扩展点写死

---

## 13. 推荐实施顺序

### 阶段 A：统一路由骨架

目标：

- 建立 `conversation orchestrator`
- 引入 `router`
- 正式区分 `chat` / `rag_global`

### 阶段 B：把当前 RAG 能力接入 `rag_global`

目标：

- 把当前多轮查询转换接入 `rag_global`
- 保留现有全局知识库检索能力
- 统一返回结构

### 阶段 C：把普通聊天接入 `chat`

目标：

- 非检索场景直接调用聊天模型
- 聊天和知识问答共用同一个聊天窗口

### 阶段 D：强化日志与评估

目标：

- 路由日志
- 查询转换日志
- 多轮对话评估脚本

---

## 14. 本期交付标准

本期交付完成后，应满足以下标准：

- 前端只有一个统一聊天入口
- 每轮消息都会经过路由层
- 系统主干至少支持两种正式模式：`chat` 与 `rag_global`
- 对模糊问题具备 `hybrid` 软分支或等价的柔性处理能力
- `rag_global` 分支支持多轮查询转换
- 会话日志可落盘
- 能基于多轮会话数据做人工和脚本评估

如果达到这几个标准，就说明一期架构已经搭起来了，后续再加记忆、附件、工具调用，就不需要推翻现有主干。

---

## 15. 结论

本期技术方案的核心不是“再多做一个页面”或“多加几个字段”，而是把当前项目从一个知识库问答工具，推进为一个统一聊天入口、按需触发 RAG 的助手系统。

一句话概括本期目标：

把系统先做成一个“会聊天、会判断、需要时会查知识库、而且全过程可评估”的助手主干，再在这个主干上逐步扩展记忆、工具调用、任务规划和会话附件能力。

---

## 16. 与 LangChain 的边界

在后续演进中，一个容易出现的问题是：当前这套主干和 LangChain 这类通用框架，看起来是否已经很像，是否应该尽快切换过去。

当前判断是：

- 设计思想上相通，但不在同一层
- 当前项目更像“一个具体助手产品的业务骨架”
- LangChain 更像“通用 LLM / Agent 组件与编排框架”

换句话说：

- 当前项目要先回答的是“这个助手应该怎么判断、怎么回退、怎么选上下文、怎么记忆用户状态”
- LangChain 更擅长回答的是“模型、tool、retriever、history、agent loop 如何标准化组合”

因此，本期主干不应以“尽量贴近 LangChain 抽象”为首要目标，而应以“把当前产品行为跑稳、跑清楚、跑可评估”为首要目标。

### 16.1 当前应保留自研的部分

以下能力与本项目的产品策略高度绑定，当前更适合保留在自研层：

- `chat / rag_global / hybrid` 路由策略
- query transform 的触发时机与改写边界
- relevance guard 与柔性回退策略
- `ContextManager` 的历史裁剪和最终上下文装配
- `Memory` 的结构化 recall / write 规则
- transcript / summary / retrieval trace 的评估落盘

### 16.2 后续可考虑吸收通用框架的部分

当系统后续进入多工具、多 provider、多节点编排阶段时，可以考虑逐步借用或对齐通用框架能力，例如：

- 模型适配层
- retriever 抽象层
- tool 抽象层
- graph / middleware / tracing 运行时能力

这里的原则不是“整体迁移”，而是“业务层继续自研，底层抽象逐步标准化”。

### 16.3 本期对这件事的结论

本期已经搭起来的这一套主干并不是无意义的重复建设。它的核心价值在于：

- 先把当前助手产品真正需要的行为策略确定下来
- 先把可评估、可调试、可演进的主链路稳定下来
- 为后续是否接入 LangChain / LangGraph 留出空间，而不是提前被框架牵着走

因此，本期最重要的不是“是否已经像 LangChain”，而是“是否已经形成了本项目自己的助手运行骨架”。
