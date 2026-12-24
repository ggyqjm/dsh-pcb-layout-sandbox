/**
 * 离线自测：用 mock ctx 加载 DSH 插件，走一遍 describe → probe → extract → eval → compare → check
 * → opt → plan → verify，并检查返回值是无损 JSON。
 *
 * 运行：node test/selftest.mjs
 * 只依赖 Node 20+ 与 Python 3 标准库；PNG 那一步在无 matplotlib 时按降级路径通过。
 */
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const HERE = dirname(fileURLToPath(import.meta.url))
const ROOT = dirname(HERE)
const TMP = join(HERE, 'tmp')

const results = []
function record(name, ok, detail = '') {
  results.push({ name, ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? `  — ${detail}` : ''}`)
}

function rpt(x, y, deg) {
  const a = (deg * Math.PI) / 180
  const c = Math.cos(a)
  const s = Math.sin(a)
  return [x * c - y * s, x * s + y * c]
}

function makeDump() {
  const comps = []
  const add = (des, x, y, rot, pads, pid) => {
    const pl = pads.map(([num, net, dx, dy, w, h]) => {
      const [ax, ay] = rpt(dx, dy, rot)
      return { padNumber: num, netName: net, x: x + ax, y: y + ay, width: w, height: h }
    })
    comps.push({ designator: des, x, y, rotation: rot, primitiveId: pid, pads: pl })
  }
  add('U1', 250, 500, 0, [
    ['1', 'VCC5', -150, 0, 30, 30],
    ['2', 'P00', -50, 0, 30, 30],
    ['3', 'P01', 50, 0, 30, 30],
    ['4', 'GND', 150, 0, 30, 30],
  ], 'pidU1')
  add('R2', 800, 500, 0, [['1', 'P00', -30, 0, 40, 20], ['2', 'SEG_A', 30, 0, 40, 20]], 'pidR2')
  add('R3', 800, 600, 0, [['1', 'P01', -30, 0, 40, 20], ['2', 'SEG_B', 30, 0, 40, 20]], 'pidR3')
  add('C5', 800, 800, 0, [['1', 'VCC5', -15, 0, 30, 20], ['2', 'GND', 15, 0, 30, 20]], 'pidC5')
  add('DS1', 900, 550, 0, [['1', 'SEG_A', 0, -50, 40, 40], ['2', 'SEG_B', 0, 50, 40, 40]], 'pidDS1')
  return { board: { outline: { minX: 0, minY: 0, maxX: 1200, maxY: 1000 } }, components: comps }
}

function losslessProblems(value, path = '$') {
  const problems = []
  const ancestors = new Set()
  const walk = (node, at) => {
    if (node === undefined) return problems.push(`${at} 是 undefined`)
    if (node === null || typeof node === 'boolean' || typeof node === 'string') return
    if (typeof node === 'number') {
      if (!Number.isFinite(node) || Object.is(node, -0)) problems.push(`${at} 非有限数或 -0`)
      return
    }
    if (typeof node !== 'object') return problems.push(`${at} 类型 ${typeof node} 不可序列化`)
    if (ancestors.has(node)) return problems.push(`${at} 有环`)
    ancestors.add(node)
    if (Array.isArray(node)) {
      if (Object.getPrototypeOf(node) !== Array.prototype) problems.push(`${at} 数组原型异常`)
      for (let i = 0; i < node.length; i += 1) if (!(i in node)) problems.push(`${at}[${i}] 空洞`)
      for (const item of node) walk(item, `${at}[]`)
    } else {
      const proto = Object.getPrototypeOf(node)
      if (proto !== null && proto !== Object.prototype) problems.push(`${at} 不是纯对象`)
      for (const key of Reflect.ownKeys(node)) walk(node[key], `${at}.${String(key)}`)
    }
    ancestors.delete(node)
  }
  walk(value, path)
  return problems
}

mkdirSync(TMP, { recursive: true })
const registered = new Map()
const providerCalls = []
const mockAttachments = {
  imageLimits: { maxImageBytes: 20 * 1024 * 1024 },
  async saveImage({ data }) {
    return { attachmentId: 'mock-png', mediaType: 'image/png', bytes: data?.byteLength ?? data?.length ?? 0 }
  },
}
const ctx = {
  tools: { register(def) { registered.set(def.name, def) } },
  get(key) {
    if (key === 'skills') return { registerProvider(factory) { providerCalls.push(factory) } }
    if (key === 'attachments') return mockAttachments
    if (key === 'workingDirectory') return { get: () => TMP }
    return undefined
  },
  logger: { warn() {}, info() {} },
}

const plugin = await import(pathToFileURL(join(ROOT, 'index.js')).href)
plugin.apply(ctx, {})
const tool = registered.get('pcb_layout_sandbox')
record('插件加载：导出 name/inject/apply，注册 pcb_layout_sandbox 工具',
  plugin.name === 'dsh-pcb-layout-sandbox' && Array.isArray(plugin.inject)
    && typeof plugin.apply === 'function' && Boolean(tool) && registered.size === 1,
  `name=${plugin.name} 工具=${[...registered.keys()].join(',')}`)

record('随包技能提供方被注册', providerCalls.length === 1)
let skillOk = false
let skillDetail = ''
if (providerCalls.length === 1) {
  const provider = providerCalls[0]()
  const list = await provider.list()
  const selected = list.find((item) => item.name === 'pcb-layout-sandbox')
  if (selected) {
    const full = await provider.get(selected)
    skillOk = (full.content ?? '').length > 500 && /pcb_layout_sandbox/.test(full.content)
    skillDetail = `${full.content.length} 字符`
  }
}
record('随包技能 pcb-layout-sandbox 可列出并读取', skillOk, skillDetail)

async function run(args) {
  const value = await tool.execute(args, {})
  const problems = losslessProblems(value)
  if (problems.length) throw new Error(`返回值不是无损 JSON：${problems.slice(0, 3).join('；')}`)
  return value
}

const ws = { workspace: TMP }
writeFileSync(join(TMP, 'dump.json'), JSON.stringify(makeDump(), null, 1), 'utf8')
const CONS = {
  fixed: ['DS1'], board_margin: 10, body_gap: 5, exclude_nets: ['GND', 'VCC5'],
  rules: [{ type: 'max_pad_dist', a: 'C5.1', b: 'U1.1', max: 100, label: 'decap' }],
}
writeFileSync(join(TMP, 'constraints.json'), JSON.stringify(CONS), 'utf8')
writeFileSync(join(TMP, 'place_c5.json'), JSON.stringify({ C5: [115, 470, 0] }), 'utf8')
writeFileSync(join(TMP, 'seed_c5.json'), JSON.stringify({ C5: [115, 470, 0] }), 'utf8')

try {
  const d = await run({ action: 'describe', ...ws })
  record('describe 自述', d.ok === true && d.data.version === '0.4.0' && Boolean(d.data.commands?.eval), d.summary)
} catch (e) { record('describe 自述', false, e.message) }

try {
  const p = await run({ action: 'probe', dump: 'dump.json', ...ws })
  record('probe 找到器件列表', p.ok === true && p.data.components_found === true && p.data.components_count === 5, p.summary)
} catch (e) { record('probe', false, e.message) }

try {
  const x = await run({ action: 'extract', dump: 'dump.json', out: 'comps.json', ...ws })
  record('extract 合成 dump（5 器件/12 焊盘/6 网，往返自检通过）',
    x.ok === true && x.data.comps === 5 && x.data.pads === 12 && x.data.nets === 6 && existsSync(join(TMP, 'comps.json')),
    x.summary)
} catch (e) { record('extract', false, e.message) }

try {
  const x = await run({ action: 'extract', dump: 'dump.json', ...ws })
  record('extract 省略 out 时写入默认 pcb/sandbox/comps.json，并带下一步提示',
    x.ok === true && String(x.data?.out ?? '').replace(/\\/g, '/').endsWith('pcb/sandbox/comps.json')
      && existsSync(join(TMP, 'pcb', 'sandbox', 'comps.json')) && typeof x.next === 'string' && x.next.length > 0,
    x.summary)
} catch (e) { record('extract 默认输出', false, e.message) }

// 真实 easyeda-agent dump 形态：outline 是 bbox+points polygon；rot=90 的 RECT 焊盘 width/height 是旋转后 AABB。
const easyedaDump = {
  outline: { bbox: { minX: -5, minY: -5, maxX: 3154.6, maxY: 2367.2 }, points: [[0, 0], [3149.6, 0], [3149.6, 2362.2], [0, 2362.2]] },
  components: [{ designator: 'R10', x: 100, y: 200, rotation: 90, primitiveId: 'pidR10',
    pads: [{ padNumber: '2', net: 'P00', x: 90, y: 200, width: 34, height: 31.8, rotation: 90, shape: ['RECT', 31.8, 34, 0] }] }],
}
writeFileSync(join(TMP, 'dump_easyeda.json'), JSON.stringify(easyedaDump, null, 1), 'utf8')
try {
  const x = await run({ action: 'extract', dump: 'dump_easyeda.json', out: 'comps_easyeda.json', ...ws })
  const comps = JSON.parse(readFileSync(join(TMP, 'comps_easyeda.json'), 'utf8'))
  const pad = comps.comps?.[0]?.pads?.[0] ?? {}
  record('extract easyeda 形态：polygon 板框自动识别，旋转焊盘局部 w/h 不再对调',
    x.ok === true && x.data.outline?.minX === -5 && x.data.outline?.maxX === 3154.6
      && x.data.pad_size_source?.shape === 1 && Math.abs(pad.w - 31.8) < 1e-6 && Math.abs(pad.h - 34) < 1e-6,
    `${x.summary}；outline=${JSON.stringify(x.data?.outline)} pad=${pad.w}x${pad.h}`)
} catch (e) { record('extract easyeda 形态', false, e.message) }

try {
  const x = await run({ action: 'extract', dump: 'dump.json', out: 'comps_negative_outline.json', outline: '-5,-5,1200,1000', ...ws })
  record('extract --outline 负值不再被 argparse 当成选项',
    x.ok === true && x.data.outline?.minX === -5 && x.data.outline?.maxY === 1000, x.summary)
} catch (e) { record('extract --outline 负值', false, e.message) }

try {
  const e = await run({ action: 'eval', comps: 'comps.json', constraints: 'constraints.json', json: 'base_result.json', ...ws })
  const legalData = e.data ?? {}
  record('eval 基线：C5 去耦违规 → ok=false、exit_code=1、data 仍完整',
    e.ok === false && e.exit_code === 1 && legalData.legal === false && legalData.constraint_violation_count >= 1
      && typeof legalData.crossings === 'number' && existsSync(join(TMP, 'base_result.json')),
    e.summary)
} catch (e) { record('eval 基线', false, e.message) }

try {
  mkdirSync(join(TMP, 'pcb', 'sandbox'), { recursive: true })
  writeFileSync(join(TMP, 'pcb', 'sandbox', 'constraints.json'), JSON.stringify(CONS), 'utf8')
  const e = await run({ action: 'eval', comps: 'comps.json', ...ws })
  record('eval 省略 constraints 时自动读取 pcb/sandbox/constraints.json',
    e.ok === false && e.data?.legal === false && e.data?.constraint_violation_count >= 1,
    e.summary)
} catch (e) { record('eval 自动约束', false, e.message) }

try {
  const e = await run({ action: 'eval', comps: join(TMP, 'comps.json'), workspace: join(TMP, 'pcb') })
  record('eval 在 workspace=pcb 时也能自动找到 sandbox/constraints.json',
    e.ok === false && e.data?.legal === false && e.data?.constraint_violation_count >= 1,
    e.summary)
} catch (e) { record('eval 子目录自动约束', false, e.message) }

try {
  const o = await run({
    action: 'opt', comps: join(TMP, 'comps.json'), seed: join(TMP, 'seed_c5.json'),
    out: join(TMP, 'auto_best.json'), workspace: join(TMP, 'pcb', 'sandbox'), iters: 30, time_limit: 5,
  })
  record('opt 在 workspace=pcb/sandbox 时自动读取同目录 constraints.json',
    o.ok === true && o.data.best?.legal === true && existsSync(join(TMP, 'auto_best.json')), o.summary)
} catch (e) { record('opt 自动约束', false, e.message) }

try {
  const e = await run({ action: 'eval', comps: 'comps.json', place: 'place_c5.json', constraints: 'constraints.json', dist: ['C5.1:U1.1'], png: 'out/legal.png', ...ws })
  const attached = Boolean(e.image) || Boolean(e.pngNote)
  record('eval 合法候选：legal=true、C5.1→U1.1=30 mil、PNG 附件或降级提示',
    e.ok === true && e.exit_code === 0 && e.data.legal === true && Math.abs(e.data.dist['C5.1:U1.1'] - 30) < 0.01 && attached,
    `${e.summary}；${e.image ? 'PNG 已内联' : e.pngNote}`)
} catch (e) { record('eval 合法候选', false, e.message) }

try {
  const c = await run({ action: 'compare', comps: 'comps.json', place: 'place_c5.json', constraints: 'constraints.json', png: 'out/compare.png', left_label: 'CURRENT', right_label: 'CANDIDATE', ...ws })
  const rendered = c.ok === true && c.data?.ok === true && existsSync(join(TMP, 'out/compare.png')) && Boolean(c.image)
  const degraded = c.ok === true && c.exit_code === 0 && c.data?.ok === true && c.data?.png_ok === false && Boolean(c.pngNote)
  record('compare 基线 vs 候选：并排 PNG 回传或降级提示，两侧指标与 delta 完整',
    (rendered || degraded) && c.data?.left?.crossings === 0 && c.data?.left?.legal === false
      && c.data?.right?.legal === true && c.data?.delta?.crossings === 0,
    `${c.summary}；${rendered ? 'PNG 已内联' : c.pngNote}`)
} catch (e) { record('compare', false, e.message) }

try {
  const c = await run({ action: 'compare', comps: 'comps.json', place_data: { C5: [115, 470, 0] }, constraints: 'constraints.json', png: 'out/compare_data.png', ...ws })
  record('compare 支持 place_data 免落盘', c.data?.right?.legal === true && (Boolean(c.image) || Boolean(c.pngNote)), c.summary)
} catch (e) { record('compare place_data', false, e.message) }

try {
  const c = await run({ action: 'compare', comps: 'comps.json', place: { C5: [115, 470, 0] }, constraints: 'constraints.json', ...ws })
  const rendered = c.ok === true && c.data?.ok === true
    && existsSync(join(TMP, 'pcb', 'sandbox', 'compare.png')) && Boolean(c.image)
  const degraded = c.ok === true && c.exit_code === 0 && c.data?.ok === true && c.data?.png_ok === false && Boolean(c.pngNote)
  record('compare 直接传 place 对象、省略 png 时用默认对比图路径',
    (rendered || degraded) && c.data?.right?.legal === true,
    `${c.summary}；${rendered ? 'PNG 已内联' : c.pngNote}`)
} catch (e) { record('compare 默认出图', false, e.message) }

try {
  const c = await run({ action: 'check', comps: 'comps.json', place_data: { C5: [115, 470, 0] }, constraints: 'constraints.json', ...ws })
  record('check（place_data 免落盘）LEGAL', c.ok === true && /^LEGAL/.test(c.text ?? ''), c.summary)
} catch (e) { record('check', false, e.message) }

try {
  const o = await run({ action: 'opt', comps: 'comps.json', seed: 'seed_c5.json', constraints: 'constraints.json', iters: 60, time_limit: 5, ...ws })
  record('opt 从合法 seed 细化：省略 out 时写入默认 pcb/sandbox/best.json 且 best legal',
    o.ok === true && o.data.best?.legal === true && existsSync(join(TMP, 'pcb', 'sandbox', 'best.json')) && typeof o.data.changed_count === 'number',
    o.summary)
} catch (e) { record('opt', false, e.message) }

try {
  const p = await run({ action: 'plan', comps: 'comps.json', place: 'place_c5.json', constraints: 'constraints.json', out: 'plan.json', ...ws })
  record('plan 输出落位清单（C5 一项）',
    p.ok === true && p.data.legal === true && p.data.changes?.length === 1 && p.data.changes[0].des === 'C5'
      && p.data.changes[0].pid === 'pidC5' && existsSync(join(TMP, 'plan.json')),
    p.summary)
} catch (e) { record('plan', false, e.message) }

try {
  const comps = JSON.parse(readFileSync(join(TMP, 'comps.json'), 'utf8'))
  const c5 = comps.comps.find((c) => c.des === 'C5')
  c5.x = 115
  c5.y = 470
  writeFileSync(join(TMP, 'comps_after.json'), JSON.stringify(comps), 'utf8')
  const v = await run({ action: 'verify', before: 'comps.json', after: 'comps_after.json', place: 'place_c5.json', ...ws })
  record('verify 落位一致：data.ok=true、max_pad_err=0',
    v.ok === true && v.data.ok === true && v.data.pads_checked === 12 && v.data.max_pad_err_mil === 0,
    v.summary)
  c5.y = 471
  writeFileSync(join(TMP, 'comps_after_bad.json'), JSON.stringify(comps), 'utf8')
  const bad = await run({ action: 'verify', before: 'comps.json', after: 'comps_after_bad.json', place: 'place_c5.json', ...ws })
  record('verify 抓 1 mil 偏移：ok=false、exit_code=1、mismatch>=1',
    bad.ok === false && bad.exit_code === 1 && bad.data.ok === false && bad.data.mismatch_count >= 1,
    bad.summary)
} catch (e) { record('verify', false, e.message) }

try {
  const err = await run({ action: 'eval', comps: 'no_such_file.json', ...ws })
  record('错误路径：缺文件返回结构化 error（exit_code=2）',
    err.ok === false && err.exit_code === 2 && Boolean(err.error?.message) && err.error.code !== 'E_ARGS',
    `${err.error?.code}: ${err.error?.message}`)
} catch (e) { record('错误路径', false, e.message) }

try {
  const err = await run({ action: 'eval', ...ws })
  record('错误路径：缺必填参数返回 E_ARGS', err.ok === false && err.error?.code === 'E_ARGS', err.summary)
} catch (e) { record('缺参错误', false, e.message) }

rmSync(TMP, { recursive: true, force: true })

const failed = results.filter((r) => !r.ok)
console.log(`\n${results.length - failed.length}/${results.length} 通过`)
if (failed.length) {
  for (const item of failed) console.log(`  - ${item.name}: ${item.detail}`)
  process.exitCode = 1
}
