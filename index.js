/**
 * dsh-pcb-layout-sandbox —— DeepSeek Harness 插件。
 *
 * 把只读 PCB 布局几何沙盘 `pcb-sandbox` 封装成 DSH 工具 `pcb_layout_sandbox`：
 * 在动任何器件坐标/角度之前，先用随包 Python 引擎算出焊盘位置、飞线交叉、
 * ratsnest、bbox 重叠与硬约束违规，选出合法且更优的排布再交给 EDA 插件落位。
 *
 * 引擎纯标准库随仓库分发，无需 pip 安装；PNG 渲染优先用 matplotlib，
 * 没有 matplotlib 时用 Pillow 回退；两者都没有时 eval/compare 仍返回 JSON 指标。
 *
 * @module dsh-pcb-layout-sandbox
 */
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, isAbsolute, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { contentFrom, saveImageRef, toLossless } from './lib/images.js'
import { resolvePython, runSandbox } from './lib/python.js'

const PROVIDER_NAME = 'dsh-pcb-layout-sandbox'
const TOOL_NAME = 'pcb_layout_sandbox'
const SKILL_NAME = 'pcb-layout-sandbox'
const PLUGIN_ROOT = fileURLToPath(new URL('.', import.meta.url))
const DEFAULT_PROFILE = join(PLUGIN_ROOT, 'profiles', 'easyeda.json')

let rawDefineTool = (options) => options
try {
  const mod = await import('@deepseek-ai/dsh-tools')
  if (typeof mod.defineTool === 'function') rawDefineTool = mod.defineTool
} catch {
  rawDefineTool = (options) => options
}

function defineTool(definition) {
  const execute = definition?.execute
  if (typeof execute !== 'function') return rawDefineTool(definition)
  return rawDefineTool({
    ...definition,
    execute: async (...args) => toLossless(await execute(...args)),
  })
}

// --------------------------------------------------------------------------
// 工作目录与路径
// --------------------------------------------------------------------------
function sessionWorkingDirectory(ctx, session) {
  try {
    const service = typeof ctx?.get === 'function' ? ctx.get('workingDirectory') : ctx?.workingDirectory
    if (service && typeof service.get === 'function' && session) {
      const dir = service.get(session)
      if (typeof dir === 'string' && dir.trim()) return dir
    }
  } catch {
    /* 服务缺失时退回 cwd */
  }
  return process.cwd()
}

function sessionFromExec(exec) {
  return exec?.session ?? exec?.agent?.session ?? exec?.ctx?.session ?? null
}

function workspaceOf(args, ctx, exec) {
  const explicit = args?.workspace
  if (typeof explicit === 'string' && explicit.trim()) return resolve(explicit)
  return resolve(sessionWorkingDirectory(ctx, sessionFromExec(exec)))
}

function resolvePathArg(value, workspace) {
  const raw = String(value ?? '').trim()
  if (!raw) return ''
  return isAbsolute(raw) ? raw : resolve(workspace, raw)
}

// --------------------------------------------------------------------------
// 把工具入参翻译成 pcb_sandbox CLI 参数
// --------------------------------------------------------------------------
const REQUIRED = {
  probe: ['dump'],
  extract: ['dump'],
  eval: ['comps'],
  compare: ['comps'],
  check: ['comps', 'constraints'],
  opt: ['comps', 'constraints'],
  plan: ['comps'],
  verify: ['before', 'after'],
  describe: [],
}

const DEFAULTS = {
  extract: { out: 'pcb/sandbox/comps.json' },
  compare: { png: 'pcb/sandbox/compare.png' },
  opt: { out: 'pcb/sandbox/best.json' },
}

const AUTO_CONSTRAINTS = [
  'pcb/sandbox/constraints.json',
  'sandbox/constraints.json',
  'constraints.json',
]

function findAutoConstraints(workspace) {
  for (const rel of AUTO_CONSTRAINTS) {
    const candidate = resolve(workspace, rel)
    if (existsSync(candidate)) return candidate
  }
  return null
}

