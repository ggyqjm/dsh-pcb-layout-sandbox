---
name: pcb-layout-sandbox
display_name: "PCB 布局沙盘"
description: "修改 PCB 器件位置或角度前，用 pcb_layout_sandbox 离线评估候选布局：飞线交叉、线长、器件重叠、间距和约束。适用于布局重排、摆件、调整坐标或角度、去耦电容定位和改动前对比。"
---

# PCB 布局沙盘

几何计算和约束求解已封装在工具 `pcb_layout_sandbox` 中（纯 Python 标准库，不需要 `pip install`）。本技能说明调用流程、约束写法、排布方法和验收要求。

沙盘只读，不是 DRC，也不是布线器。落位后必须用 easyeda-agent 的 `pcb drc` / `pcb check` / `pcb layout-lint` 实测。

## 0. 调用约定

首次使用先调用 `pcb_layout_sandbox(action="describe")` 看能力清单。

| action | 必填参数 | 可选参数 | 作用 |
|---|---|---|---|
| `describe` | — | — | 能力、输入格式、默认值和退出码 |
| `probe` | `dump` | `workspace` | 查看 dump 顶层键、器件和焊盘字段样例、outline 猜测 |
| `extract` | `dump` | `out`, `profile`, `outline`, `rot_sign` | raw dump 转 `comps.json`，自动往返自检；`out` 默认 `pcb/sandbox/comps.json` |
| `eval` | `comps` | `place`, `constraints`, `exclude`, `dist`, `json`, `png`, `title` | 计算交叉、线长、重叠、最小间距和约束；可存 JSON、出单张图 |
| `compare` | `comps`, `place` | `base_place`, `constraints`, `exclude`, `json`, `png`, `title`, `left_label`, `right_label` | 基线（现状或 `base_place`）与候选并排对比并返回 `left / right / delta`；`png` 默认 `pcb/sandbox/compare.png`；出图失败只把 `png_ok` 置 false，不丢指标 |
| `check` | `comps` | `constraints`, `place` | 只判约束合法：LEGAL / ILLEGAL |
| `opt` | `comps` | `constraints`, `out`, `seed`, `iters`, `time_limit`, `seed_rng`, `grid`, `cross_weight`, `T0`, `T1` | 约束内局部退火细化（平移/同网对齐；默认保持当前角度，只有 `constraints.rotations` 显式列出才会旋转）；`out` 默认 `pcb/sandbox/best.json` |
| `plan` | `comps`, `place` | `constraints`, `out` | 输出落位清单 `{des, pid, from, to}`，只读 |
| `verify` | `before`, `after`, `place` | — | 比对落位前后 comps 与期望摆放；偏差超过 0.05 mil 即失败 |

调用说明：

- 相对路径以 `workspace`（缺省会话工作目录）为基准；输出文件的父目录自动创建。
- `place` 和 `base_place` 可传 JSON 路径或直接传对象 `{"R2":[x,y,rot],...}`，`place_data` 是兼容别名。只写要动的器件，其余保持原位。
- `eval` / `compare` / `check` / `opt` / `plan` 省略 `constraints` 时，会依次在工作区查找 `pcb/sandbox/constraints.json`、`sandbox/constraints.json`、`constraints.json` 并自动使用；`workspace` 传工程根、`pcb` 或 `pcb/sandbox` 都能命中。
- 返回体固定包含 `ok / action / exit_code / summary / data / next`。`next` 是当前动作的下一步提示。
- 业务不合法（`eval` 约束不合法、`opt` 未得到合法解、`verify` 不一致）时 `ok=false`、`exit_code=1`，但 `data` 仍完整。`compare` 指标完成即 `ok=true`；出图失败只标记 `png_ok=false` 并在 `note` 说明。
- `eval` / `compare` 指定 `png` 时优先用 matplotlib，缺失 matplotlib 自动用 Pillow 回退出图；两者都没有时指标照常返回，由 `pngNote` 说明未出图。
- 参数错误看 `error.code / message / hint`：`E_ARGS` 是缺参，`E_SCHEMA_*` / `E_ROUNDTRIP` 是抽取字段问题，`E_PYTHON` 是找不到解释器。

## 1. 执行规则

