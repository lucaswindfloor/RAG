import { execFile } from 'node:child_process'
import { access } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'

const execFileAsync = promisify(execFile)

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)
const projectRoot = path.resolve(__dirname, '..', '..', '..')

async function resolvePythonPath() {
  const configured = process.env.RAG_PYTHON_PATH
  if (configured) {
    return configured
  }

  const venvPython = path.join(projectRoot, '.venv', 'Scripts', 'python.exe')
  try {
    await access(venvPython)
    return venvPython
  } catch {
    return 'python'
  }
}

export async function runBridge<T>(args: string[]) {
  const pythonPath = await resolvePythonPath()
  const bridgePath = path.join(projectRoot, 'bridge.py')
  const { stdout, stderr } = await execFileAsync(pythonPath, [bridgePath, ...args], {
    cwd: projectRoot,
    windowsHide: true,
    maxBuffer: 10 * 1024 * 1024,
    env: {
      ...process.env,
      PYTHONUTF8: '1',
    },
  })

  if (stderr?.trim()) {
    console.warn(stderr)
  }

  return JSON.parse(stdout.trim()) as T
}

export function getProjectRoot() {
  return projectRoot
}
