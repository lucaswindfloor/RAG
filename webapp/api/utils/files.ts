import { readdir, readFile, stat, writeFile } from 'node:fs/promises'
import path from 'node:path'

const allowedExtensions = new Set(['.md', '.txt'])

export interface KnowledgeFileItem {
  name: string
  path: string
  size: number
  modifiedAt: string
  ext: string
}

export interface ManifestRecord {
  id: string
  text: string
  meta: {
    doc_id: string
    source: string
    source_rel?: string
    source_layer?: string
    title: string
    ext?: string
    file_hash: string
    chunk_index: number
    chunk_type: string
    char_count: number
    token_count_est?: number
    headings?: string[]
    heading_path?: string
    section_level?: number
    summary?: string
    questions?: string[]
    has_table?: boolean
    language?: string
    content_kind?: string
    is_code_block?: boolean
    start_pos?: number
    end_pos?: number
    chunk_strategy?: string
    chunk_size?: number
    chunk_overlap?: number
    chunk_hard_limit?: number
    chunk_min_size?: number
    chunk_overlap_ratio?: number
    created_at?: string
    ingest_run_id?: string
    schema_version?: string
    quality_flags?: Record<string, boolean>
  }
}

export interface ManifestStats {
  total_chunks: number
  avg_char_count: number
  avg_token_count: number
  with_summary: number
  without_summary: number
  with_questions: number
  without_questions: number
  flagged_chunks: number
  too_short_chunks: number
  too_long_chunks: number
  title_only_chunks: number
  by_type: Record<string, number>
  by_strategy: Record<string, number>
  by_source_layer: Record<string, number>
}

export async function listKnowledgeFiles(dataDir: string) {
  const entries = await readdir(dataDir, { withFileTypes: true })
  const files: KnowledgeFileItem[] = []

  for (const entry of entries) {
    if (!entry.isFile()) {
      continue
    }

    // Files uploaded via /files/upload are already decoded to UTF-8 by decodeMulterFilename,
    // so we can use the filename directly without additional encoding fixes.
    const displayName = entry.name
    const ext = path.extname(displayName).toLowerCase()
    
    if (!allowedExtensions.has(ext)) {
      continue
    }

    const fullPath = path.join(dataDir, displayName)
    const fileStat = await stat(fullPath)
    files.push({
      name: displayName,
      path: fullPath,
      size: fileStat.size,
      modifiedAt: fileStat.mtime.toISOString(),
      ext,
    })
  }

  files.sort((a, b) => b.modifiedAt.localeCompare(a.modifiedAt))
  return files
}

export async function writeUploadedFile(
  dataDir: string,
  originalName: string,
  content: Buffer,
) {
  const safeName = sanitizeFileName(originalName)
  const ext = path.extname(safeName).toLowerCase()
  if (!allowedExtensions.has(ext)) {
    throw new Error('仅支持上传 .md 和 .txt 文件')
  }

  const finalName = appendTimestampIfNeeded(safeName)
  const targetPath = path.join(dataDir, finalName)
  await writeFile(targetPath, content)
  const fileStat = await stat(targetPath)

  return {
    name: finalName,
    path: targetPath,
    size: fileStat.size,
    modifiedAt: fileStat.mtime.toISOString(),
    ext,
  }
}

export async function readLatestEvalReport(reportDir: string) {
  const entries = await readdir(reportDir, { withFileTypes: true })
  const summaries = entries
    .filter((entry) => entry.isFile() && entry.name.endsWith('.summary.json'))
    .map((entry) => path.join(reportDir, entry.name))

  if (summaries.length === 0) {
    return null
  }

  const detailed = await Promise.all(
    summaries.map(async (filePath) => ({
      filePath,
      fileStat: await stat(filePath),
    })),
  )
  detailed.sort((a, b) => b.fileStat.mtimeMs - a.fileStat.mtimeMs)

  const summaryFile = detailed[0].filePath
  const summaryText = await readFile(summaryFile, 'utf-8')
  const summary = JSON.parse(summaryText)
  const reportPath = summary.report_file as string

  let reportRows: unknown[] = []
  try {
    const reportText = await readFile(reportPath, 'utf-8')
    reportRows = reportText
      .split(/\r?\n/)
      .filter(Boolean)
      .map((line) => JSON.parse(line))
  } catch {
    reportRows = []
  }

  return {
    summary,
    reportRows,
    summaryFile,
  }
}