1. **先沙盘，后落位**：涉及修改器件位置或角度时，执行任何 `pcb modify` / `pcb clear` 前，必须已有往返自检通过的 `comps.json`、基线 `eval`、至少一个 `legal=true` 的候选 `eval` 和 `plan.json`。
2. **仿真阶段只读**：沙盘期间禁止 `pcb modify`、`pcb clear`、`pcb pour*`、`pcb route*`、`pcb auto-place`、`pcb place-constrained`、`pcb refine`、`pcb tidy`。
3. **用户授权**：用户没有明确同意重排时，只做沙盘和汇报，等确认后再落位；用户已明确要求重排时，可以连续完成沙盘、落位、重布和验收。
4. **禁止官方 autoroute**（用户当轮明确允许除外）；落位后的重布走 easyeda-agent 自带流程。
5. **所有数字由工具计算**；沙盘预测数不能写成官方 lint 结果。`legal=false` 的方案不得落位，也不得放宽规则凑过。
6. 调用 easyeda-agent 前先读它当前版本的 pcb 文档，确认命令名和参数。

## 2. 工作流

在工程下建 `pcb/sandbox/` 存放输出。

| 步 | 动作 | 调用 |
|---|---|---|
| 0 | `doc reload` 后取只读基线，记录 tracks / vias / pours 数量 | easyeda-agent `pcb dump --json --include-copper` → `pcb/sandbox/dump_base.json` |
| 1 | 查看 dump 结构并抽取 `comps.json`；默认 easyeda profile 已能从 `outline.bbox/points` 和焊盘 `shape` 自动适配，字段对不上时再改 profile，见 `references/dump-adapter.md` | `action="probe", dump="pcb/sandbox/dump_base.json"`；`action="extract", dump=...` |
| 2 | 写 `pcb/sandbox/constraints.json`，见 `references/constraints-and-metrics.md` | 阈值从 easyeda-agent 规则或源码确认，例如 decap ≤ 100 mil；模板见 `examples/constraints.template.json`，秒表板示例见 `examples/stopwatch_constraints.json` |
| 3 | 评估基线 | `action="eval", comps="pcb/sandbox/comps.json", json="pcb/sandbox/base.json", png="pcb/sandbox/base.png"` |
| 4 | 生成候选摆放 `place.json`，按 `references/placement-playbook.md` 手排；需要细化时用 `opt` | `action="opt", comps=..., seed="pcb/sandbox/seed.json"` |
| 5 | 比较候选，只选 `legal=true`、交叉明显下降、ratsnest 不升、无重叠的方案；给用户看并排图 | `action="eval", comps=..., place="pcb/sandbox/cand_x.json", json="pcb/sandbox/cand_x_result.json", png="pcb/sandbox/cand_x.png"`；`action="compare", comps="pcb/sandbox/comps.json", place="pcb/sandbox/cand_x.json", left_label="CURRENT", right_label="CANDIDATE"` |
| 6 | 生成落位计划 | `action="plan", comps=..., place="pcb/sandbox/best.json", out="pcb/sandbox/plan.json"` |
| 7 | 落位并回读：按 plan 逐件 `pcb modify`，`save → doc reload → dump → extract`，然后核对 | `action="extract", dump="pcb/sandbox/dump_after.json", out="pcb/sandbox/comps_after.json"`；`action="verify", before="pcb/sandbox/comps.json", after="pcb/sandbox/comps_after.json", place="pcb/sandbox/best.json"` 必须 `data.ok=true` |
| 8 | 重布线、铺铜、官方验收和汇报 | 走 easyeda-agent 流程；汇报同时给沙盘预测和官方实测两套数字 |

补充说明：

- 候选摆放可以直接用 `place` 传对象，只写要动的器件，值为 `[x, y, rot]`。正式对比建议保存为 `place_*.json` 留档。
- 回读验证发现旋转方向相反时（例如期望 90，实际 270 或 -90），换成等价角度（`360−θ`、`θ+180`）重新落位再验证；不要修改 x/y 凑坐标。
- 第 6 步前如果用户没有授权重排，把对比表和 PNG 交给用户确认；已授权则继续。

## 3. 参考文件

- 约束字段、指标口径、opt 目标函数和阈值来源：`references/constraints-and-metrics.md`
- 候选排布方法（脚列对齐、固有置换、分块扫描、通道策略）：`references/placement-playbook.md`
- dump 字段适配：`references/dump-adapter.md`
- 通用约束模板：`examples/constraints.template.json`
- 秒表板专用示例（位号/坐标只适用于该板）：`examples/stopwatch_constraints.json`
- 默认字段映射模板：`profiles/easyeda.json`

## 4. 汇报内容

1. 沙盘指标对比表：基线 vs 各候选（legal、crossings、ratsnest mil、bbox overlaps、min gap、约束违规）；附 `compare` 的并排对比图和单张规划图。
2. 选定方案和 `plan.json` 的改动件数。
3. 落位后的 `verify` 结果（`ok`、`max_pad_err_mil`、`pads_checked`）。
4. 官方实测：`pcb drc`、`pcb check` 计数、`pcb layout-lint`；与沙盘口径不同，两个都给。
5. 残留问题及原因；未做到项写“无”或具体项。