const FLAG_MAP = {
  probe: [['dump', '--dump', 'path']],
  extract: [
    ['dump', '--dump', 'path'],
    ['out', '--out', 'path'],
    ['profile', '--profile', 'path'],
    ['outline', '--outline', 'string'],
    ['rot_sign', '--rot-sign', 'number'],
  ],
  eval: [
    ['comps', '--comps', 'path'],
    ['place', '--place', 'path'],
    ['constraints', '--constraints', 'path'],
    ['exclude', '--exclude', 'string'],
    ['json', '--json', 'path'],
    ['png', '--png', 'path'],
    ['title', '--title', 'string'],
  ],
  compare: [
    ['comps', '--comps', 'path'],
    ['place', '--place', 'path'],
    ['base_place', '--base-place', 'path'],
    ['constraints', '--constraints', 'path'],
    ['exclude', '--exclude', 'string'],
    ['png', '--png', 'path'],
    ['title', '--title', 'string'],
    ['left_label', '--left-label', 'string'],
    ['right_label', '--right-label', 'string'],
    ['json', '--json', 'path'],
  ],
  check: [
    ['comps', '--comps', 'path'],
    ['constraints', '--constraints', 'path'],
    ['place', '--place', 'path'],
  ],
  opt: [
    ['comps', '--comps', 'path'],
    ['constraints', '--constraints', 'path'],
    ['out', '--out', 'path'],
    ['seed', '--seed', 'path'],
    ['iters', '--iters', 'number'],
    ['time_limit', '--time-limit', 'number'],
    ['seed_rng', '--seed-rng', 'number'],
    ['grid', '--grid', 'number'],
    ['cross_weight', '--cross-weight', 'number'],
    ['T0', '--T0', 'number'],
    ['T1', '--T1', 'number'],
  ],
  plan: [
    ['comps', '--comps', 'path'],
    ['place', '--place', 'path'],
    ['constraints', '--constraints', 'path'],
    ['out', '--out', 'path'],
  ],
  verify: [
    ['before', '--before', 'path'],
    ['after', '--after', 'path'],
    ['place', '--place', 'path'],
  ],
  describe: [],
}

function isMissing(value) {
  return value === undefined || value === null || (typeof value === 'string' && !value.trim())
}

