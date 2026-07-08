export interface KnowledgeFileItem {
  name: string
  path: string
  size: number
  modifiedAt: string
  ext: string
}

export interface IngestSummary {
  docs_total: number
  docs_new: number
  docs_updated: number
  docs_unchanged: number
  docs_deleted: number
  chunks_added: number
  ingest_run_id?: string
  manifest?: string
  manifest_schema_version?: string
}

export interface SourceItem {
  source: string
  title: string
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
}

export interface RetrievedChunk {
  chunk_id: string
  score: number | null
  retrieval_path?: 'text' | 'question' | 'merged' | 'adjacent'
  initial_rank?: number | null
  reranked_rank?: number | null
  rerank_score?: number | null
  rerank_reasons?: string[]
  matched_question?: string
  is_adjacent?: boolean
  adjacent_offset?: number | null
  metadata: {
    source: string
    title: string
    chunk_type?: string
  }
  text: string
}

export interface ContextPlan {
  policy: string
  mode: 'chat' | 'rag_global' | 'hybrid'
  answer_style: 'brief' | 'detailed'
  question_type?: 'comparison' | 'tutorial' | 'code' | 'overview' | 'factual'
  preferred_chunk_types?: string[]
  used_session_summary: boolean
  session_summary?: string
  selected_history_ids: number[]
  dropped_history_ids: number[]
  selected_chunk_ids: string[]
  dropped_chunk_ids: string[]
  selected_chunk_titles: string[]
  history_budget_chars: number
  retrieval_budget_chars: number
  summary_budget_chars: number
  max_history_messages: number
  max_chunks_for_prompt: number
  candidate_chunk_count?: number
  selected_chunk_count?: number
  final_prompt_k?: number
}

export interface MemoryEntry {
  memory_id: string
  memory_type: 'user_profile' | 'session_facts' | 'task_state'
  key: string
  value: string
  source: string
  confidence: number
  scope?: 'global' | 'session'
  stability?: 'stable' | 'ephemeral'
  instruction_scope?: 'default' | 'current_task' | 'current_turn'
  source_turn?: number
  expire_after_turn?: number | null
  created_at: string
  updated_at: string
}

export interface AskResult {
  mode?: 'chat' | 'rag_global' | 'hybrid'
  answer: string
  answer_style?: 'brief' | 'detailed'
  answer_composition?: 'kb_only' | 'kb_plus_model' | 'model_only'
  hybrid_used_sources?: boolean
  sources: SourceItem[]
  retrieved_chunks: RetrievedChunk[]
  router?: {
    mode: 'chat' | 'rag_global'
    need_history: boolean
    need_query_transform: boolean
    confidence: number
    reason: string
    matched_rule: string
  }
  retrieval_query?: string
  relevance_guard?: 'keyword_overlap' | 'llm_second_pass' | 'llm_second_fail' | 'not_applicable'
  relevance_decision?: 'pass' | 'weak_pass' | 'fail' | 'not_applicable'
  relevance_reason?: string
  hybrid_reason?: string
  query_transform?: {
    original_question: string
    retrieval_query: string
    rewritten: boolean
    used_history: boolean
    history_messages: number
    reason: string
  }
  context_plan?: ContextPlan
  memory?: {
    recalled: MemoryEntry[]
    written: MemoryEntry[]
    recall_summary: string
    written_summary: string
  }
  session?: {
    session_id: string
    turn_id: number
    logged_at: string
    log_file: string
    summary_file: string
    transcript_file?: string
    total_turns: number
  }
  fallback?: {
    triggered: boolean
    from_mode: 'rag_global'
    reason: string
    probe_reason?: string
    candidate_titles?: string[]
  }
}

export interface EvalSummary {
  generated_at: string
  eval_file: string
  report_file: string
  total: number
  expected_hit_count: number
  expected_hit_rate: number
  avg_source_count: number
  avg_retrieved_chunk_count: number
  failed_questions: string[]
}

export interface EvalRow {
  index: number
  question: string
  expected_answer: string
  answer: string
  expected_hit: boolean
  source_count: number
  retrieved_chunk_count: number
  sources: SourceItem[]
  top_chunks: Array<{
    chunk_id: string
    score: number | null
    source: string
    title: string
    preview: string
  }>
}

async function request<T>(input: string, init?: RequestInit): Promise<T> {
  const response = await fetch(input, init)
  const payload = await response.json()
  if (!response.ok || payload.success === false) {
    throw new Error(payload.error || '请求失败')
  }
  return payload
}

export async function fetchFiles() {
  return request<{ success: true; files: KnowledgeFileItem[] }>('/api/files')
}

export async function uploadFiles(files: File[]) {
  const formData = new FormData()
  files.forEach((file) => formData.append('files', file))
  return request<{ success: true; files: KnowledgeFileItem[] }>('/api/files/upload', {
    method: 'POST',
    body: formData,
  })
}

export async function runIngest(syncDelete: boolean) {
  return request<{ success: true; result: IngestSummary }>('/api/ingest', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ syncDelete }),
  })
}

export async function askQuestion(
  question: string,
  topK: number,
  history: ChatMessage[] = [],
  sessionId = '',
) {
  return request<{ success: true; result: AskResult }>('/api/ask', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, topK, history, sessionId }),
  })
}

export async function runEval(topK: number, reportFile?: string) {
  return request<{
    success: true
    result: {
      summary: EvalSummary
      report_rows: EvalRow[]
      report_path: string
      summary_path: string
    }
  }>('/api/eval', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ topK, reportFile }),
  })
}

export async function fetchLatestEval() {
  return request<{
    success: true
    latest: {
      summary: EvalSummary
      reportRows: EvalRow[]
      summaryFile: string
    } | null
  }>('/api/eval/latest')
}

// New: Preview chunking for a file
export interface ChunkPreviewStats {
  total_chunks: number
  avg_chunk_size: number
  min_chunk_size: number
  max_chunk_size: number
  chunks_with_headings: number
  chunks_with_code: number
}

export interface ChunkPreviewItem {
  index: number
  text: string
  char_count: number
  headings: string[]
  is_code_block: boolean
  chunk_type?: string
  start_pos: number
  end_pos: number
}

export interface ChunkPreviewResult {
  stats: ChunkPreviewStats
  chunks: ChunkPreviewItem[]
  strategy: string
  parameters: {
    chunk_size: number
    overlap: number
  }
  // Optional fields when saved to file
  saved_to?: string
  total_chunks_saved?: number
}

export interface ManifestQualityFlags {
  too_short?: boolean
  too_long?: boolean
  title_only?: boolean
  empty_summary?: boolean
  no_questions?: boolean
  overlap_chunk?: boolean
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
    quality_flags?: ManifestQualityFlags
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

export interface LatestManifestResult {
  view: 'all' | 'original' | 'derived'
  manifestFile: string
  modifiedAt: string
  stats: ManifestStats
  records: ManifestRecord[]
}

export async function previewChunks(
  filePath: string,
  chunkSize = 800,
  overlap = 120,
  strategy: 'heading' | 'paragraph' | 'fixed' | 'semantic' = 'semantic',
  saveToFile = false,
  saveFormat: 'json' | 'md' = 'md',
) {
  return request<{
    success: true
    result: ChunkPreviewResult
  }>('/api/preview-chunks', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filePath, chunkSize, overlap, strategy, saveToFile, saveFormat }),
  })
}

export async function fetchLatestManifest(view: 'all' | 'original' | 'derived' = 'all') {
  return request<{
    success: true
    latest: LatestManifestResult | null
  }>(`/api/manifest/latest?view=${view}`)
}
