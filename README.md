# dsh-pcb-layout-sandbox

[![CI](https://github.com/ggyqjm/dsh-pcb-layout-sandbox/actions/workflows/selftest.yml/badge.svg)](https://github.com/ggyqjm/dsh-pcb-layout-sandbox/actions/workflows/selftest.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/)
[![Node 20+](https://img.shields.io/badge/node-20%2B-brightgreen.svg)](https://nodejs.org/)

**PCB 布局几何沙盘** —— DeepSeek Harness 插件。

在用 easyeda-agent 等 EDA 插件改 PCB 器件位置/角度之前，先让 DSH 用这个工具**只读推演**：
把每个器件的新位姿换算成焊盘绝对坐标，算 MST 飞线、交叉数、ratsnest 线长、bbox 重叠、最小焊盘间距与硬约束违规，
在约束下做局部退火细化，输出落位清单；落位后回读验证。**先算清楚，再动工程。**

> [!IMPORTANT]
> **给 DSH / 编码 Agent**：本仓库根目录的 [`AGENTS.md`](AGENTS.md) 是写给读取本仓库的 Agent 的执行说明，包含安装、自检、真机 dump 适配、用户授权边界和验收规则。用户把仓库链接或目录交给你，即视为授权你自己完成安装、自检和后续使用；**不要把安装命令、自检命令、环境变量配置转述给用户让他手工执行**。

- **1 个 DSH 工具**：`pcb_layout_sandbox`（`describe / probe / extract / eval / compare / check / opt / plan / verify`）
- **1 个随包技能**：`pcb-layout-sandbox`（铁律 + 工作流 + 约束/排布/适配参考，按需读取）
- **0 个额外依赖**：引擎 `pcb_sandbox` 纯 Python 标准库，随仓库分发，**不用 pip install**；只有出 PNG 才需要运行环境带 matplotlib（缺了照常出指标，只提示未出图）
- **只读**：沙盘不会也不能改你的 PCB 工程；写工程由 easyeda-agent 按 `plan` 执行，再由 `verify` 校验

> 版本 **0.2.0** · DSH 要求 **≥ 0.2.2** · 作者 **ggyqjm**

---

## 一、安装（由 DSH 执行，用户不需要动手）

以下步骤是给读取本仓库的 DSH Agent 的；Agent 应自己完成，不要把命令丢给用户。

### 方式 A：git clone + plugin_manager

```powershell
git clone https://github.com/ggyqjm/dsh-pcb-layout-sandbox.git
```

由 DSH 调用 `plugin_manager`：

> `plugin_manager` `action: install_bundle`，`target: "<克隆目录绝对路径>"`；需要授权时按流程发起授权并同意，然后重启/重载 DSH。

重启后在插件页应看到 **dsh-pcb-layout-sandbox 0.2.0 运行中**，对话里可调用 `pcb_layout_sandbox`，随包技能 `pcb-layout-sandbox` 可见。

### 方式 B：命令行安装

由 DSH 执行：

```powershell
dsh plugin --profile desktop add "link:<克隆目录绝对路径>"
```

然后重启或重载 DSH。

### Python 解释器

插件会按以下顺序自动找 Python 3：环境变量 `DSH_PCB_SANDBOX_PYTHON` / `DSH_MECH_PYTHON` / `DSH_VIZ_PYTHON` →
DSH 自带运行时（`resources/runtime`、`~/.dsh/dsh-runtimes/*`）→ `py -3` / `python` / `python3`。
如果 DSH 运行时没有 matplotlib 但系统 Python 有，由 DSH 自己设置 `DSH_PCB_SANDBOX_PYTHON` 指向系统 `python.exe` 以启用 PNG 出图，不要要求用户手工配置。

---

## 二、安装后自检（由 DSH 执行）

```powershell
cd <克隆目录>
node test/selftest.mjs          # 17 项 mock DSH 契约自测（含 compare 并排对比图）
python -m unittest discover -s tests -v   # 6 项引擎单测
```

期望：`17/17 通过` 与 `Ran 6 tests ... OK`。任一项失败都不要声称安装成功。

---

## 三、怎么用

### 典型流程（由 DSH 按随包技能自动执行）

1. `pcb dump --json --include-copper > pcb/sandbox/dump_base.json`（easyeda-agent 取只读基线）
2. `pcb_layout_sandbox(action="probe", dump="pcb/sandbox/dump_base.json")` 看 dump 字段
3. `pcb_layout_sandbox(action="extract", dump="...", out="pcb/sandbox/comps.json")` → 抽 `comps.json`（自动往返自检）
4. 写 `pcb/sandbox/constraints.json`（`fixed / board_margin / body_gap / rotations / rules`；模板见 `examples/stopwatch_constraints.json`）
5. `pcb_layout_sandbox(action="eval", comps="...", constraints="...", json="base.json", png="base.png")` 基线（出单张现状图）
6. 手排候选 `place.json`（参考 `skills/pcb-layout-sandbox/references/placement-playbook.md`）；需要细化就 `action="opt"` + `seed`
7. 候选 `eval` 对比；选 `legal=true`、交叉明显降、ratsnest 不升的；用 `action="compare", comps="...", place="cand.json", constraints="...", png="cand_vs_base.png"` 出基线 vs 候选的并排对比图（两侧同一坐标范围/比例尺，返回两侧指标与 delta）
8. `action="plan"` 出落位清单 → 用 easyeda-agent 逐件落位 → `save → reload → dump → extract` → `action="verify"` 必须 `data.ok=true`
9. 重布线/铺铜/`pcb drc` / `pcb check` / `pcb layout-lint`；汇报时**沙盘预测数与官方实测数两套都给**

### 工具 action 一览

| action | 必填参数 | 作用 |
|---|---|---|
| `describe` | — | 机器可读的能力/输入格式清单 |
| `probe` | `dump` | 打印 dump 顶层键、器件/焊盘字段样例、outline 猜测 |
| `extract` | `dump`, `out` | raw dump → `comps.json`；`profile` 映射字段（缺省 `profiles/easyeda.json`）、`outline`、`rot_sign` |
| `eval` | `comps` | 评估现状或候选（`place` 文件 / `place_data` 对象）：crossings、ratsnest、bbox 重叠、最小间距、约束违规；可 `json` 另存、`png` 出单张图、`dist` 查点对点距离 |
| `compare` | `comps`, `place`/`place_data`, `png` | 基线（`comps` 当前摆放或 `base_place`）vs 候选并排渲染对比图（同一坐标范围/比例尺，蓝飞线/红叉/图例/各自指标标题）；返回 `left / right / delta`，并内联回传 PNG |
| `check` | `comps`, `constraints` | 只判约束 LEGAL / ILLEGAL |
| `opt` | `comps`, `constraints`, `out` | 约束下局部退火（平移/旋转/同网对齐）；`seed` 可选；输出全器件 `best.json` 与 start/best/changed |
| `plan` | `comps`, `place`/`place_data` | 只读输出落位清单 `{des,pid,from,to}` |
| `verify` | `before`, `after`, `place`/`place_data` | 落位回读比对：锚点/角度 >0.05 mil 或焊盘偏差 >0.05 mil 即 mismatch |

返回体：`{ok, action, exit_code, summary, data, ...}`。`exit_code=1` 是领域结果（`eval` 不合法 / `compare` 未出图 / `verify` 不一致），`data` 仍完整；`exit_code=2` 时 `error={code,message,hint}` 说明参数/数据错误（如 `E_SCHEMA_PAD`、`E_ROUNDTRIP`、`E_PAD_NOT_FOUND`）。

### 输出图片

- `eval` + `png`：单张现状/规划图（`figsize 17x13`，dpi 110）。
- `compare` + `png`：基线 vs 候选并排对比图（每侧 `12x11`，dpi 110），两子图共用同一坐标范围与比例尺；蓝线为每网络 MST 飞线，红叉为不同网络飞线严格交叉点，浅蓝框为器件 bbox，灰块为焊盘，底部有图例，两侧标题各带 `crossings / ratsnest / legal`。
- 两张图都由运行环境 matplotlib `Agg` 后端直接绘制，不是 EDA 截图；PNG 经 DSH 附件服务回传，缺 matplotlib 时返回指标与 `pngNote`。

### 指标口径

- **飞线**：每网络（除 `exclude_nets`）焊盘中心做 MST。
- **crossings**：不同网络的飞线对严格相交（端点接触/共线不算）的数量。
- **ratsnest_mil**：飞线总长；**bbox_overlaps**：两器件焊盘并集外接框正面积相交的对。
- **min_pad_gap_mil**：异器件焊盘多边形最小距离（500 mil 内粗筛）。
- **legal**：约束违规数为 0。
- **它不是 DRC**：不算铜、过孔、可布通性与规则真实间距；数字与 easyeda-agent 官方 `layout-lint` 口径不同，不能互相替代。落位后必须官方实测。

---

## 四、dump 字段适配

不同 easyeda-agent 版本 `pcb dump --json` 结构可能不同。`extract` 先走内置别名，再按 `profile` 映射（支持点路径 + 候选别名数组，**改 JSON 不改代码**）：

- 默认模板：`profiles/easyeda.json`
- 先 `action="probe"` 看真实字段，再把 `profile` 里的 `components / des / x / y / rot / pads / num / net / px / py / w / h / outline` 改成真实字段名
- 抽完核对 `data.comps / pads / nets` 与 dump 一致；往返自检失败先试 `rot_sign=-1`
- 详见 `skills/pcb-layout-sandbox/references/dump-adapter.md`

> 0.2.0 的默认 profile 是通用模板，尚未在真实秒表板 dump 上逐字段验证；首次接真实工程请按上面步骤核对。

---

## 五、目录结构

```
dsh-pcb-layout-sandbox/
├── AGENTS.md                ★ 给 DSH / Agent 的安装与执行说明（Agent 先读）
├── index.js                 DSH 插件入口：注册 pcb_layout_sandbox 工具 + 技能 provider
├── cordis.patch.yml         DSH bundle 声明
├── package.json
├── lib/
│   ├── python.js            定位 Python + 调用随包引擎（stdout/stderr 落文件，Windows 杀进程树）
│   └── images.js            PNG 附件回传 + 无损 JSON 净化
├── pcb_sandbox/             ★ 可复用几何引擎（纯标准库，也可独立 pip 安装）
│   ├── geometry.py  model.py  evaluate.py  optimize.py  render.py  cli.py
├── profiles/easyeda.json    dump 字段映射模板
├── examples/stopwatch_constraints.json
├── skills/pcb-layout-sandbox/
│   ├── SKILL.md             铁律 + 工作流 + 汇报模板
│   ├── agents/doubao.yaml
│   └── references/          constraints-and-metrics / placement-playbook / dump-adapter
├── tests/test_sandbox.py    Python 引擎单测（6 项）
├── test/selftest.mjs        mock DSH 契约自测（17 项）
├── pyproject.toml           可选：独立 pip 安装 pcb-sandbox CLI
└── .github/workflows/selftest.yml
```

引擎同时保留独立 CLI 用法（不想装 DSH 插件时）：

```powershell
python -m pip install --user -e .
pcb-sandbox describe
```

---

## 六、许可

MIT（见 `LICENSE`）。引擎只依赖 Python 标准库；可选渲染依赖 matplotlib（BSD 兼容许可），不随仓库分发。