function isPlainObject(value) {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

function writeTempJson(workspace, tag, value, tempFiles) {
  const file = join(workspace, `.pcb-sandbox-${tag}-${process.pid}-${Date.now()}-${tempFiles.length}.json`)
  writeFileSync(file, JSON.stringify(value, null, 1), 'utf8')
  tempFiles.push(file)
  return file
}

function prepareArgs(rawArgs, workspace, tempFiles) {
  const input = { ...(rawArgs ?? {}) }
  const action = String(input.action ?? '').trim()
  input.action = action

  if (['eval', 'compare', 'check', 'opt', 'plan'].includes(action) && isMissing(input.constraints)) {
    const guessed = findAutoConstraints(workspace)
    if (guessed) input.constraints = guessed
  }
  for (const [key, value] of Object.entries(DEFAULTS[action] ?? {})) {
    if (isMissing(input[key])) input[key] = value
  }

  for (const key of ['place', 'base_place']) {
    if (isPlainObject(input[key])) input[key] = writeTempJson(workspace, key, input[key], tempFiles)
  }
  if (isMissing(input.place) && isPlainObject(input.place_data)) {
    input.place = writeTempJson(workspace, 'place', input.place_data, tempFiles)
  }
  return input
}

function buildCliArgs(args, workspace) {
  const action = String(args?.action ?? '').trim()
  if (!Object.prototype.hasOwnProperty.call(REQUIRED, action)) {
    return { action, error: { code: 'E_ACTION', message: `未知 action：${action || '(空)'}`, hint: `可用：${Object.keys(REQUIRED).join(' / ')}` } }
  }
  const missing = REQUIRED[action].filter((key) => isMissing(args[key]))
  if (['plan', 'verify', 'compare'].includes(action) && isMissing(args.place)) {
    missing.push('place')
  }
  if (missing.length) {
    return { action, error: { code: 'E_ARGS', message: `${action} 缺少必填参数：${missing.join('、')}`, hint: '补上参数后重试；action="describe" 可看各字段含义和示例' } }
  }
  const cli = [action]
  for (const [key, flag, kind] of FLAG_MAP[action]) {
    let value = args[key]
    if (isMissing(value)) {
      if (action === 'extract' && key === 'profile') value = DEFAULT_PROFILE
      else continue
    }
    if (kind === 'path') cli.push(flag, resolvePathArg(value, workspace))
    else if (kind === 'number') {
      const num = Number(value)
      if (!Number.isFinite(num)) {
        return { action, error: { code: 'E_ARGS', message: `${key} 必须是数字，收到：${value}`, hint: '检查参数类型' } }
      }
      cli.push(flag, String(num))
    } else if (flag === '--outline') cli.push(`--outline=${String(value)}`)
    else cli.push(flag, String(value))
  }
  if (action === 'eval' && !isMissing(args.dist)) {
    const list = Array.isArray(args.dist) ? args.dist : String(args.dist).split(',')
    for (const item of list) {
      const spec = String(item ?? '').trim()
      if (spec) cli.push('--dist', spec)
    }
  }
  return { action, cli }
}

function ensureOutputDirs(args, workspace) {
  for (const key of ['out', 'json', 'png']) {
    const raw = args?.[key]
    if (isMissing(raw)) continue
    mkdirSync(dirname(resolvePathArg(raw, workspace)), { recursive: true })
  }
}

// --------------------------------------------------------------------------
// 结果摘要（给模型看的短句；完整 JSON 在 data 里）
// --------------------------------------------------------------------------
function fmt(value, digits = 1) {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits).replace(/\.0+$/, '') : String(value)
}

