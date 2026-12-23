/**
 * 定位 Python 并调用随包 pcb_sandbox 引擎。
 *
 * 设计要点：
 *  - 引擎只依赖 Python 标准库（PNG 渲染才需要 matplotlib），所以随插件仓库走，无需 pip 安装；
 *  - 子进程 stdout/stderr 落到临时文件而不是管道（受限沙箱里管道有时 spawn EPERM）；
 *  - Windows 超时必须杀整棵进程树，否则临时目录删不掉。
 */
import { spawn, spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs'
import { openSync, closeSync } from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { delimiter, dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const PLUGIN_ROOT = fileURLToPath(new URL('..', import.meta.url))

function listDirs(path) {
  try {
    return readdirSync(path, { withFileTypes: true }).filter((e) => e.isDirectory()).map((e) => e.name)
  } catch {
    return []
  }
}

function bundledPythonCandidates() {
  const out = []
  const seen = new Set()
  const add = (path) => {
    if (path && !seen.has(path) && existsSync(path)) {
      seen.add(path)
      out.push({ cmd: path, pre: [] })
    }
  }
  try {
    const installRoot = process.execPath ? dirname(process.execPath) : ''
    const exe = process.platform === 'win32' ? 'python.exe' : 'python3'
    for (const dir of ['runtime', 'office-runtime']) {
      if (installRoot) add(join(installRoot, 'resources', dir, 'primary-runtime', 'dependencies', 'python', exe))
    }
    const resources = process.env.DSH_DESKTOP_OFFICE_RESOURCES
    if (resources) add(join(resources, 'primary-runtime', 'dependencies', 'python', exe))
    for (const name of listDirs(join(homedir(), '.dsh', 'dsh-runtimes'))) {
      add(join(homedir(), '.dsh', 'dsh-runtimes', name, 'dependencies', 'python', exe))
    }
  } catch {
    /* 忽略探测失败，交给 PATH 兜底 */
  }
  return out
}

function candidateList() {
  const list = []
  const seen = new Set()
  const add = (cmd, pre = []) => {
    const key = `${cmd}\u0000${pre.join(' ')}`
    if (!cmd || seen.has(key)) return
    seen.add(key)
    list.push({ cmd, pre })
  }
  for (const env of ['DSH_PCB_SANDBOX_PYTHON', 'DSH_MECH_PYTHON', 'DSH_VIZ_PYTHON']) {
    if (process.env[env]) add(process.env[env])
  }
  for (const item of bundledPythonCandidates()) add(item.cmd, item.pre)
  if (process.platform === 'win32') {
    add('py', ['-3'])
    add('python')
    add('python3')
  } else {
    add('python3')
    add('python')
  }
  return list
}

let cachedPython

function probeCandidate(candidate) {
  if ((candidate.cmd.includes('/') || candidate.cmd.includes('\\')) && !existsSync(candidate.cmd)) return false
  const probe = spawnSync(candidate.cmd, [...candidate.pre, '-c', 'import sys; raise SystemExit(0 if sys.version_info[0] >= 3 else 1)'], {
    windowsHide: true,
    timeout: 10000,
    stdio: 'ignore',
  })
  return !probe.error && probe.status === 0
}

/** 解析可用的 Python 解释器（只需 Python 3 标准库）。 */
export function resolvePython() {
  if (cachedPython) return cachedPython
  const tried = []
  for (const candidate of candidateList()) {
    if (probeCandidate(candidate)) {
      cachedPython = candidate
      return candidate
    }
    tried.push(candidate.cmd)
  }
  const error = new Error(
    `找不到可用的 Python 3 解释器（已尝试：${tried.join('、')}）。` +
      '可设置环境变量 DSH_PCB_SANDBOX_PYTHON 指向 DSH 自带的 python.exe / python3。',
  )
  error.code = 'E_PYTHON'
  throw error
}

function childEnv() {
  const parts = [PLUGIN_ROOT]
  if (process.env.PYTHONPATH) parts.push(process.env.PYTHONPATH)
  return {
    ...process.env,
    PYTHONPATH: parts.join(delimiter),
    PYTHONIOENCODING: 'utf-8',
    PYTHONUTF8: '1',
  }
}

function killTree(child) {
  if (!child || child.exitCode !== null || child.signalCode !== null) return
  if (process.platform === 'win32' && child.pid) {
    try {
      const killed = spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], { windowsHide: true, timeout: 10000 })
      if (!killed.error && killed.status === 0) return
    } catch {
      /* 退回 child.kill */
    }
  }
  try {
    child.kill()
  } catch {
    /* 可能已退出 */
  }
}

/**
 * 运行 `python -m pcb_sandbox <cliArgs>`，返回退出码与 stdout/stderr 文本。
 * 不抛领域错误（由调用方把退出码转成结构化结果）；只有 spawn 自身失败时带 spawnError。
 */
export async function runSandbox(cliArgs, { cwd, timeoutMs = 240000 } = {}) {
  const python = resolvePython()
  const dir = mkdtempSync(join(tmpdir(), 'dsh-pcb-sandbox-'))
  const outPath = join(dir, 'out.log')
  const errPath = join(dir, 'err.log')
  let outFd
  let errFd
  try {
    outFd = openSync(outPath, 'w')
    errFd = openSync(errPath, 'w')
    let child
    try {
      child = spawn(python.cmd, [...python.pre, '-m', 'pcb_sandbox', ...cliArgs], {
        cwd,
        env: childEnv(),
        stdio: ['ignore', outFd, errFd],
        windowsHide: true,
      })
    } catch (error) {
      closeSync(outFd)
      closeSync(errFd)
      return { code: null, stdout: '', stderr: '', timedOut: false, spawnError: error }
    }
    const outcome = await new Promise((resolve) => {
      let settled = false
      let grace = null
      const finish = (value) => {
        if (settled) return
        settled = true
        clearTimeout(timer)
        if (grace) clearTimeout(grace)
        resolve(value)
      }
      const timer = setTimeout(() => {
        killTree(child)
        grace = setTimeout(() => finish({ code: null, timedOut: true, spawnError: undefined }), 5000)
      }, timeoutMs)
      child.once('error', (error) => finish({ code: null, timedOut: false, spawnError: error }))
      child.once('close', (code) => finish({ code, timedOut: false, spawnError: undefined }))
    })
    closeSync(outFd)
    closeSync(errFd)
    outFd = undefined
    errFd = undefined
    return {
      ...outcome,
      stdout: readFileSync(outPath, 'utf8'),
      stderr: readFileSync(errPath, 'utf8'),
    }
  } finally {
    if (outFd !== undefined) try { closeSync(outFd) } catch { /* ignore */ }
    if (errFd !== undefined) try { closeSync(errFd) } catch { /* ignore */ }
    try {
      rmSync(dir, { recursive: true, force: true })
    } catch {
      /* Windows 偶发占用：临时目录残留不影响本次结果 */
    }
  }
}
