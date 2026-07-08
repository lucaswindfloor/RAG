# Minimal RAG

一个最小可运行、可扩展的 RAG 骨架，当前目标是先跑通单轮问答闭环。

## 当前能力

- 读取 `data/` 下的 `.md` 和 `.txt` 文件
- 固定窗口切块
- 使用 embedding 写入本地 Chroma
- 支持基于文档哈希的增量入库
- 基于 Top-K 召回上下文
- 支持统一聊天入口下的 `chat / rag_global / hybrid` 路由
- 支持首批工具调用：计算器、天气、联网搜索
- 调用聊天模型生成答案
- 提供本地 `eval` 样例集、JSONL 明细报告和 `summary.json`

## 路线图

- 统一助手主干的一期方案：[ASSISTANT_PHASE1_PLAN.md](file:///d:/PythonProject/PythonProject/RAG2/RAG2/ASSISTANT_PHASE1_PLAN.md)
- 从当前主干演进到任务型产业分析智能体的路线图：[INDUSTRY_AGENT_ROADMAP.md](file:///d:/PythonProject/PythonProject/RAG2/RAG2/INDUSTRY_AGENT_ROADMAP.md)

## 安装

```bash
python -m pip install -r requirements.txt
```

## 配置

复制 `.env.example` 为 `.env`，并填写真实值：

```bash
CHAT_API_KEY=...
CHAT_BASE_URL=...
CHAT_MODEL=...

EMBEDDING_API_KEY=...
EMBEDDING_BASE_URL=...
EMBEDDING_MODEL=...

SERPAPI_API_KEY=...
```

注意：

- 聊天模型和 embedding 模型分开配置，不要默认绑死在同一个 provider 上
- 联网搜索依赖 `SERPAPI_API_KEY`
- 联网搜索默认会先尝试 `SerpApi`，失败后回退到 `DuckDuckGo HTML`
- 天气工具默认使用公共天气接口，无需额外 key

## 命令

```bash
python main.py ingest
python main.py ingest --sync-delete
python main.py ask "当前最小版本支持哪些能力？"
python main.py ask "calc: (15.5 + 23) * 0.8"
python main.py ask "上海天气怎么样"
python main.py ask "search: LangGraph tool calling"
python main.py eval
python main.py eval --report-file eval/reports/manual_run.jsonl
```

- `ingest` 默认按 `doc_id + file_hash` 做增量入库
- `ingest --sync-delete` 会删除索引中已不存在于 `data/` 目录的文档
- `eval` 默认会在 `eval/reports/` 下生成时间戳报告
- `eval` 会同时生成一份同名的 `.summary.json`
- `answerer` 返回的 `sources` 已按 `source + title` 去重
- 高置信工具意图会直接走 `tool_call`，不进入知识库检索
- 非工具问题仍按 `chat / rag_global / hybrid` 路径处理

## 目录

- `rag/loader.py`：文档加载
- `rag/ingest.py`：切块、向量化、入库
- `rag/retriever.py`：向量检索
- `rag/answerer.py`：回答生成
- `rag/tool_router.py`：工具意图识别与参数提取
- `rag/tool_executor.py`：工具执行协调器
- `rag/tools/`：首批工具实现
- `data/`：知识库源文件
- `eval/qa.jsonl`：本地评估样例