function summarize(action, ok, data, text, error) {
  if (!ok && error) {
    return `${action} 失败：${error.message}${error.hint ? `（${error.hint}）` : ''}`
  }
  if (!data) return text || `${action}: 退出码 ${ok ? 0 : 1}`
  switch (action) {
    case 'extract':
      return `extract：comps=${data.comps} pads=${data.pads} nets=${data.nets} roundtrip_max_err=${fmt(data.roundtrip_max_err ?? data.roundtrip_max_err_mil, 4)}` +
        (data.out ? ` → ${data.out}` : '') +
        (Array.isArray(data.warnings) && data.warnings.length ? `；提示：${data.warnings.join('；')}` : '')
    case 'eval': {
      const viol = Array.isArray(data.constraint_violations) ? data.constraint_violations : []
      const top = viol.slice(0, 3).join('；')
      return `eval：legal=${data.legal}  crossings=${data.crossings}  ratsnest=${fmt(data.ratsnest_mil)} mil  重叠=${(data.bbox_overlaps || []).length}  ` +
        `最小焊盘距=${fmt(data.min_pad_gap_mil)} mil  违规=${data.constraint_violation_count ?? 0}` +
        (top ? `（${top}${viol.length > 3 ? ' …' : ''}）` : '')
    }
    case 'compare': {
      const l = data.left || {}
      const r = data.right || {}
      const d = data.delta || {}
      const deltaCross = typeof d.crossings === 'number' ? `${d.crossings > 0 ? '+' : ''}${d.crossings}` : '?'
      const deltaLen = typeof d.ratsnest_mil === 'number' ? `${d.ratsnest_mil > 0 ? '+' : ''}${fmt(d.ratsnest_mil)} mil` : '?'
      return `compare：基线 ${l.legal ? 'legal' : 'illegal'}(${l.crossings} 交叉/${fmt(l.ratsnest_mil)} mil) → ` +
        `候选 ${r.legal ? 'legal' : 'illegal'}(${r.crossings} 交叉/${fmt(r.ratsnest_mil)} mil)，` +
        `Δ交叉=${deltaCross}  Δ线长=${deltaLen}` +
        (data.png ? `；对比图=${data.png}` : (data.png_ok === false ? `；未出图：${data.note || '渲染不可用'}` : ''))
    }
    case 'check':
      return text || (data.legal ? 'LEGAL' : 'ILLEGAL')
    case 'opt':
      return `opt：start ${data.start?.legal ? 'legal' : 'illegal'}(${data.start?.crossings} 交叉/${fmt(data.start?.ratsnest_mil)} mil) → ` +
        `best ${data.best?.legal ? 'legal' : 'illegal'}(${data.best?.crossings} 交叉/${fmt(data.best?.ratsnest_mil)} mil)，改 ${data.changed_count ?? 0} 件，` +
        `迭代 ${data.iters_done ?? '?'}（${fmt(data.elapsed_s ?? 0, 2)} s）` +
        (Array.isArray(data.warnings) && data.warnings.length ? `；注意：${data.warnings.join('；')}` : '')
    case 'plan':
      return `plan：legal=${data.legal}  crossings=${data.crossings}  ratsnest=${fmt(data.ratsnest_mil)} mil  改 ${(data.changes || []).length} 件` +
        ((data.constraint_violations || []).length ? `；违规 ${data.constraint_violations.length} 条` : '')
    case 'verify':
      return `verify：ok=${data.ok}  comps=${data.comps}  pads_checked=${data.pads_checked}  max_pad_err=${fmt(data.max_pad_err_mil, 4)} mil  mismatch=${data.mismatch_count}` +
        ((data.mismatches || []).length ? `（${data.mismatches.slice(0, 2).join('；')}）` : '')
    case 'probe':
      return `probe：components_found=${data.components_found ?? (data.comps ? 'yes' : 'no')}`
    case 'describe':
      return `pcb-sandbox ${data.version ?? ''}：${data.what ?? ''} 可用 action：${Object.keys(data.commands || {}).join(' / ')}`
    default:
      return `${action} 完成`
  }
}

function nextHint(action) {
  switch (action) {
    case 'describe':
      return '下一步：probe 看 dump 字段，或直接 extract 生成 comps.json'
    case 'probe':
      return '下一步：extract 生成 comps.json（不写 out 时默认 pcb/sandbox/comps.json）'
    case 'extract':
      return '下一步：写 constraints.json，再用 eval 评估基线'
    case 'eval':
      return '看并排对比用 compare；方案确认后 plan'
    case 'compare':
      return '方案确认后 plan，落位并回读后再 verify'
    case 'check':
      return '合法后 plan；不合法先看 data.constraint_violations'
    case 'opt':
      return '检查 data.changed 是否合理，再 eval/compare'
    case 'plan':
      return '按 data.changes 落位；保存并回读后 extract，再 verify'
    case 'verify':
      return '再运行 easyeda-agent 的 pcb drc / check / layout-lint'
    default:
      return ''
  }
}

function parseStructuredError(stderr) {
  const raw = String(stderr ?? '').trim()
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw)
    if (parsed && parsed.error) return parsed.error
  } catch {
    /* 不是 JSON，抛原文 */
  }
  const lines = raw.split(/\r?\n/).filter(Boolean)
  return { code: 'E_CLI', message: lines.slice(-3).join(' | ').slice(0, 600), hint: '看 stderr 原文或先 action="describe"' }
}

// --------------------------------------------------------------------------
// 工具定义
// --------------------------------------------------------------------------
const ACTION_ENUM = ['describe', 'probe', 'extract', 'eval', 'compare', 'check', 'opt', 'plan', 'verify']

