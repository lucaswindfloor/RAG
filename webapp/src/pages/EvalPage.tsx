import { useEffect, useState } from 'react'
import { BarChart3, FileJson2, Play } from 'lucide-react'

import PanelCard from '@/components/PanelCard'
import { fetchLatestEval, runEval } from '@/utils/api'
import { useWorkbenchStore } from '@/store/workbench'

export default function EvalPage() {
  const evalSummary = useWorkbenchStore((state) => state.evalSummary)
  const evalRows = useWorkbenchStore((state) => state.evalRows)
  const setEvalResult = useWorkbenchStore((state) => state.setEvalResult)
  const setBusy = useWorkbenchStore((state) => state.setBusy)
  const setError = useWorkbenchStore((state) => state.setError)
  const [topK, setTopK] = useState(3)
  const [reportFile, setReportFile] = useState('eval/reports/workbench_eval.jsonl')

  useEffect(() => {
    void loadLatestEval()
  }, [])

  async function loadLatestEval() {
    try {
      setBusy(true)
      setError('')
      const response = await fetchLatestEval()
      if (response.latest) {
        setEvalResult(response.latest.summary, response.latest.reportRows)
      }
    } catch (error) {
      setError(error instanceof Error ? error.message : '读取评估结果失败')
    } finally {
      setBusy(false)
    }
  }

  async function handleRunEval() {
    try {
      setBusy(true)
      setError('')
      const response = await runEval(topK, reportFile)
      setEvalResult(response.result.summary, response.result.report_rows)
    } catch (error) {
      setError(error instanceof Error ? error.message : '执行评估失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid h-full grid-cols-[420px_minmax(0,1fr)] gap-5">
      <div className="flex flex-col gap-5">
        <PanelCard title="运行评估" eyebrow="Evaluation Runner">
          <div className="space-y-4">
            <label className="block text-sm text-slate-300">
              <div className="mb-2 text-xs uppercase tracking-[0.24em] text-slate-500">Report File</div>
              <input
                value={reportFile}
                onChange={(event) => setReportFile(event.target.value)}
                className="w-full rounded-2xl border border-white/10 bg-[#0d1725] px-4 py-3 text-sm text-white outline-none transition focus:border-cyan-300/30"
              />
            </label>
            <label className="block text-sm text-slate-300">
              <div className="mb-2 text-xs uppercase tracking-[0.24em] text-slate-500">Top-K</div>
              <input
                type="number"
                min={1}
                max={5}
                value={topK}
                onChange={(event) => setTopK(Number(event.target.value))}
                className="w-full rounded-2xl border border-white/10 bg-[#0d1725] px-4 py-3 text-sm text-white outline-none transition focus:border-cyan-300/30"
              />
            </label>
            <button
              type="button"
              onClick={() => void handleRunEval()}
              className="w-full rounded-full bg-cyan-300 px-5 py-3 text-sm font-medium text-slate-950 transition hover:bg-cyan-200"
            >
              <Play className="mr-2 inline h-4 w-4" />
              运行评估
            </button>
          </div>
        </PanelCard>

        <PanelCard title="摘要指标" eyebrow="Summary Metrics">
          {evalSummary ? (
            <div className="grid gap-3">
              <Metric title="总题数" value={String(evalSummary.total)} />
              <Metric title="命中数" value={String(evalSummary.expected_hit_count)} />
              <Metric title="命中率" value={`${(evalSummary.expected_hit_rate * 100).toFixed(2)}%`} />
              <Metric title="平均来源数" value={String(evalSummary.avg_source_count)} />
            </div>
          ) : (
            <div className="text-sm leading-6 text-slate-400">
              还没有读取到评估摘要。点击上方按钮后，这里会显示最新的 `summary.json` 指标。
            </div>
          )}
        </PanelCard>
      </div>

      <PanelCard title="评估明细" eyebrow="Latest Evaluation Report" className="min-h-0">
        {evalSummary ? (
          <div className="space-y-4">
            <div className="rounded-[24px] border border-white/10 bg-[#0d1725] p-4 text-sm text-slate-300">
              <div className="mb-3 flex items-center gap-2 text-white">
                <BarChart3 className="h-4 w-4 text-cyan-200" />
                最近一次评估摘要
              </div>
              <div className="text-xs leading-6 text-slate-400">
                {evalSummary.report_file}
                <br />
                失败问题：{evalSummary.failed_questions.join('；') || '无'}
              </div>
            </div>

            <div className="space-y-3">
              {evalRows.map((row) => (
                <details key={row.index} className="rounded-[24px] border border-white/10 bg-white/[0.03] p-4">
                  <summary className="cursor-pointer list-none">
                    <div className="flex items-center justify-between gap-4">
                      <div>
                        <div className="text-sm font-medium text-white">{row.question}</div>
                        <div className="mt-1 text-xs text-slate-400">
                          命中：{row.expected_hit ? '是' : '否'} · 来源数：{row.source_count}
                        </div>
                      </div>
                      <FileJson2 className="h-4 w-4 text-cyan-200" />
                    </div>
                  </summary>
                  <div className="mt-4 space-y-3 border-t border-white/10 pt-4 text-sm leading-7 text-slate-300">
                    <div><span className="text-slate-500">Expected:</span> {row.expected_answer}</div>
                    <div><span className="text-slate-500">Answer:</span> {row.answer}</div>
                    <div className="grid gap-2">
                      {row.sources.map((source) => (
                        <div key={`${source.source}-${source.title}`} className="rounded-2xl border border-white/10 bg-[#0d1725] px-4 py-3 text-xs text-slate-400">
                          {source.title} · {source.source}
                        </div>
                      ))}
                    </div>
                  </div>
                </details>
              ))}
            </div>
          </div>
        ) : (
          <div className="flex min-h-[420px] items-center justify-center rounded-[28px] border border-dashed border-white/10 bg-white/[0.02] text-sm text-slate-400">
            运行评估后，这里会展示 summary 和逐题明细。
          </div>
        )}
      </PanelCard>
    </div>
  )
}

function Metric({ title, value }: { title: string; value: string }) {
  return (
    <div className="rounded-[24px] border border-white/10 bg-[#0d1725] p-4">
      <div className="text-xs uppercase tracking-[0.24em] text-slate-500">{title}</div>
      <div className="mt-3 text-3xl font-semibold text-white">{value}</div>
    </div>
  )
}
