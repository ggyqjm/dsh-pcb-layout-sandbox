---
name: pcb-layout-sandbox
display_name: "PCB布局沙盘"
description: "在用 easyeda-agent 等 EDA 插件改 PCB 器件布局（重排/摆件/调位置/换角度）之前，先用随包工具 pcb_layout_sandbox 做只读几何推演与约束求解，选出合法且更优的排布再落位。触发：PCB 布局、重排元件、摆放器件、调整器件坐标/角度、飞线交叉多、ratsnest 过长、器件重叠、去耦电容太远、'先模拟再动'、'先算最优解'。不触发：只画原理图、只查概念。"
---

# PCB 布局沙盘（DSH 技能层）

**做法**：重代码已经随插件打包成 DSH 工具 **`pcb_layout_sandbox`**（纯 Python 标准库，不需要 `pip install`，也不需要手写几何代码）。本 skill 只放**流程、门禁、约束写法、排布套路**。

**它不是 DRC、不是布线器、不写工程**：只读 `pcb dump` 抽出的 JSON；落位后必须用 easyeda-agent 官方 `pcb drc` / `pcb check` / `pcb layout-lint` 实测。

## 0. 工具自检（一次）

先调用 `pcb_layout_sandbox(action="describe")` 看能力清单。所有动作都走同一个工具：

| action | 必填参数 | 可选参数 | 作用 |
|---|---|---|---|
| `describe` | — | — | 机器可读的能力/输入格式清单 |
| `probe` | `dump` | `workspace` | 打印 dump 结构（顶层键/器件字段/焊盘字段/outline 猜测） |
| `extract` | `dump`, `out` | `profile`, `outline`, `rot_sign` | raw dump → `comps.json`，自动往返自检 |
| `eval` | `comps` | `place`/`place_data`, `constraints`, `exclude`, `dist`, `json`, `png`, `title` | 算交叉/线长/重叠/最小间距/约束；可存 JSON、出单张 PNG（现状/规划图） |
| `compare` | `comps`, `place`/`place_data`, `png` | `base_place`, `constraints`, `exclude`, `json`, `title`, `left_label`, `right_label` | 基线（现状或 base_place）vs 候选并排对比 PNG（同一坐标范围/比例尺）并返回 left/right/delta |
| `check` | `comps`, `constraints` | `place`/`place_data` | 只判约束合法：LEGAL / ILLEGAL |
| `opt` | `comps`, `constraints`, `out` | `seed`, `iters`, `time_limit`, `seed_rng`, `grid`, `cross_weight`, `T0`, `T1` | 约束下局部退火细化，产出全器件 `best.json` |
| `plan` | `comps`, `place`/`place_data` | `constraints`, `out` | 输出落位清单（des/pid/from/to），只读 |
| `verify` | `before`, `after`, `place`/`place_data` | — | 比对落位前后 comps 与期望 place（>0.05 mil 报错） |

- 相对路径以 `workspace`（缺省会话工作目录）为基准；输出文件的父目录会自动创建。
- 返回体固定有 `ok / action / exit_code / summary / data`；领域不合法（eval illegal、verify 不一致）时 `ok=false` 但 `data` 仍完整，看 `summary` 即可读摘要。
- `eval` / `compare` 给了 `png` 且运行环境带 matplotlib 时，会把图片作为附件回传并给 `png` 路径；缺 matplotlib 时指标照常返回，`pngNote` 说明未出图。
- 工具报错时看 `error.code/message/hint`（`E_ARGS` 缺参、`E_SCHEMA_*`/`E_ROUNDTRIP` 抽取字段问题、`E_PYTHON` 找不到解释器等）。

## 1. 铁律

1. **先沙盘、后落位**：涉及改器件位置/角度（重排、微调、换向）时，写出任何 `pcb modify` / `pcb clear` 之前，必须已存在：`comps.json`（往返自检通过）、基线 `eval`、至少一个 `legal=true` 的候选 `eval`、`plan.json`。
2. **仿真阶段只读**：沙盘期间禁止 `pcb modify`、`pcb clear`、`pcb pour*`、`pcb route*`、`pcb auto-place`、`pcb place-constrained`、`pcb refine`、`pcb tidy`。
3. **用户没说可以重排时**：只做沙盘+汇报，等拍板再落位；用户已明确要求重排/挪器件时，可连续做完沙盘→落位→重布→验收。
4. **禁止官方 autoroute**（用户本轮明确允许除外）；落位后重布用 easyeda-agent 自带流程。
5. **所有数字工具实算**；沙盘预测数不许写成官方 lint 结果。约束 `legal=false` 的方案不许落位，不许放宽规则凑过。
6. 调用 easyeda-agent 的 EDA 命令前，**先读它的 pcb 文档确认当前版本的命令名与参数**（沙盘不替你调 EDA）。