function registerTools(ctx) {
  ctx.tools.register(defineTool({
    name: TOOL_NAME,
    description:
      '离线评估 PCB 器件布局。读 comps.json 和候选摆放，计算焊盘位置、MST 飞线交叉、线长、器件重叠、最小间距和约束违规。' +
      'eval 出指标或单张图；compare 出基线 vs 候选并排图；opt 在约束内微调；plan 生成落位清单；verify 核对回读坐标。' +
      '改器件位置或角度前先用它算方案，选定后再交给 easyeda-agent；用户没授权重排时只汇报、不落位。' +
      '沙盘不处理铜皮、过孔和真实间距规则，结果不能代替 pcb drc / check / lint。',
    parameters: {
      action: {
        type: 'string',
        required: true,
        enum: ACTION_ENUM,
        description:
          'describe 看帮助和示例；probe 查看 dump 字段；extract 把 dump 转成 comps.json；' +
          'eval 评估现状或候选；compare 对比基线和候选并出并排图；check 只查约束；' +
          'opt 在约束内局部微调；plan 生成落位清单；verify 核对回读坐标。',
      },
      workspace: { type: 'string', description: '工程工作目录（缺省用会话工作目录），相对路径以它为基准' },
      dump: { type: 'string', description: 'action=probe/extract：easyeda-agent `pcb dump --json` 导出的原始 dump 路径' },
      out: { type: 'string', description: 'action=extract/opt：输出 JSON 路径。extract 默认 pcb/sandbox/comps.json，opt 默认 pcb/sandbox/best.json；action=plan 可选' },
      comps: { type: 'string', description: 'action=eval/compare/check/opt/plan：extract 生成的 comps.json 路径' },
      place: { type: 'string', description: 'action=eval/compare/check/plan/verify：候选摆放，可传文件路径或对象 {"R2":[x,y,rot],...}；只写要动的器件' },
      place_data: { type: 'json', description: '候选摆放对象（place 的别名，兼容旧调用）' },
      base_place: { type: 'string', description: 'action=compare：基线摆放，路径或对象；缺省用 comps 当前摆放' },
      constraints: { type: 'string', description: 'action=eval/compare/check/opt/plan：约束 JSON 路径；省略时依次在工作区找 pcb/sandbox/constraints.json、sandbox/constraints.json、constraints.json' },
      profile: { type: 'string', description: 'action=extract：字段映射 JSON；缺省用随包 profiles/easyeda.json' },
      outline: { type: 'string', description: 'action=extract：手动指定板框 "minX,minY,maxX,maxY"（mil）；默认已能从 easyeda dump 的 outline.bbox/points 自动识别' },
      rot_sign: { type: 'number', enum: [-1, 1], description: 'action=extract：旋转方向符号，默认 1；往返自检失败时试 -1' },
      exclude: { type: 'string', description: 'action=eval/compare：统计飞线时排除的网络，逗号分隔；缺省用约束里的 exclude_nets，再缺省 GND,VCC5' },
      dist: { type: 'json', description: 'action=eval：焊盘中心距查询，字符串数组，如 ["C5.1:U1.31","C6.1:U1.40"]' },
      json: { type: 'string', description: 'action=eval/compare：另存评估或对比结果的 JSON 路径' },
      png: { type: 'string', description: 'action=eval/compare：PNG 路径。compare 省略时用 pcb/sandbox/compare.png；eval 省略则不出图。优先 matplotlib，缺失时用 Pillow 回退' },
      title: { type: 'string', description: 'action=eval/compare：PNG 标题；compare 时是整张图的总标题' },
      left_label: { type: 'string', description: 'action=compare：左侧基线子图标签，缺省 CURRENT' },
      right_label: { type: 'string', description: 'action=compare：右侧候选子图标签，缺省 CANDIDATE' },
      seed: { type: 'string', description: 'action=opt：起始摆放 JSON 路径；缺省从现状开始' },
      before: { type: 'string', description: 'action=verify：落位前抽取的 comps.json 路径' },
      after: { type: 'string', description: 'action=verify：落位并重新 extract 得到的 comps_after.json 路径' },
      iters: { type: 'number', description: 'action=opt：迭代次数，缺省 8000' },
      time_limit: { type: 'number', description: 'action=opt：时间上限（秒），缺省 180' },
      seed_rng: { type: 'number', description: 'action=opt：随机种子，缺省 1' },
      grid: { type: 'number', description: 'action=opt：网格步长（mil），缺省 5' },
      cross_weight: { type: 'number', description: 'action=opt：交叉数相对线长的权重，缺省 200' },
      T0: { type: 'number', description: 'action=opt：退火初温，缺省 3000' },
      T1: { type: 'number', description: 'action=opt：退火终温，缺省 5' },
    },
    timeoutMs: 300000,
    output: {
      schema: { type: 'json' },
      render: (_args, value) => contentFrom(value, value.summary),
    },
    async execute(args, exec) {
      const workspace = workspaceOf(args ?? {}, ctx, exec)
      const tempFiles = []
      const input = prepareArgs(args ?? {}, workspace, tempFiles)
      const built = buildCliArgs(input, workspace)
      const action = built.action || 'unknown'
      if (built.error) {
        for (const file of tempFiles) rmSync(file, { force: true })
        return {
          ok: false,
          action,
          error: built.error,
          summary: summarize(action, false, null, '', built.error),
          next: nextHint(action),
        }
      }
      try {
        ensureOutputDirs(input, workspace)
        const run = await runSandbox(built.cli, { cwd: workspace, timeoutMs: action === 'opt' ? 300000 : 120000 })
        if (run.spawnError) {
          const error = { code: 'E_SPAWN', message: `无法启动 Python：${run.spawnError.message ?? run.spawnError}`, hint: '设置 DSH_PCB_SANDBOX_PYTHON 指向可用的 Python 3' }
          return { ok: false, action, exit_code: null, error, summary: summarize(action, false, null, '', error), next: nextHint(action) }
        }
        if (run.timedOut) {
          const error = { code: 'E_TIMEOUT', message: `${action} 执行超时，已终止`, hint: '减小 iters/time_limit 或检查输入规模' }
          return { ok: false, action, exit_code: null, error, summary: summarize(action, false, null, '', error), next: nextHint(action) }
        }
        const stdout = String(run.stdout ?? '').trim()
        const stderr = String(run.stderr ?? '').trim()
        let data = null
        let text = ''
        if (stdout) {
          try {
            data = JSON.parse(stdout)
          } catch {
            text = stdout
          }
        }
        let ok = run.code === 0
        let error = null
        if (run.code === 2) {
          ok = false
          error = parseStructuredError(stderr) ?? { code: 'E_CLI', message: stderr || '参数或数据错误', hint: '先用 action="describe" 查看输入格式' }
        } else if (run.code === 1) {
          // eval/check/plan/opt/verify 的业务结果：约束不合法或 verify 不一致时 data 仍然有效
          ok = false
          if (!data && !text) {
            const parsed = parseStructuredError(stderr)
            error = parsed && parsed.code !== 'E_CLI' ? parsed : null
          }
        } else if (run.code !== 0) {
          ok = false
          error = parseStructuredError(stderr) ?? { code: 'E_CLI', message: `退出码 ${run.code}：${stderr || stdout || '未知错误'}` }
        }
        const payload = {
          ok,
          action,
          exit_code: run.code,
          summary: summarize(action, ok, data, text, error),
        }
        if (data !== null) payload.data = data
        else if (text) payload.text = text
        if (error) payload.error = error
        if (stderr && run.code === 2) payload.stderr = stderr.slice(0, 1200)
        const hint = nextHint(action)
        if (hint) payload.next = hint

        if ((action === 'eval' || action === 'compare') && input.png) {
          const pngAbs = resolvePathArg(input.png, workspace)
          if (existsSync(pngAbs)) {
            const saved = await saveImageRef(ctx, pngAbs)
            if (saved.image) payload.image = saved.image
            if (saved.note) payload.pngNote = saved.note
            payload.png = pngAbs
          } else {
            payload.pngNote = (data && (data.note || data.pngNote)) ||
              stderr.split(/\r?\n/).find((line) => line.includes('matplotlib') || line.includes('warn')) ||
              'PNG 未生成：运行环境可能同时缺少 matplotlib 和 Pillow，指标仍然有效。可把 DSH_PCB_SANDBOX_PYTHON 指向带 matplotlib 或 Pillow 的 Python。'
          }
        }
        return payload
      } catch (error) {
        const err = { code: error?.code ?? 'E_TOOL', message: String(error?.message ?? error), hint: error?.code === 'E_PYTHON' ? '设置 DSH_PCB_SANDBOX_PYTHON' : undefined }
        return { ok: false, action, error: err, summary: summarize(action, false, null, '', err), next: nextHint(action) }
      } finally {
        for (const file of tempFiles) {
          try {
            rmSync(file, { force: true })
          } catch {
            /* ignore */
          }
        }
      }
    },
  }))
}