export async function readLatestManifest(manifestDir: string, view: 'all' | 'original' | 'derived' = 'all') {
  const resolvedDir = view === 'all'
    ? manifestDir
    : path.join(manifestDir, 'views', view)
  const manifestPath = path.join(resolvedDir, 'latest.jsonl')
  try {
    const manifestStat = await stat(manifestPath)
    const manifestText = await readFile(manifestPath, 'utf-8')
    const records = manifestText
      .split(/\r?\n/)
      .filter(Boolean)
      .map((line) => JSON.parse(line) as ManifestRecord)

    const stats = summarizeManifest(records)

    return {
      view,
      manifestFile: manifestPath,
      modifiedAt: manifestStat.mtime.toISOString(),
      stats,
      records,
    }
  } catch (error: unknown) {
    if (
      typeof error === 'object'
      && error !== null
      && 'code' in error
      && error.code === 'ENOENT'
    ) {
      return null
    }
    throw error
  }
}

function summarizeManifest(records: ManifestRecord[]): ManifestStats {
  const byType: Record<string, number> = {}
  const byStrategy: Record<string, number> = {}
  const bySourceLayer: Record<string, number> = {}
  let totalChars = 0
  let totalTokens = 0
  let withSummary = 0
  let withQuestions = 0
  let flaggedChunks = 0
  let tooShort = 0
  let tooLong = 0
  let titleOnly = 0

  for (const record of records) {
    const meta = record.meta ?? {}
    const type = meta.chunk_type || 'unknown'
    const strategy = meta.chunk_strategy || 'unknown'
    const sourceLayer = meta.source_layer || 'unknown'
    const flags = meta.quality_flags ?? {}

    byType[type] = (byType[type] ?? 0) + 1
    byStrategy[strategy] = (byStrategy[strategy] ?? 0) + 1
    bySourceLayer[sourceLayer] = (bySourceLayer[sourceLayer] ?? 0) + 1
    totalChars += meta.char_count ?? 0
    totalTokens += meta.token_count_est ?? 0

    if ((meta.summary ?? '').trim()) {
      withSummary += 1
    }
    if ((meta.questions ?? []).length > 0) {
      withQuestions += 1
    }
    if (Object.values(flags).some(Boolean)) {
      flaggedChunks += 1
    }
    if (flags.too_short) {
      tooShort += 1
    }
    if (flags.too_long) {
      tooLong += 1
    }
    if (flags.title_only) {
      titleOnly += 1
    }
  }

  const total = records.length
  return {
    total_chunks: total,
    avg_char_count: total ? Math.round(totalChars / total) : 0,
    avg_token_count: total ? Math.round(totalTokens / total) : 0,
    with_summary: withSummary,
    without_summary: total - withSummary,
    with_questions: withQuestions,
    without_questions: total - withQuestions,
    flagged_chunks: flaggedChunks,
    too_short_chunks: tooShort,
    too_long_chunks: tooLong,
    title_only_chunks: titleOnly,
    by_type: byType,
    by_strategy: byStrategy,
    by_source_layer: bySourceLayer,
  }
}

export function decodeMulterFilename(name: string) {
  // multer v2 把 multipart 文件名按 latin1 解码，中文等非 ASCII 字符会变成 mojibake，
  // 这里按 latin1 取回原始字节再解码成 utf8，恢复真实文件名。
  try {
    const restored = Buffer.from(name, 'latin1').toString('utf8')
    return restored
  } catch {
    return name
  }
}

export function sanitizeFileName(name: string) {
  return name.replace(/[<>:"/\\|?*\x00-\x1F]/g, '_')
}

export function appendTimestampIfNeeded(name: string) {
  const ext = path.extname(name)
  const baseName = path.basename(name, ext)
  return `${baseName}-${Date.now()}${ext}`
}
