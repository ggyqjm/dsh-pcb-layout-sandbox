# dsh-pcb-layout-sandbox

[![CI](https://github.com/ggyqjm/dsh-pcb-layout-sandbox/actions/workflows/selftest.yml/badge.svg)](https://github.com/ggyqjm/dsh-pcb-layout-sandbox/actions/workflows/selftest.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/)
[![Node 20+](https://img.shields.io/badge/node-20%2B-brightgreen.svg)](https://nodejs.org/)

DeepSeek Harness 插件，用于在修改 PCB 器件位置或角度前做只读的布局评估。

把器件的新位姿换算成焊盘绝对坐标，计算 MST 飞线、交叉数、ratsnest 总长、器件 bbox 重叠、最小焊盘间距和约束违规；可以在约束内做局部退火细化、生成落位清单，并在落位后回读核对。写工程仍由 easyeda-agent 完成。

本项目授权 [DSH Plugin](https://dsh-plugin.org/) 收录本仓库，并在该站展示插件信息。

> 给 DSH / 编码 Agent：仓库根目录的 [`AGENTS.md`](AGENTS.md) 说明安装、自检、真机 dump 适配和验收规则。用户给出仓库链接或目录后，由你完成安装、自检和后续使用，不要把命令转述给用户。

- 1 个 DSH 工具：`pcb_layout_sandbox`（`describe / probe / extract / eval / compare / check / opt / plan / verify`）
- 1 个随包技能：`pcb-layout-sandbox`（流程、约束、排布参考）
- 引擎只依赖 Python 标准库，随仓库分发，不需要 `pip install`；PNG 渲染优先用 matplotlib，缺失时用 Pillow 回退，两者都没有时仍返回全部指标
- 沙盘只读，不修改 PCB 工程；写工程由 easyeda-agent 按 `plan` 执行，再由 `verify` 核对

版本 **0.4.0** · DSH 要求 **≥ 0.2.2** · 作者 **ggyqjm**

---

## 一、安装（由 DSH 执行）

以下步骤由 Agent 自己完成。

### 方式 A：git clone + plugin_manager

```bash
git clone https://github.com/ggyqjm/dsh-pcb-layout-sandbox.git
```

由 DSH 调用 `plugin_manager`：`action: install_bundle`，`target: "<克隆目录绝对路径>"`；需要授权时按流程发起并同意，然后重启或重载 DSH。

重启后插件页应显示 **dsh-pcb-layout-sandbox 0.4.0 运行中**，对话中可调用 `pcb_layout_sandbox`，随包技能 `pcb-layout-sandbox` 可见。

### 方式 B：命令行安装

```bash
dsh plugin --profile desktop add "link:<克隆目录绝对路径>"
# 或直接按源码安装
dsh plugin --profile web add github:ggyqjm/dsh-pcb-layout-sandbox
```

然后重启或重载 DSH。

### Python 解释器

插件按以下顺序查找 Python 3：环境变量 `DSH_PCB_SANDBOX_PYTHON` / `DSH_MECH_PYTHON` / `DSH_VIZ_PYTHON` → DSH 自带运行时（`resources/runtime`、`~/.dsh/dsh-runtimes/*`）→ `py -3` / `python` / `python3`。

DSH 自带 Python 通常没有 matplotlib 但带 Pillow，会自动走 Pillow 回退出 PNG；两者都缺时仍返回指标，由 `pngNote` 说明。也可设置 `DSH_PCB_SANDBOX_PYTHON` 指向带 matplotlib/Pillow 的 Python。

---

## 二、安装后自检（由 DSH 执行）

```bash
cd <克隆目录>
node test/selftest.mjs                     # 24 项 mock DSH 契约自测
python -m unittest discover -s tests -v    # 11 项引擎与适配单测
```

期望：`24/24 通过` 与 `Ran 11 tests ... OK`。任一项失败都不要声称安装成功。

---

## 三、使用

### 典型流程

1. `pcb dump --json --include-copper > pcb/sandbox/dump_base.json`（easyeda-agent 取只读基线）
2. `pcb_layout_sandbox(action="probe", dump="pcb/sandbox/dump_base.json")` 查看 dump 字段
3. `pcb_layout_sandbox(action="extract", dump="pcb/sandbox/dump_base.json")` 生成 `comps.json`（不写 `out` 时默认 `pcb/sandbox/comps.json`，自动往返自检）
4. 写 `pcb/sandbox/constraints.json`（`fixed / board_margin / body_gap / rotations / rules`，通用模板见 `examples/constraints.template.json`，秒表板专用示例见 `examples/stopwatch_constraints.json`）；后续 action 省略 `constraints` 时会在工作区依次查找 `pcb/sandbox/constraints.json`、`sandbox/constraints.json`、`constraints.json`
5. `pcb_layout_sandbox(action="eval", comps="pcb/sandbox/comps.json", json="pcb/sandbox/base.json", png="pcb/sandbox/base.png")` 评估现状
6. 手排候选 `place.json`（参考 `skills/pcb-layout-sandbox/references/placement-playbook.md`）；需要细化时用 `action="opt"` + `seed`，不写 `out` 时默认 `pcb/sandbox/best.json`
7. `action="compare", comps="pcb/sandbox/comps.json", place="pcb/sandbox/cand.json"` 看基线 vs 候选并排图；不写 `png` 时默认 `pcb/sandbox/compare.png`，返回 `left / right / delta`
8. `action="plan"` 生成落位清单 → easyeda-agent 逐件落位 → `save → reload → dump → extract` → `action="verify"` 必须 `data.ok=true`
9. 重布线、铺铜，跑 `pcb drc` / `pcb check` / `pcb layout-lint`；汇报时分别给沙盘预测数和官方实测数

### Action 一览

| action | 必填参数 | 作用 |
|---|---|---|
| `describe` | — | 返回能力、输入格式、默认值和退出码 |
| `probe` | `dump` | 打印 dump 顶层键、器件与焊盘字段样例、outline 猜测 |
| `extract` | `dump` | raw dump 转 `comps.json`；`out` 默认 `pcb/sandbox/comps.json`；`profile` 默认 `profiles/easyeda.json` |
| `eval` | `comps` | 评估现状或候选（`place` 文件或对象）：crossings、ratsnest、bbox 重叠、最小间距、约束违规；可 `json` 另存、`png` 出图、`dist` 查焊盘中心距 |
| `compare` | `comps`, `place` | 基线（`comps` 当前摆放或 `base_place`）与候选并排对比；`png` 默认 `pcb/sandbox/compare.png`；返回 `left / right / delta` 并回传图片 |
| `check` | `comps` | 只判约束 LEGAL / ILLEGAL；`constraints` 可省略（自动读 `pcb/sandbox/constraints.json`） |
| `opt` | `comps` | 约束内局部退火（平移、同网对齐；默认保持当前角度，只有 `constraints.rotations` 显式列出的器件才会旋转）；`seed` 可选；`out` 默认 `pcb/sandbox/best.json` |
| `plan` | `comps`, `place` | 只读输出落位清单 `{des, pid, from, to}` |
| `verify` | `before`, `after`, `place` | 落位回读比对：锚点、角度或焊盘偏差超过 0.05 mil 即 mismatch |

调用约定：

- `place` 和 `base_place` 既可传 JSON 路径，也可直接传对象 `{"R2":[x,y,rot],...}`；对象只写要动的器件，其余保持原位。`place_data` 作为兼容别名保留。
- `eval` / `compare` / `check` / `opt` / `plan` 省略 `constraints` 时，会在工作区依次查找 `pcb/sandbox/constraints.json`、`sandbox/constraints.json`、`constraints.json` 并自动使用；`workspace` 传工程根、`pcb` 或 `pcb/sandbox` 都能命中。
- 返回体为 `{ok, action, exit_code, summary, data, next, ...}`。`next` 是当前动作之后的下一步提示。
- `ok=false` 且 `exit_code=1` 是业务结果：`eval` 约束不合法、`opt` 结果不合法或 `verify` 不一致，此时 `data` 仍完整；`compare` 出图失败不再吞掉指标，而是 `ok=true`、`png_ok=false`、`note` 说明原因。
- `exit_code=2` 时 `error={code, message, hint}` 说明参数或数据错误，如 `E_SCHEMA_PAD`、`E_ROUNDTRIP`、`E_PAD_NOT_FOUND`。

### 输出图片

- `eval` + `png`：单张现状或规划图（`figsize 17x13`，dpi 110），省略 `png` 不出图。
- `compare` + `png`：基线 vs 候选并排图（每侧 `12x11`，dpi 110），两侧共用同一坐标范围和比例尺；蓝线是每网络 MST 飞线，红叉是不同网络飞线的严格交叉点，浅蓝框是器件 bbox，灰块是焊盘，底部有图例，两侧标题各带 `crossings / ratsnest / legal`。
- 两张图优先用 matplotlib 的 `Agg` 后端绘制，缺失 matplotlib 时自动用 Pillow 回退绘制同一视觉语言，不是 EDA 截图；PNG 经 DSH 附件服务回传，两者都缺时返回指标和 `pngNote`。

### 指标口径

- **飞线**：每网络（除 `exclude_nets`）焊盘中心做 MST。
- **crossings**：不同网络的飞线严格相交（端点接触、共线不算）的数量。
- **ratsnest_mil**：飞线总长。
- **bbox_overlaps**：两器件焊盘并集外接框正面积相交的对数。
- **min_pad_gap_mil**：异器件焊盘多边形最小距离（500 mil 内粗筛）。
- **legal**：约束违规数为 0。
- **不是 DRC**：不计算铜皮、过孔、布线可通性和真实规则间距。结果与 easyeda-agent 官方 `layout-lint` 口径不同，不能互相替代；落位后必须跑官方检查。

---

## 四、dump 字段适配

不同 easyeda-agent 版本的 `pcb dump --json` 结构可能不同。`extract` 先匹配内置别名，再按 `profile` 映射字段（支持点路径和候选别名数组，改 JSON 不改代码）：

- 默认模板：`profiles/easyeda.json`
- 先 `action="probe"` 看真实字段，再按需修改 `profile` 里的 `components / des / x / y / rot / pads / num / net / px / py / w / h / shape / outline`
- 已在真实 easyeda-agent 数字秒表板 dump（42 器件 / 170 焊盘 / 57 网）验证：默认 `extract` 自动从 `outline.bbox` 或 `outline.points` 算板框，自动从焊盘 `shape` 取未旋转局部 `w/h`（`['RECT', w, h, ...]`），不再需要预处理脚本；缺 `shape` 时由 `wh_are_rotated_bbox: true` 对调 rot=90/270 的 AABB 宽高
- 抽完核对 `data.comps / pads / nets` 与 dump 一致；往返自检失败时先试 `rot_sign=-1`
- 详见 `skills/pcb-layout-sandbox/references/dump-adapter.md`

`examples/stopwatch_constraints.json` 和 `references/placement-playbook.md` 里的具体位号/坐标来自数字秒表板，换板时只复用方法，约束按新板重写（模板：`examples/constraints.template.json`）。

---

## 五、目录结构

```
dsh-pcb-layout-sandbox/
├── AGENTS.md                给 DSH / Agent 的安装与执行说明
├── index.js                 DSH 插件入口：注册 pcb_layout_sandbox 工具和技能 provider
├── cordis.patch.yml         DSH bundle 声明
├── package.json
├── lib/
│   ├── python.js            定位 Python 并调用随包引擎（stdout/stderr 落文件，Windows 结束进程树）
│   └── images.js            PNG 附件回传和 JSON 净化
├── pcb_sandbox/             几何引擎（纯标准库，可独立安装）
│   ├── geometry.py  model.py  evaluate.py  optimize.py  render.py  cli.py
├── profiles/easyeda.json    dump 字段映射模板（已在真实 easyeda-agent dump 上验证）
├── examples/
│   ├── constraints.template.json    通用约束模板
│   └── stopwatch_constraints.json   数字秒表板专用示例
├── skills/pcb-layout-sandbox/
│   ├── SKILL.md             流程、门禁和汇报要求
│   ├── agents/doubao.yaml
│   └── references/          constraints-and-metrics / placement-playbook / dump-adapter
├── tests/test_sandbox.py    引擎与适配单测（11 项）
├── test/selftest.mjs        mock DSH 契约自测（24 项）
├── pyproject.toml           可选：独立安装 pcb-sandbox CLI
└── .github/workflows/selftest.yml
```

独立 CLI 用法：

```bash
python -m pip install --user -e .
pcb-sandbox describe
```

`extract`、`opt` 不传 `--out` 时分别写入 `pcb/sandbox/comps.json`、`pcb/sandbox/best.json`；`compare` 不传 `--png` 时只返回指标。CLI 下 `--constraints` 仍需显式传入。

---

## 六、许可

MIT（见 `LICENSE`）。引擎只依赖 Python 标准库；可选渲染依赖 matplotlib（优先）或 Pillow（回退），均不随仓库分发。
