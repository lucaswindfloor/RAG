import { Router } from 'express'
import multer from 'multer'
import path from 'node:path'

import { decodeMulterFilename, listKnowledgeFiles, readLatestEvalReport, readLatestManifest, writeUploadedFile } from '../utils/files.js'
import { getProjectRoot, runBridge } from '../utils/python.js'

const router = Router()
const upload = multer({
  storage: multer.memoryStorage(),
  limits: {
    fileSize: 10 * 1024 * 1024,
    files: 10,
  },
})

const projectRoot = getProjectRoot()
const dataDir = path.join(projectRoot, 'data')
const reportDir = path.join(projectRoot, 'eval', 'reports')
const manifestDir = path.join(projectRoot, 'data', 'manifest')

router.get('/files', async (_req, res, next) => {
  try {
    const files = await listKnowledgeFiles(dataDir)
    res.json({ success: true, files })
  } catch (error) {
    next(error)
  }
})

router.post('/files/upload', upload.array('files', 10), async (req, res, next) => {
  try {
    const files = req.files as Express.Multer.File[] | undefined
    if (!files || files.length === 0) {
      res.status(400).json({ success: false, error: '未检测到上传文件' })
      return
    }

    const savedFiles = []
    for (const file of files) {
      // 修正 multer 默认的 latin1 解码，恢复中文等非 ASCII 文件名
      const originalname = decodeMulterFilename(file.originalname)
      const saved = await writeUploadedFile(dataDir, originalname, file.buffer)
      savedFiles.push(saved)
    }

    res.json({ success: true, files: savedFiles })
  } catch (error) {
    next(error)
  }
})

router.post('/ingest', async (req, res, next) => {
  try {
    const syncDelete = Boolean(req.body?.syncDelete)
    const result = await runBridge<Record<string, unknown>>([
      'ingest',
      '--data-dir',
      'data',
      ...(syncDelete ? ['--sync-delete'] : []),
    ])
    res.json({ success: true, result })
  } catch (error) {
    next(error)
  }
})

router.post('/ask', async (req, res, next) => {
  try {
    const question = String(req.body?.question ?? '').trim()
    const topK = Number(req.body?.topK ?? 5)
    const history = Array.isArray(req.body?.history) ? req.body.history : []
    const sessionId = String(req.body?.sessionId ?? '').trim()
    if (!question) {
      res.status(400).json({ success: false, error: '问题不能为空' })
      return
    }

    const result = await runBridge<Record<string, unknown>>([
      'ask',
      '--question',
      question,
      '--top-k',
      String(topK),
      '--history-json',
      JSON.stringify(history),
      '--session-id',
      sessionId,
    ])
    res.json({ success: true, result })
  } catch (error) {
    next(error)
  }
})

router.post('/eval', async (req, res, next) => {
  try {
    const topK = Number(req.body?.topK ?? 5)
    const reportFile = String(req.body?.reportFile ?? '').trim()
    const result = await runBridge<Record<string, unknown>>([
      'eval',
      '--eval-file',
      'eval/qa.jsonl',
      '--top-k',
      String(topK),
      ...(reportFile ? ['--report-file', reportFile] : []),
    ])
    res.json({ success: true, result })
  } catch (error) {
    next(error)
  }
})

router.get('/eval/latest', async (_req, res, next) => {
  try {
    const latest = await readLatestEvalReport(reportDir)
    res.json({ success: true, latest })
  } catch (error) {
    next(error)
  }
})

router.get('/manifest/latest', async (_req, res, next) => {
  try {
    const rawView = String(_req.query?.view ?? 'all')
    const view = rawView === 'original' || rawView === 'derived' ? rawView : 'all'
    const latest = await readLatestManifest(manifestDir, view)
    res.json({ success: true, latest })
  } catch (error) {
    next(error)
  }
})

// New: Preview chunking for a specific file
router.post('/preview-chunks', async (req, res, next) => {
  try {
    const filePath = String(req.body?.filePath ?? '').trim()
    const chunkSize = Number(req.body?.chunkSize ?? 800)
    const overlap = Number(req.body?.overlap ?? 120)
    const strategy = String(req.body?.strategy ?? 'semantic')
    const saveToFile = Boolean(req.body?.saveToFile ?? false)
    const saveFormat = String(req.body?.saveFormat ?? 'md')
    
    if (!filePath) {
      res.status(400).json({ success: false, error: '文件路径不能为空' })
      return
    }

    const args = [
      'preview',
      '--file-path',
      filePath,
      '--chunk-size',
      String(chunkSize),
      '--overlap',
      String(overlap),
      '--strategy',
      strategy,
    ]
    
    if (saveToFile) {
      args.push('--save')
      args.push('--output-dir', 'data/chunks')
      args.push('--format', saveFormat)
    }

    const result = await runBridge<Record<string, unknown>>(args)
    res.json({ success: true, result })
  } catch (error) {
    next(error)
  }
})

export default router
