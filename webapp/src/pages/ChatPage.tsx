import { useState } from 'react'
import { MessagesSquare, RotateCcw, SendHorizonal } from 'lucide-react'

import PanelCard from '@/components/PanelCard'
import { askQuestion } from '@/utils/api'
import { useWorkbenchStore } from '@/store/workbench'

export default function ChatPage() {
  const askResult = useWorkbenchStore((state) => state.askResult)
  const activeSessionId = useWorkbenchStore((state) => state.activeSessionId)
  const chatMessages = useWorkbenchStore((state) => state.chatMessages)
  const chatTurns = useWorkbenchStore((state) => state.chatTurns)
  const addChatTurn = useWorkbenchStore((state) => state.addChatTurn)
  const clearChat = useWorkbenchStore((state) => state.clearChat)
  const setBusy = useWorkbenchStore((state) => state.setBusy)
  const setError = useWorkbenchStore((state) => state.setError)

  const [question, setQuestion] = useState('当前最小版本支持哪些能力？')
  const [topK, setTopK] = useState(3)

  async function handleAsk() {
    if (!question.trim()) {
      setError('请输入问题')
      return
    }
    try {
      setBusy(true)
      setError('')
      const currentQuestion = question.trim()
      const response = await askQuestion(currentQuestion, topK, chatMessages, activeSessionId)
      addChatTurn(currentQuestion, response.result)
      setQuestion('')
    } catch (error) {
      setError(error instanceof Error ? error.message : '问答失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid h-full grid-cols-[minmax(0,1.2fr)_440px] gap-5">
      <div className="flex min-h-0 flex-col gap-5">
        <PanelCard title="知识问答" eyebrow="Ask Against Local RAG">
          <div className="rounded-[28px] border border-white/10 bg-[#08101c] p-4">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <div className="text-xs uppercase tracking-[0.24em] text-cyan-200/65">多轮会话模式</div>
                <div className="mt-1 text-[11px] text-slate-500">
                  {activeSessionId ? `session: ${activeSessionId}` : 'session 将在首轮对话后自动创建'}
                </div>
              </div>
              <button
                type="button"
                onClick={clearChat}
                className="rounded-full border border-white/10 px-3 py-1.5 text-xs text-slate-300 transition hover:border-cyan-300/40 hover:text-cyan-100"
              >
                <RotateCcw className="mr-1 inline h-3.5 w-3.5" />
                清空会话
              </button>
            </div>
            <div className="mb-4 max-h-[360px] space-y-3 overflow-y-auto rounded-[24px] border border-white/5 bg-white/[0.02] p-3">
              {chatTurns.length ? (
                chatTurns.map((turn) => (
                  <div key={turn.id} className="space-y-3">
                    <div className="ml-auto max-w-[85%] rounded-[22px] bg-cyan-300 px-4 py-3 text-sm leading-7 text-slate-950">
                      {turn.user.content}
                    </div>
                    <div className="max-w-[90%] rounded-[22px] border border-white/10 bg-[#0d1725] px-4 py-3 text-sm leading-7 text-slate-100 whitespace-pre-wrap">
                      {turn.assistant?.answer}
                    </div>
                    {turn.assistant?.query_transform?.rewritten ? (
                      <div className="max-w-[90%] rounded-[18px] border border-amber-300/15 bg-amber-300/5 px-4 py-3 text-xs leading-6 text-amber-100/90">
                        <div className="uppercase tracking-[0.2em] text-amber-200/70">检索用问题</div>
                        <div className="mt-1">{turn.assistant.query_transform.retrieval_query}</div>
                      </div>
                    ) : null}
                  </div>
                ))
              ) : (
                <div className="flex min-h-[180px] items-center justify-center rounded-[20px] border border-dashed border-white/10 text-sm text-slate-400">
                  这里会按聊天窗口的形式保留多轮问题与回答，方便追问和观察查询转换效果。
                </div>
              )}
            </div>
            <textarea
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              rows={5}
              className="w-full resize-none border-none bg-transparent text-sm leading-7 text-slate-100 outline-none placeholder:text-slate-500"
              placeholder="输入你的问题，例如：这个知识库现在有哪些核心能力？"
            />
            <div className="mt-4 flex items-center justify-between border-t border-white/10 pt-4">
              <label className="flex items-center gap-3 text-sm text-slate-300">
                <span>Top-K</span>
                <input
                  type="range"
                  min={1}
                  max={5}
                  value={topK}
                  onChange={(event) => setTopK(Number(event.target.value))}
                  className="accent-cyan-300"
                />
                <span className="rounded-full border border-white/10 px-3 py-1 text-xs text-cyan-200">{topK}</span>
              </label>
              <button
                type="button"
                onClick={() => void handleAsk()}
                className="rounded-full bg-cyan-300 px-5 py-2.5 text-sm font-medium text-slate-950 transition hover:bg-cyan-200"
              >
                <SendHorizonal className="mr-2 inline h-4 w-4" />
                发起问答
              </button>
            </div>
          </div>
        </PanelCard>

        <PanelCard title="回答结果" eyebrow="Final Answer" className="min-h-0 flex-1">
          {askResult ? (
            <div className="space-y-5">
              <div className="rounded-[22px] border border-cyan-300/10 bg-cyan-300/5 px-4 py-3 text-xs leading-6 text-cyan-100">
                <div className="uppercase tracking-[0.2em] text-cyan-200/70">当前检索问题</div>
                <div className="mt-1 text-sm">{askResult.retrieval_query || '未提供'}</div>
              </div>
              {askResult.session ? (
                <div className="rounded-[22px] border border-emerald-300/10 bg-emerald-300/5 px-4 py-3 text-xs leading-6 text-emerald-100">
                  <div className="uppercase tracking-[0.2em] text-emerald-200/70">会话日志</div>
                  <div className="mt-1">session_id: {askResult.session.session_id}</div>
                  <div>turn_id: {askResult.session.turn_id}</div>
                  <div>log_file: {askResult.session.log_file}</div>
                  <div>summary_file: {askResult.session.summary_file}</div>
                </div>
              ) : null}
              <article className="rounded-[28px] border border-white/10 bg-[#0d1725] p-5 text-sm leading-7 text-slate-100 whitespace-pre-wrap">
                {askResult.answer}
              </article>
              <div>
                <div className="mb-3 text-xs uppercase tracking-[0.24em] text-cyan-200/65">引用来源</div>
                <div className="grid gap-3">
                  {askResult.sources.map((source) => (
                    <div
                      key={`${source.source}-${source.title}`}
                      className="rounded-[22px] border border-white/10 bg-white/[0.03] px-4 py-3"
                    >
                      <div className="text-sm font-medium text-white">{source.title}</div>
                      <div className="mt-1 text-xs text-slate-400">{source.source}</div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <div className="flex h-full min-h-[320px] items-center justify-center rounded-[28px] border border-dashed border-white/10 bg-white/[0.02] text-sm text-slate-400">
              先在上方输入问题并发起问答，这里会展示最终回答和引用来源。
            </div>
          )}
        </PanelCard>
      </div>

      <PanelCard title="召回详情" eyebrow="Debug Chunks">
        {askResult?.retrieved_chunks?.length ? (
          <div className="space-y-3">
            {askResult.retrieved_chunks.map((chunk, index) => (
              <details
                key={chunk.chunk_id}
                className="rounded-[22px] border border-white/10 bg-[#0d1725] p-4"
              >
                <summary className="cursor-pointer list-none">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <div className="text-sm font-medium text-white">
                        Chunk {index + 1} · {chunk.metadata?.title || '未知文件'}
                      </div>
                      <div className="mt-1 text-xs text-slate-400">{chunk.metadata?.source}</div>
                    </div>
                    <div className="rounded-full border border-cyan-300/20 bg-cyan-300/10 px-3 py-1 text-xs text-cyan-100">
                      score: {chunk.score ?? 'n/a'}
                    </div>
                  </div>
                </summary>
                <div className="mt-4 border-t border-white/10 pt-4 text-sm leading-7 text-slate-300">
                  {chunk.text}
                </div>
              </details>
            ))}
          </div>
        ) : (
          <div className="flex min-h-[320px] items-center justify-center rounded-[28px] border border-dashed border-white/10 bg-white/[0.02] text-sm text-slate-400">
            <MessagesSquare className="mr-2 h-4 w-4" />
            发起问答后，这里会展示召回的 chunk 细节。
          </div>
        )}
      </PanelCard>
    </div>
  )
}
