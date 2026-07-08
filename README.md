# Minimal RAG

一个最小可运行、可扩展的 RAG 骨架，当前目标是先跑通单轮问答闭环。

## 当前能力

- 读取 `data/` 下的 `.md` 和 `.txt` 文件
- 固定窗口切块
- 使用 embedding 写入本地 Chroma
- 支持基于文档哈希的增量入库
- 基于 Top-K 召回上下文
- 调用聊天模型生成答案
- 提供本地 `eval` 样例集、JSONL 明细报告和 `summary.json`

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
```

注意：聊天模型和 embedding 模型分开配置，不要默认绑死在同一个 provider 上。

## 命令

```bash
python main.py ingest
python main.py ingest --sync-delete
python main.py ask "当前最小版本支持哪些能力？"
python main.py eval
python main.py eval --report-file eval/reports/manual_run.jsonl
```

- `ingest` 默认按 `doc_id + file_hash` 做增量入库
- `ingest --sync-delete` 会删除索引中已不存在于 `data/` 目录的文档
- `eval` 默认会在 `eval/reports/` 下生成时间戳报告
- `eval` 会同时生成一份同名的 `.summary.json`
- `answerer` 返回的 `sources` 已按 `source + title` 去重

## 目录

- `rag/loader.py`：文档加载
- `rag/ingest.py`：切块、向量化、入库
- `rag/retriever.py`：向量检索
- `rag/answerer.py`：回答生成
- `data/`：知识库源文件
- `eval/qa.jsonl`：本地评估样例