## 2. 工作流（在工程下建 `pcb/sandbox/` 放所有输出）

| 步 | 动作 | 调用 |
|---|---|---|
| 0 | `doc reload` 后取只读基线；记 tracks/vias/pours 数 | easyeda-agent `pcb dump --json --include-copper` → `pcb/sandbox/dump_base.json` |
| 1 | 看 dump 结构、抽 `comps.json`（字段对不上→改 profile，见 `references/dump-adapter.md`） | `pcb_layout_sandbox(action="probe", dump="pcb/sandbox/dump_base.json")`；`action="extract", dump=..., out="pcb/sandbox/comps.json"`（可加 `profile`/`outline`/`rot_sign`） |
| 2 | 写约束 `constraints.json`（见 `references/constraints-and-metrics.md`） | 阈值必须读 easyeda-agent 规则源码/文档，例：decap ≤100 mil；模板见 `examples/stopwatch_constraints.json` |
| 3 | 基线评估 + 诊断 | `action="eval", comps="pcb/sandbox/comps.json", constraints="pcb/sandbox/constraints.json", json="pcb/sandbox/base.json", png="pcb/sandbox/base.png"` |
| 4 | 出候选 `place.json`（手排；按 `references/placement-playbook.md`）；可 `opt` 细化 | `action="opt", comps=..., seed="pcb/sandbox/seed.json", constraints=..., out="pcb/sandbox/best.json"` |
| 5 | 候选对比：只选 `legal=true` 且交叉明显降、ratsnest 不升、无重叠；给用户看基线 vs 候选并排图 | `action="eval", comps=..., place="pcb/sandbox/cand_x.json", constraints=..., json="pcb/sandbox/cand_x.json.result", png="pcb/sandbox/cand_x.png"`；`action="compare", comps="pcb/sandbox/comps.json", place="pcb/sandbox/cand_x.json", constraints="pcb/sandbox/constraints.json", png="pcb/sandbox/cand_vs_base.png", left_label="CURRENT", right_label="CANDIDATE"` |
| 6 | 生成落位计划 | `action="plan", comps=..., place="pcb/sandbox/best.json", constraints=..., out="pcb/sandbox/plan.json"` |
| 7 | 落位（唯一写工程的一步）：按 plan 逐件 `pcb modify`；`save → doc reload → dump → extract` 回读 | `action="extract", dump="pcb/sandbox/dump_after.json", out="pcb/sandbox/comps_after.json"`；`action="verify", before="pcb/sandbox/comps.json", after="pcb/sandbox/comps_after.json", place="pcb/sandbox/best.json"` 必须 `data.ok=true` |
| 8 | 重布线/铺铜/官方验收/汇报 | easyeda-agent 流程；报告同时给"沙盘预测 vs 官方实测" |

**`place_data` 免落盘**：候选摆放可直接写成 `place_data={"R2":[725,1490,90], ...}`（只写要动的器件，其余保持原位；键是位号，值是 `[x,y,rot]`）。做正式对比时仍建议保存成 `place_*.json` 留证。

**回读验证失败时**：若只是旋转方向相反（例：期望 90 实际 270 或 −90），换等价角度（`360−θ`、`θ+180`）重落再 `verify`；**不要改 x/y 凑坐标**。

**用户授权**：Step 6 前如果用户没授权"可重排"，把对比表+PNG 给用户看、等确认；已授权直接往下。

## 3. 参考文件（按需读）

- 约束 JSON 字段、指标口径、opt 目标函数、规则阈值来源 → `references/constraints-and-metrics.md`
- 怎么想出好排法（对齐脚列 / 固有置换 / 分块扫描 / 通道策略）→ `references/placement-playbook.md`
- dump 字段对不上怎么用 profile 适配 → `references/dump-adapter.md`
- 示例约束（数字秒表板）→ 插件根目录 `examples/stopwatch_constraints.json`
- 插件根目录 `profiles/easyeda.json` 是默认字段映射模板。

## 4. 汇报模板

1. 沙盘指标对比表：基线 vs 各候选（legal、crossings、ratsnest mil、bbox overlaps、min gap、约束违规）；附 `compare` 产出的并排对比 PNG（现版 vs 规划）与单张规划 PNG
2. 选定方案 + `plan.json` 改动件数
3. 落位后：`verify` 结果（`ok`、`max_pad_err_mil`、`pads_checked`）
4. 官方实测：`pcb drc`、`pcb check` 计数、`pcb layout-lint`（与沙盘口径不同，两个都给）
5. 残留问题及原因；未做到项写"无"或具体项
