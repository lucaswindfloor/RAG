import { useEffect, useMemo, useState } from 'react'
import { CloudUpload, FolderSync, RefreshCcw, Eye } from 'lucide-react'

import PanelCard from '@/components/PanelCard'
import {
  fetchFiles,
  fetchLatestManifest,
  previewChunks,
  runIngest,
  uploadFiles,
  type ChunkPreviewResult,
  type LatestManifestResult,
  type ManifestRecord,
} from '@/utils/api'
import { useWorkbenchStore } from '@/store/workbench'

type ManifestIssueFilter = 'all' | 'flagged' | 'too_short' | 'too_long' | 'no_summary' | 'no_questions'
type ManifestView = 'all' | 'original' | 'derived'

export default function KnowledgePage() {
  const files = useWorkbenchStore((state) => state.files)
  const ingestSummary = useWorkbenchStore((state) => state.ingestSummary)
  const busy = useWorkbenchStore((state) => state.isBusy)
  const setFiles = useWorkbenchStore((state) => state.setFiles)
  const setIngestSummary = useWorkbenchStore((state) => state.setIngestSummary)
  const setBusy = useWorkbenchStore((state) => state.setBusy)
  const setError = useWorkbenchStore((state) => state.setError)
  const [syncDelete, setSyncDelete] = useState(false)
  
  // Chunk preview state
  const [previewFile, setPreviewFile] = useState<string | null>(null)
  const [previewResult, setPreviewResult] = useState<ChunkPreviewResult | null>(null)
  const [chunkSize, setChunkSize] = useState(800)
  const [overlap, setOverlap] = useState(120)
  const [strategy, setStrategy] = useState<'heading' | 'paragraph' | 'fixed' | 'semantic'>('semantic')
  const [saveToFile, setSaveToFile] = useState(true)
  const [manifestData, setManifestData] = useState<LatestManifestResult | null>(null)
  const [manifestQuery, setManifestQuery] = useState('')
  const [manifestType, setManifestType] = useState('all')
  const [manifestIssue, setManifestIssue] = useState<ManifestIssueFilter>('all')
  const [manifestView, setManifestView] = useState<ManifestView>('all')

  useEffect(() => {
    void refreshDashboard()
  }, [manifestView])

  async function refreshDashboard() {
    try {
      setBusy(true)
      setError('')
      const [filesResponse, manifestResponse] = await Promise.all([
        fetchFiles(),
        fetchLatestManifest(manifestView),
      ])
      setFiles(filesResponse.files)
      setManifestData(manifestResponse.latest)
    } catch (error) {
      setError(error instanceof Error ? error.message : '获取工作台数据失败')
    } finally {
      setBusy(false)
    }
  }

  async function handleUpload(event: React.ChangeEvent<HTMLInputElement>) {
    const selectedFiles = Array.from(event.target.files ?? [])
    if (selectedFiles.length === 0) {
      return
    }
    try {
      setBusy(true)
      setError('')
      
      // Step 1: Upload files to data directory
      await uploadFiles(selectedFiles)
      
      // Step 2: Auto-trigger incremental ingest after upload
      const response = await runIngest(syncDelete)
      setIngestSummary(response.result)
      await refreshDashboard()
      
      // Show success message
      const { docs_new, docs_updated, chunks_added } = response.result
      if (docs_new > 0 || docs_updated > 0) {
        console.log(`✅ 入库完成: 新增${docs_new}个文档, 更新${docs_updated}个文档, 新增${chunks_added}个文本块`)
      }
    } catch (error) {
      setError(error instanceof Error ? error.message : '操作失败')
    } finally {
      setBusy(false)
      event.target.value = ''
    }
  }

  async function handleIngest() {
    try {
      setBusy(true)
      setError('')
      const response = await runIngest(syncDelete)
      setIngestSummary(response.result)
      await refreshDashboard()
    } catch (error) {
      setError(error instanceof Error ? error.message : '入库失败')
    } finally {
      setBusy(false)
    }
  }

  async function handlePreview(filePath: string) {
    try {
      setBusy(true)
      setError('')
      setPreviewFile(filePath)
      const response = await previewChunks(filePath, chunkSize, overlap, strategy, saveToFile)
      setPreviewResult(response.result)
      
      // Show success message if saved to file
      if (response.result.saved_to) {
        console.log(`✅ 切分结果已保存到: ${response.result.saved_to}`)
        console.log(`   共保存 ${response.result.total_chunks_saved} 个 chunks`)
      }
    } catch (error) {
      setError(error instanceof Error ? error.message : '预览失败')
      setPreviewResult(null)
    } finally {
      setBusy(false)
    }
  }

  function closePreview() {
    setPreviewFile(null)
    setPreviewResult(null)
  }

  const summaryItems = useMemo(
    () => [
      { label: '总文档', value: ingestSummary?.docs_total ?? files.length },
      { label: '新增', value: ingestSummary?.docs_new ?? 0 },
      { label: '更新', value: ingestSummary?.docs_updated ?? 0 },
      { label: '新增块', value: ingestSummary?.chunks_added ?? 0 },
    ],
    [files.length, ingestSummary],
  )

  const manifestTypeOptions = useMemo(() => {
    const types = new Set<string>()
    manifestData?.records.forEach((record) => {
      if (record.meta.chunk_type) {
        types.add(record.meta.chunk_type)
      }
    })
    return ['all', ...Array.from(types).sort()]
  }, [manifestData])

  const filteredManifestRecords = useMemo(() => {
    if (!manifestData) {
      return []
    }

    const keyword = manifestQuery.trim().toLowerCase()
    return manifestData.records.filter((record) => {
      const meta = record.meta
      const flags = meta.quality_flags ?? {}
      const hasSummary = Boolean((meta.summary ?? '').trim())
      const hasQuestions = (meta.questions ?? []).length > 0
      const matchesType = manifestType === 'all' || meta.chunk_type === manifestType
      const matchesIssue = (
        manifestIssue === 'all'
        || (manifestIssue === 'flagged' && Object.values(flags).some(Boolean))
        || (manifestIssue === 'too_short' && Boolean(flags.too_short))
        || (manifestIssue === 'too_long' && Boolean(flags.too_long))
        || (manifestIssue === 'no_summary' && !hasSummary)
        || (manifestIssue === 'no_questions' && !hasQuestions)
      )

      if (!matchesType || !matchesIssue) {
        return false
      }

      if (!keyword) {
        return true
      }

      const searchable = [
        record.text,
        meta.title,
        meta.source_rel,
        meta.source,
        meta.heading_path,
        meta.summary,
        ...(meta.headings ?? []),
        ...(meta.questions ?? []),
      ]
        .filter(Boolean)
        .join('\n')
        .toLowerCase()

      return searchable.includes(keyword)
    })
  }, [manifestData, manifestIssue, manifestQuery, manifestType])

  return (
    <div className="grid h-full grid-cols-[minmax(0,1.25fr)_420px] gap-5">
      <div className="flex min-h-0 flex-col gap-5">
        <PanelCard
          title="文件上传与增量入库"
          eyebrow="Knowledge Control"
          action={
            <button
              type="button"
              onClick={() => void refreshDashboard()}
              className="rounded-full border border-white/10 px-4 py-2 text-xs text-slate-300 transition hover:border-cyan-300/30 hover:text-white"
            >
              <RefreshCcw className="mr-2 inline h-3.5 w-3.5" />
              刷新列表
            </button>
          }
        >
          <label className="group flex cursor-pointer flex-col rounded-[28px] border border-dashed border-cyan-300/25 bg-cyan-300/[0.04] px-6 py-8 transition hover:border-cyan-300/45 hover:bg-cyan-300/[0.08]">
            <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-cyan-300/20 bg-[#081728] text-cyan-200">
              <CloudUpload className="h-6 w-6" />
            </div>
            <div className="text-lg font-medium text-white">拖拽或选择文件上传到知识库</div>
            <div className="mt-2 text-sm leading-6 text-slate-300">
              当前仅支持 `.md` 与 `.txt`，文件会直接写入项目 `data/` 目录，随后可执行增量入库。
            </div>
            <input
              type="file"
              accept=".md,.txt"
              multiple
              className="hidden"
              onChange={(event) => void handleUpload(event)}
            />
          </label>

          <div className="mt-5 flex items-center justify-between rounded-[24px] border border-white/10 bg-white/[0.03] p-4">
            <label className="flex items-center gap-3 text-sm text-slate-200">
              <input
                type="checkbox"
                checked={syncDelete}
                onChange={(event) => setSyncDelete(event.target.checked)}
                className="h-4 w-4 rounded border-white/20 bg-transparent text-cyan-300 focus:ring-cyan-300"
              />
              同步删除知识目录中已不存在文件的旧索引
            </label>
            <button
              type="button"
              onClick={() => void handleIngest()}
              className="rounded-full bg-cyan-300 px-5 py-2.5 text-sm font-medium text-slate-950 transition hover:bg-cyan-200"
            >
              <FolderSync className="mr-2 inline h-4 w-4" />
              执行增量入库
            </button>
          </div>
        </PanelCard>

        <PanelCard title="当前知识文件" eyebrow="Files in Data Directory" className="min-h-0 flex-1">
          {/* Chunk Preview Panel */}
          {previewFile && previewResult && (
            <div className="mb-6 rounded-[24px] border border-cyan-300/30 bg-cyan-300/[0.05] p-5">
              <div className="mb-4 flex items-center justify-between">
                <div>
                  <h3 className="text-lg font-semibold text-white">切分预览</h3>
                  <p className="mt-1 text-xs text-slate-400">{previewFile}</p>
                </div>
                <button
                  onClick={closePreview}
                  className="rounded-full border border-white/10 px-3 py-1.5 text-xs text-slate-300 transition hover:border-red-300/50 hover:text-red-300"
                >
                  关闭
                </button>
              </div>

              {/* Parameters */}
              <div className="mb-4 grid grid-cols-3 gap-3">
                <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
                  <div className="text-xs text-slate-400">策略</div>
                  <div className="mt-1 text-sm font-medium text-cyan-200 capitalize">{previewResult.strategy}</div>
                </div>
                <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
                  <div className="text-xs text-slate-400">块大小</div>
                  <div className="mt-1 text-sm font-medium text-cyan-200">{previewResult.parameters.chunk_size} 字符</div>
                </div>
                <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
                  <div className="text-xs text-slate-400">重叠</div>
                  <div className="mt-1 text-sm font-medium text-cyan-200">{previewResult.parameters.overlap} 字符</div>
                </div>
              </div>

              {/* Save to file option */}
              <div className="mb-4 rounded-xl border border-white/10 bg-white/[0.03] p-3">
                <label className="flex items-center gap-3 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={saveToFile}
                    onChange={(e) => setSaveToFile(e.target.checked)}
                    className="h-4 w-4 rounded border-white/20 bg-transparent text-cyan-300 focus:ring-cyan-300"
                  />
                  <div>
                    <div className="text-sm text-white">保存到文件</div>
                    <div className="text-xs text-slate-400">将切分结果保存为 JSON 文件，方便手动检查和对比</div>
                  </div>
                </label>
                {previewResult.saved_to && (
                  <div className="mt-3 rounded-lg border border-green-300/30 bg-green-300/[0.05] p-3">
                    <div className="text-xs text-green-200 font-medium">✅ 已保存</div>
                    <div className="mt-1 text-xs text-slate-300 font-mono break-all">{previewResult.saved_to}</div>
                    <div className="mt-1 text-xs text-slate-400">共 {previewResult.total_chunks_saved} 个 chunks</div>
                  </div>
                )}
              </div>

              {/* Statistics */}
              <div className="mb-4 grid grid-cols-3 gap-3">
                <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
                  <div className="text-xs text-slate-400">总块数</div>
                  <div className="mt-1 text-2xl font-semibold text-white">{previewResult.stats.total_chunks}</div>
                </div>
                <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
                  <div className="text-xs text-slate-400">平均大小</div>
                  <div className="mt-1 text-2xl font-semibold text-white">{Math.round(previewResult.stats.avg_chunk_size)}</div>
                </div>
                <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
                  <div className="text-xs text-slate-400">含标题块</div>
                  <div className="mt-1 text-2xl font-semibold text-white">{previewResult.stats.chunks_with_headings}</div>
                </div>
              </div>

              {/* Chunks List */}
              <div className="max-h-96 overflow-y-auto space-y-3">
                {previewResult.chunks.map((chunk) => (
                  <div key={chunk.index} className="rounded-xl border border-white/10 bg-[#0d1725] p-4">
                    <div className="mb-2 flex items-center justify-between">
                      <span className="text-xs font-mono text-cyan-300">Chunk #{chunk.index}</span>
                      <span className="text-xs text-slate-400">{chunk.char_count} 字符</span>
                    </div>
                    {chunk.headings.length > 0 && (
                      <div className="mb-2 flex flex-wrap gap-1">
                        {chunk.headings.map((heading, idx) => (
                          <span key={idx} className="rounded bg-cyan-300/10 px-2 py-0.5 text-[10px] text-cyan-200">
                            {heading}
                          </span>
                        ))}
                      </div>
                    )}
                    {chunk.is_code_block && (
                      <span className="mb-2 inline-block rounded bg-orange-300/10 px-2 py-0.5 text-[10px] text-orange-200">
                        包含代码块
                      </span>
                    )}
                    {chunk.chunk_type && chunk.chunk_type !== 'text' && (
                      <span className={`mb-2 ml-1 inline-block rounded px-2 py-0.5 text-[10px] ${
                        chunk.chunk_type === 'table'
                          ? 'bg-blue-300/10 text-blue-200'
                          : chunk.chunk_type === 'code'
                          ? 'bg-orange-300/10 text-orange-200'
                          : 'bg-white/5 text-slate-300'
                      }`}>
                        {chunk.chunk_type}
                      </span>
                    )}
                    <pre className="whitespace-pre-wrap text-xs leading-5 text-slate-300">
                      {chunk.text}
                    </pre>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="grid gap-3">
            {files.map((file) => (
              <div
                key={file.path}
                className="rounded-[24px] border border-white/10 bg-[#0d1725] p-4 transition hover:border-cyan-300/30"
              >
                <div className="mb-2 flex items-start justify-between gap-4">
                  <div>
                    <div className="text-sm font-medium text-white">{file.name}</div>
                    <div className="mt-1 text-xs text-slate-400">{file.path}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    {/* Preview button for md/txt files */}
                    {(file.ext === '.md' || file.ext === '.txt') && (
                      <button
                        onClick={() => void handlePreview(file.path)}
                        disabled={busy}
                        className="rounded-full border border-cyan-300/30 px-3 py-1 text-[11px] text-cyan-200 transition hover:bg-cyan-300/10 disabled:opacity-50"
                        title="预览切分效果"
                      >
                        <Eye className="mr-1 inline h-3 w-3" />
                        预览切分
                      </button>
                    )}
                    <div className="rounded-full border border-white/10 px-3 py-1 text-[11px] uppercase tracking-[0.2em] text-cyan-200/75">
                      {file.ext}
                    </div>
                  </div>
                </div>
                <div className="flex items-center justify-between text-xs text-slate-400">
                  <span>{(file.size / 1024).toFixed(1)} KB</span>
                  <span>{new Date(file.modifiedAt).toLocaleString()}</span>
                </div>
              </div>
            ))}
          </div>
        </PanelCard>
      </div>

      <div className="flex min-h-0 flex-col gap-5">
        <PanelCard title="最近一次入库摘要" eyebrow="Ingest Summary">
          <div className="grid grid-cols-2 gap-3">
            {summaryItems.map((item) => (
              <div key={item.label} className="rounded-[24px] border border-white/10 bg-[#0d1725] p-4">
                <div className="text-xs uppercase tracking-[0.22em] text-slate-400">{item.label}</div>
                <div className="mt-3 text-3xl font-semibold text-white">{item.value}</div>
              </div>
            ))}
          </div>
          {ingestSummary ? (
            <pre className="mt-4 overflow-auto rounded-[24px] border border-white/10 bg-black/20 p-4 text-xs leading-6 text-slate-300">
              {JSON.stringify(ingestSummary, null, 2)}
            </pre>
          ) : (
            <p className="mt-4 text-sm leading-6 text-slate-400">
              还没有新的入库结果。上传文件后点击“执行增量入库”，这里会展示最新摘要。
            </p>
          )}
        </PanelCard>

        <PanelCard title="Manifest 预览与筛选" eyebrow="Chunk Records" className="min-h-0 flex-1">
          {manifestData ? (
            <div className="flex h-full min-h-0 flex-col gap-4">
              <div className="rounded-[24px] border border-white/10 bg-[#0d1725] p-4 text-xs leading-6 text-slate-400">
                <div className="text-sm text-white">{manifestData.manifestFile}</div>
                <div>视图：{manifestData.view === 'all' ? '全部' : manifestData.view === 'original' ? '原始文档层' : '派生说明层'}</div>
                <div>更新时间：{new Date(manifestData.modifiedAt).toLocaleString()}</div>
                <div>
                  总块数：{manifestData.stats.total_chunks} · 平均字符：{manifestData.stats.avg_char_count} · 平均 token~：
                  {manifestData.stats.avg_token_count}
                </div>
                <div>
                  短块：{manifestData.stats.too_short_chunks} · 长块：{manifestData.stats.too_long_chunks} · 无摘要：
                  {manifestData.stats.without_summary} · 无问题：{manifestData.stats.without_questions}
                </div>
              </div>

              <div className="grid gap-3">
                <input
                  value={manifestQuery}
                  onChange={(event) => setManifestQuery(event.target.value)}
                  placeholder="筛选标题、摘要、正文、问题、路径"
                  className="w-full rounded-2xl border border-white/10 bg-[#0d1725] px-4 py-3 text-sm text-white outline-none transition focus:border-cyan-300/30"
                />
                <div className="grid grid-cols-3 gap-3">
                  <select
                    value={manifestView}
                    onChange={(event) => setManifestView(event.target.value as ManifestView)}
                    className="rounded-2xl border border-white/10 bg-[#0d1725] px-4 py-3 text-sm text-white outline-none transition focus:border-cyan-300/30"
                  >
                    <option value="all">全部视图</option>
                    <option value="original">原始文档层</option>
                    <option value="derived">派生说明层</option>
                  </select>
                  <select
                    value={manifestType}
                    onChange={(event) => setManifestType(event.target.value)}
                    className="rounded-2xl border border-white/10 bg-[#0d1725] px-4 py-3 text-sm text-white outline-none transition focus:border-cyan-300/30"
                  >
                    {manifestTypeOptions.map((type) => (
                      <option key={type} value={type}>
                        {type === 'all' ? '全部类型' : type}
                      </option>
                    ))}
                  </select>
                  <select
                    value={manifestIssue}
                    onChange={(event) => setManifestIssue(event.target.value as ManifestIssueFilter)}
                    className="rounded-2xl border border-white/10 bg-[#0d1725] px-4 py-3 text-sm text-white outline-none transition focus:border-cyan-300/30"
                  >
                    <option value="all">全部状态</option>
                    <option value="flagged">仅异常标记</option>
                    <option value="too_short">仅短块</option>
                    <option value="too_long">仅长块</option>
                    <option value="no_summary">仅无摘要</option>
                    <option value="no_questions">仅无问题</option>
                  </select>
                </div>
              </div>

              <div className="text-xs text-slate-400">
                当前命中 {filteredManifestRecords.length} / {manifestData.records.length} 条
              </div>

              <div className="min-h-0 flex-1 overflow-y-auto space-y-3 pr-1">
                {filteredManifestRecords.length > 0 ? (
                  filteredManifestRecords.slice(0, 30).map((record) => (
                    <ManifestRecordCard key={record.id} record={record} />
                  ))
                ) : (
                  <div className="flex min-h-[180px] items-center justify-center rounded-[24px] border border-dashed border-white/10 bg-white/[0.02] text-sm text-slate-400">
                    当前筛选条件下没有命中的 chunk。
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div className="flex h-full min-h-[260px] items-center justify-center rounded-[28px] border border-dashed border-white/10 bg-white/[0.02] text-sm text-slate-400">
              还没有可用 manifest。先执行一次增量入库，这里会展示最新的块记录。
            </div>
          )}
        </PanelCard>
      </div>
    </div>
  )
}

function ManifestRecordCard({ record }: { record: ManifestRecord }) {
  const meta = record.meta
  const flags = meta.quality_flags ?? {}
  const activeFlags = Object.entries(flags)
    .filter(([, enabled]) => Boolean(enabled))
    .map(([name]) => name)

  return (
    <div className="rounded-[24px] border border-white/10 bg-[#0d1725] p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-sm font-medium text-white">
            #{meta.chunk_index} · {meta.title}
          </div>
          <div className="mt-1 text-xs text-slate-400">{meta.source_rel || meta.source}</div>
        </div>
        <div className="rounded-full border border-cyan-300/20 bg-cyan-300/10 px-3 py-1 text-[11px] text-cyan-100">
          {meta.chunk_type}
        </div>
      </div>

      <div className="mt-3 flex flex-wrap gap-2 text-[11px] text-slate-300">
        <span className="rounded-full border border-white/10 px-2 py-1">{meta.char_count} chars</span>
        <span className="rounded-full border border-white/10 px-2 py-1">{meta.token_count_est ?? 0} token~</span>
        <span className="rounded-full border border-white/10 px-2 py-1">{meta.chunk_strategy || 'unknown'}</span>
        <span className="rounded-full border border-white/10 px-2 py-1">{meta.source_layer || 'unknown'}</span>
        {meta.content_kind ? (
          <span className="rounded-full border border-white/10 px-2 py-1">{meta.content_kind}</span>
        ) : null}
      </div>

      {meta.headings && meta.headings.length > 0 ? (
        <div className="mt-3 flex flex-wrap gap-1">
          {meta.headings.slice(0, 3).map((heading) => (
            <span key={heading} className="rounded bg-cyan-300/10 px-2 py-0.5 text-[10px] text-cyan-200">
              {heading}
            </span>
          ))}
        </div>
      ) : null}

      {activeFlags.length > 0 ? (
        <div className="mt-3 flex flex-wrap gap-1">
          {activeFlags.map((flag) => (
            <span key={flag} className="rounded bg-amber-300/10 px-2 py-0.5 text-[10px] text-amber-200">
              {flag}
            </span>
          ))}
        </div>
      ) : null}

      {meta.summary ? (
        <div className="mt-3 rounded-2xl border border-white/10 bg-black/20 px-3 py-2 text-xs leading-6 text-slate-300">
          {meta.summary}
        </div>
      ) : (
        <div className="mt-3 text-xs text-amber-200">暂无摘要</div>
      )}

      <div className="mt-3 text-xs leading-6 text-slate-400">
        问题数：{meta.questions?.length ?? 0} · 位置：{meta.start_pos ?? 0}-{meta.end_pos ?? 0}
      </div>

      <pre className="mt-3 whitespace-pre-wrap text-xs leading-5 text-slate-300">
        {record.text.slice(0, 240)}
        {record.text.length > 240 ? '...' : ''}
      </pre>
    </div>
  )
}