// --------------------------------------------------------------------------
// 随包技能提供方
// --------------------------------------------------------------------------
function frontmatter(raw) {
  const match = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/.exec(raw)
  if (!match) throw new Error('skill 缺少 YAML frontmatter')
  const text = match[1]
  const name = /^name:\s*(.+?)\s*$/m.exec(text)?.[1]
  const quoted = /^description:\s*"([^"]*)"\s*$/m.exec(text)?.[1]
  const plain = /^description:\s*(?!["'])(.+?)\s*$/m.exec(text)?.[1]
  const description = quoted ?? plain
  if (!name || !description) throw new Error('skill frontmatter 需要 name 与单行 description')
  return { name, description, bodyStart: match[0].length }
}

function createSkillProvider() {
  const directory = join(PLUGIN_ROOT, 'skills', SKILL_NAME)
  const body = join(directory, 'SKILL.md')
  const candidates = []
  if (existsSync(body)) {
    const metadata = frontmatter(readFileSync(body, 'utf8'))
    if (metadata.name !== SKILL_NAME) throw new Error(`${body} 声明的是 ${metadata.name}，期望 ${SKILL_NAME}`)
    candidates.push({
      path: body,
      name: SKILL_NAME,
      description: metadata.description,
      invocation: { modelInvocable: true, userInvocable: true },
      provider: PROVIDER_NAME,
      source: 'bundled',
      resourceBase: { kind: 'directory', path: directory },
      rank: 620,
      locator: { body, bodyStart: metadata.bodyStart },
    })
  }
  return {
    name: PROVIDER_NAME,
    list: () => Promise.resolve(candidates),
    async get(candidate) {
      const selected = candidates.find((item) => item.name === candidate?.name && item.provider === candidate?.provider)
      if (!selected) return undefined
      const { rank: _rank, locator, ...summary } = selected
      return { ...summary, content: readFileSync(locator.body, 'utf8').slice(locator.bodyStart).trim() }
    },
  }
}

/** Cordis 插件名（与 package.json 保持一致）。 */
export const name = PROVIDER_NAME
export const inject = ['tools']

/** 注册工具与随包技能。 */
export function apply(ctx) {
  registerTools(ctx)
  try {
    const skills = typeof ctx.get === 'function' ? ctx.get('skills') : ctx.skills
    if (skills && typeof skills.registerProvider === 'function') {
      skills.registerProvider(createSkillProvider)
    }
  } catch (error) {
    ctx?.logger?.warn?.('dsh-pcb-layout-sandbox: 技能注册失败：%s', error?.message ?? error)
  }
}

/** 供自测直接检查内部纯函数（不对外承诺语义）。 */
export const __test = { buildCliArgs, summarize, resolvePython }
