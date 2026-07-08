import { useMemo, useState } from 'react'
import { Bot, FileSearch, MessageSquareDashed, RotateCcw, SendHorizonal, Sparkles } from 'lucide-react'

import PanelCard from '@/components/PanelCard'
import { askQuestion } from '@/utils/api'
import { useWorkbenchStore } from '@/store/workbench'

export default function AssistantPage() {
  const askResult = useWorkbenchStore((state) => state.askResult)
  const activeSessionId = useWorkbenchStore((state) => state.activeSessionId)
  const chatMessages = useWorkbenchStore((state) => state.chatMessages)
  const chatTurns = useWorkbenchStore((state) => state.chatTurns)
  const addChatTurn = useWorkbenchStore((state) => state.addChatTurn)
  const clearChat = useWorkbenchStore((state) => state.clearChat)
  const setBusy = useWorkbenchStore((state) => state.setBusy)
  const setError = useWorkbenchStore((state) => state.setError)

  const [question, setQuestion] = useState('')
  const [topK, setTopK] = useState(3)

  const quickPrompts = useMemo(
    () => [
      'Cursor 有哪些对话模式？',
      '免费版和 Pro 版有什么区别？',
      '如何把 Cursor 设置成中文？',
      '结合前面的回答，帮我总结一下重点。',
    ],
    [],
  )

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
    <div className="grid h-full grid-cols-[minmax(0,1.5fr)_380px] gap-5">
      <div className="flex min-h-0 flex-col">
        <PanelCard
          title="智能助手"
          eyebrow="Chat First, RAG On Demand"
          className="flex min-h-0 flex-1 flex-col"
          action={
            <button
              type="button"
              onClick={clearChat}
              className="rounded-full border border-white/10 px-4 py-2 text-xs text-slate-300 transition hover:border-cyan-300/40 hover:text-cyan-100"
            >
              <RotateCcw className="mr-2 inline h-3.5 w-3.5" />
              新会话
            </button>
          }
        >
          <div className="mb-5 flex items-center justify-between rounded-[24px] border border-white/10 bg-[#0a111d] px-4 py-3 text-xs text-slate-300">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-cyan-200" />
              <span>统一聊天入口</span>
              <span className="text-slate-500">支持多轮对话、查询转换和知识库检索</span>
            </div>
            <div className="text-[11px] text-slate-500">
              {activeSessionId ? `session: ${activeSessionId}` : '首轮对话后自动创建 session'}
            </div>
          </div>

          <div className="mb-5 flex-1 overflow-y-auto rounded-[28px] border border-white/10 bg-[#08101c] p-4">
            {chatTurns.length ? (
              <div className="space-y-5">
                {chatTurns.map((turn) => (
                  <div key={turn.id} className="space-y-3">
                    <div className="flex justify-end">
                      <div className="max-w-[82%] rounded-[24px] bg-cyan-300 px-4 py-3 text-sm leading-7 text-slate-950">
                        {turn.user.content}
                      </div>
                    </div>

                    <div className="flex items-start gap-3">
                      <div className="mt-1 flex h-9 w-9 shrink-0 items-center justify-center rounded-2xl border border-white/10 bg-white/[0.06]">
                        <Bot className="h-4 w-4 text-cyan-200" />
                      </div>
                      <div className="min-w-0 max-w-[88%] space-y-3">
                        <div className="rounded-[24px] border border-white/10 bg-[#0d1725] px-4 py-3 text-sm leading-7 text-slate-100 whitespace-pre-wrap">
                          {turn.assistant?.answer}
                        </div>

                        {turn.assistant?.mode ? (
                          <div className="flex flex-wrap gap-2 text-xs">
                            <div className="rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 text-slate-300">
                              mode: {turn.assistant.mode}
                            </div>
                            {turn.assistant.answer_style ? (
                              <div className="rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 text-slate-300">
                                style: {turn.assistant.answer_style}
                              </div>
                            ) : null}
                            {turn.assistant.answer_composition ? (
                              <div className="rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 text-slate-300">
                                composition: {turn.assistant.answer_composition}
                              </div>
                            ) : null}
                            {turn.assistant.router?.matched_rule ? (
                              <div className="rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 text-slate-300">
                                route: {turn.assistant.router.matched_rule}
                              </div>
                            ) : null}
                            {turn.assistant.mode === 'hybrid' ? (
                              <div className="rounded-full border border-cyan-300/20 bg-cyan-300/10 px-3 py-1 text-cyan-100">
                                hybrid
                              </div>
                            ) : null}
                            {turn.assistant.fallback?.triggered ? (
                              <div className="rounded-full border border-amber-300/20 bg-amber-300/10 px-3 py-1 text-amber-100">
                                fallback: rag -&gt; chat
                              </div>
                            ) : null}
                          </div>
                        ) : null}

                        {turn.assistant?.fallback?.triggered ? (
                          <div className="rounded-[18px] border border-amber-300/15 bg-amber-300/5 px-4 py-3 text-xs leading-6 text-amber-100/90">
                            <div className="uppercase tracking-[0.2em] text-amber-200/70">回退说明</div>
                            <div className="mt-1">{turn.assistant.fallback.reason}</div>
                            {turn.assistant.fallback.probe_reason ? (
                              <div className="mt-1 text-amber-100/70">{turn.assistant.fallback.probe_reason}</div>
                            ) : null}
                            {turn.assistant.fallback.candidate_titles?.length ? (
                              <div className="mt-2 text-amber-100/70">
                                候选文档：{turn.assistant.fallback.candidate_titles.join('、')}
                              </div>
                            ) : null}
                          </div>
                        ) : null}

                        {turn.assistant?.query_transform?.rewritten ? (
                          <div className="rounded-[18px] border border-amber-300/15 bg-amber-300/5 px-4 py-3 text-xs leading-6 text-amber-100/90">
                            <div className="uppercase tracking-[0.2em] text-amber-200/70">检索用问题</div>
                            <div className="mt-1">{turn.assistant.query_transform.retrieval_query}</div>
                          </div>
                        ) : null}

                        {turn.assistant?.relevance_decision && turn.assistant.relevance_decision !== 'not_applicable' ? (
                          <div className="rounded-[18px] border border-cyan-300/15 bg-cyan-300/5 px-4 py-3 text-xs leading-6 text-cyan-100/90">
                            <div className="uppercase tracking-[0.2em] text-cyan-200/70">相关性判定</div>
                            {turn.assistant.relevance_guard ? (
                              <div className="mt-1">guard: {turn.assistant.relevance_guard}</div>
                            ) : null}
                            <div className="mt-1">decision: {turn.assistant.relevance_decision}</div>
                            {turn.assistant.relevance_reason ? (
                              <div className="mt-1 text-cyan-100/75">{turn.assistant.relevance_reason}</div>
                            ) : null}
                            {turn.assistant.hybrid_reason ? (
                              <div className="mt-1 text-cyan-100/75">hybrid: {turn.assistant.hybrid_reason}</div>
                            ) : null}
                          </div>
                        ) : null}

                        {turn.assistant?.retrieved_chunks?.[0]?.rerank_score != null ? (
                          <div className="rounded-[18px] border border-violet-300/15 bg-violet-300/5 px-4 py-3 text-xs leading-6 text-violet-100/90">
                            <div className="uppercase tracking-[0.2em] text-violet-200/70">轻量重排</div>
                            <div className="mt-1">
                              top1: {turn.assistant.retrieved_chunks[0].metadata.title || '未知标题'}
                            </div>
                            <div className="mt-1">
                              rank: {turn.assistant.retrieved_chunks[0].initial_rank ?? '-'} -&gt;{' '}
                              {turn.assistant.retrieved_chunks[0].reranked_rank ?? '-'}
                            </div>
                            <div className="mt-1">
                              score: {turn.assistant.retrieved_chunks[0].rerank_score}
                              {turn.assistant.retrieved_chunks[0].retrieval_path
                                ? ` | path: ${turn.assistant.retrieved_chunks[0].retrieval_path}`
                                : ''}
                            </div>
                            {turn.assistant.retrieved_chunks[0].rerank_reasons?.length ? (
                              <div className="mt-1 text-violet-100/75">
                                {turn.assistant.retrieved_chunks[0].rerank_reasons?.slice(0, 4).join('；')}
                              </div>
                            ) : null}
                          </div>
                        ) : null}

                        {turn.assistant?.context_plan ? (
                          <div className="rounded-[18px] border border-emerald-300/15 bg-emerald-300/5 px-4 py-3 text-xs leading-6 text-emerald-100/90">
                            <div className="uppercase tracking-[0.2em] text-emerald-200/70">上下文计划</div>
                            <div className="mt-1">policy: {turn.assistant.context_plan.policy}</div>
                            <div className="mt-1">
                              question_type: {turn.assistant.context_plan.question_type ?? 'unknown'}
                            </div>
                            <div className="mt-1">
                              history: {turn.assistant.context_plan.selected_history_ids.join(', ') || '-'}
                            </div>
                            <div className="mt-1">
                              chunk_titles:{' '}
                              {turn.assistant.context_plan.selected_chunk_titles.join('、') ||
                                (turn.assistant.context_plan.selected_chunk_ids.length
                                  ? turn.assistant.context_plan.selected_chunk_ids.join('、')
                                  : '-')}
                            </div>
                            <div className="mt-1 text-emerald-100/75">
                              budget: history {turn.assistant.context_plan.history_budget_chars} | retrieval{' '}
                              {turn.assistant.context_plan.retrieval_budget_chars}
                            </div>
                            <div className="mt-1 text-emerald-100/75">
                              candidate -&gt; final: {turn.assistant.context_plan.candidate_chunk_count ?? 0} -&gt;{' '}
                              {turn.assistant.context_plan.selected_chunk_count ?? 0} | final_k:{' '}
                              {turn.assistant.context_plan.final_prompt_k ?? turn.assistant.context_plan.max_chunks_for_prompt}
                            </div>
                            <div className="mt-1 text-emerald-100/75">
                              preferred_chunks: {turn.assistant.context_plan.preferred_chunk_types?.join(', ') || '-'}
                            </div>
                            <div className="mt-1 text-emerald-100/75">
                              session_summary: {turn.assistant.context_plan.used_session_summary ? 'on' : 'off'}
                            </div>
                            {turn.assistant.context_plan.used_session_summary &&
                            turn.assistant.context_plan.session_summary ? (
                              <div className="mt-1 text-emerald-100/70">
                                {turn.assistant.context_plan.session_summary}
                              </div>
                            ) : null}
                          </div>
                        ) : null}

                        {turn.assistant?.memory ? (
                          <div className="rounded-[18px] border border-fuchsia-300/15 bg-fuchsia-300/5 px-4 py-3 text-xs leading-6 text-fuchsia-100/90">
                            <div className="uppercase tracking-[0.2em] text-fuchsia-200/70">记忆</div>
                            <div className="mt-1 text-fuchsia-100/75">
                              recalled: {turn.assistant.memory.recalled.length} | written: {turn.assistant.memory.written.length}
                            </div>
                            <div className="mt-1">recall: {turn.assistant.memory.recall_summary || '-'}</div>
                            <div className="mt-1">write: {turn.assistant.memory.written_summary || '-'}</div>
                          </div>
                        ) : null}

                        {turn.assistant?.sources?.length ? (
                          <div className="flex flex-wrap gap-2">
                            {turn.assistant.sources.map((source) => (
                              <div
                                key={`${turn.id}-${source.source}-${source.title}`}
                                className="rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 text-xs text-slate-300"
                              >
                                {source.title}
                              </div>
                            ))}
                          </div>
                        ) : null}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="flex h-full min-h-[420px] flex-col items-center justify-center text-center">
                <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-3xl border border-cyan-300/20 bg-cyan-300/10">
                  <MessageSquareDashed className="h-6 w-6 text-cyan-200" />
                </div>
                <div className="text-lg font-medium text-white">开始一段像大模型网站一样的连续对话</div>
                <p className="mt-2 max-w-2xl text-sm leading-7 text-slate-400">
                  系统会保留多轮历史。在后续接入路由器后，这里将统一承载普通聊天和按需 RAG。
                </p>
                <div className="mt-6 flex flex-wrap justify-center gap-3">
                  {quickPrompts.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      onClick={() => setQuestion(prompt)}
                      className="rounded-full border border-white/10 bg-white/[0.03] px-4 py-2 text-sm text-slate-300 transition hover:border-cyan-300/40 hover:text-white"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="rounded-[28px] border border-white/10 bg-[#08101c] p-4">
            <textarea
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              rows={4}
              className="w-full resize-none border-none bg-transparent text-sm leading-7 text-slate-100 outline-none placeholder:text-slate-500"
              placeholder="像在 DeepSeek 一样连续提问。后续将支持自动判断是否触发知识库检索。"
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
                发送
              </button>
            </div>
          </div>
        </PanelCard>
      </div>

      <div className="flex min-h-0 flex-col gap-5">
        <PanelCard title="会话状态" eyebrow="Session State">
          <div className="space-y-3 text-sm text-slate-300">
            <div className="rounded-[22px] border border-white/10 bg-[#0d1725] px-4 py-3">
              <div className="text-xs uppercase tracking-[0.2em] text-cyan-200/70">当前 session</div>
              <div className="mt-2 break-all text-slate-100">{activeSessionId || '尚未创建'}</div>
            </div>
            <div className="rounded-[22px] border border-white/10 bg-[#0d1725] px-4 py-3">
              <div className="text-xs uppercase tracking-[0.2em] text-cyan-200/70">当前模式</div>
              <div className="mt-2 text-slate-100">{askResult?.mode || '尚未触发'}</div>
              {askResult?.router ? (
                <div className="mt-2 text-xs leading-6 text-slate-400">
                  <div>reason: {askResult.router.reason}</div>
                  <div>rule: {askResult.router.matched_rule}</div>
                  <div>confidence: {askResult.router.confidence}</div>
                  {askResult.relevance_guard ? <div>guard: {askResult.relevance_guard}</div> : null}
                  {askResult.relevance_decision ? <div>relevance: {askResult.relevance_decision}</div> : null}
                  {askResult.answer_composition ? <div>composition: {askResult.answer_composition}</div> : null}
                  {askResult.context_plan ? <div>context: {askResult.context_plan.policy}</div> : null}
                  {askResult.memory?.recall_summary ? <div>memory: {askResult.memory.recall_summary}</div> : null}
                  {askResult.hybrid_reason ? <div>hybrid: {askResult.hybrid_reason}</div> : null}
                  {askResult.fallback?.triggered ? <div>fallback: {askResult.fallback.reason}</div> : null}
                </div>
              ) : (
                <div className="mt-2 text-xs leading-6 text-slate-400">统一聊天入口，系统会自动判断是否触发知识库检索。</div>
              )}
            </div>
            {askResult?.session ? (
              <div className="rounded-[22px] border border-white/10 bg-[#0d1725] px-4 py-3 text-xs leading-6 text-slate-300">
                <div className="uppercase tracking-[0.2em] text-cyan-200/70">会话日志</div>
                <div className="mt-2">turn_id: {askResult.session.turn_id}</div>
                <div>log_file: {askResult.session.log_file}</div>
                <div>summary_file: {askResult.session.summary_file}</div>
                {askResult.session.transcript_file ? <div>transcript_file: {askResult.session.transcript_file}</div> : null}
              </div>
            ) : null}
          </div>
        </PanelCard>

        <PanelCard title="知识库触发提示" eyebrow="RAG Trigger">
          <div className="space-y-3 text-sm leading-7 text-slate-300">
            <div className="flex items-start gap-3 rounded-[22px] border border-white/10 bg-[#0d1725] px-4 py-3">
              <FileSearch className="mt-1 h-4 w-4 text-cyan-200" />
              <div>
                <div className="font-medium text-white">后续目标</div>
                <p className="mt-1 text-slate-400">
                  在这里统一处理普通聊天和按需 RAG。比如提到 `Cursor`、`Markdown` 等知识主题时，系统自动判断是否触发知识库检索。
                </p>
              </div>
            </div>

            <div className="rounded-[22px] border border-dashed border-white/10 bg-white/[0.02] px-4 py-3 text-xs leading-6 text-slate-400">
              当前页面先解决交互形态问题，现有 `/chat` 页面保留为 RAG 调试页，后续再把路由器正式接到这个“智能助手”入口上。
            </div>
          </div>
        </PanelCard>
      </div>
    </div>
  )
}
