# 约束、指标与 opt

## constraints.json

```json
{
 "exclude_nets": ["GND", "VCC5"],
 "fixed": ["USB1", "H1", "LED1"],
 "board_margin": 10,
 "body_gap": 8,
 "rotations": {"U1": [0], "H2": [90], "USB1": [-90]},
 "rules": [
  {"type": "max_pad_dist", "a": "C5.1", "b": "U1.31", "max": 100, "label": "decap"},
  {"type": "align_x", "pads": ["R2.1", "RN1.2", "U1.39"], "tol": 1.0, "label": "P00 列对齐"},
  {"type": "min_pad_dist", "a": "C5.1", "b": "U1.31", "min": 10}
 ]
}
```

| 字段 | 含义 | 使用方 |
|---|---|---|
| `exclude_nets` | 飞线统计时排除的网络（默认 GND、VCC5；`[]` 表示全算） | eval / opt |
| `fixed` | 不允许移动的位号 | opt |
| `board_margin` | 器件焊盘并集 bbox 必须位于 outline 内缩该 mil 的范围内 | eval / opt |
| `body_gap` | 任意两器件 bbox 的间隙下限（bbox 由焊盘并集近似，不是真实器件体） | eval / opt |
| `rotations` | 某器件允许的角度（度，与 dump 一致）；**未列出的器件默认只保持当前角度**（不会自动四向旋转）；要允许旋转必须显式写 | opt |
| `rules[].type` | `max_pad_dist`（中心距 ≤ max）、`min_pad_dist`（焊盘边缘距 ≥ min）、`align_x` / `align_y`（pads 的 x 或 y 跨度 ≤ tol） | eval / opt 硬约束 |

说明：

- `a` / `b` / `pads` 使用 `位号.焊盘号`，按最后一个 `.` 切分；焊盘号可能是 `"1"` 或 `"A"`。
- 阈值从 easyeda-agent 的规则或源码确认，并记录来源。已确认例子（1.27.0 `pcb_check_dfm2.go`）：decap-too-far 阈值 `pcbDecapMaxMil=100` mil，只统计两脚、一脚 GND、一脚全局电源轨的电容（位号 `^C\d`），IC 只认 `^U\d`，计算焊盘中心距。旧版若只对“电容最近的 IC 脚”判定，约束要对着要保留的那只脚写；规则变化后重新核对。
- 工具调用时省略 `constraints`，会依次在工作区查找 `pcb/sandbox/constraints.json`、`sandbox/constraints.json`、`constraints.json` 并自动使用；`workspace` 可传工程根、`pcb` 或 `pcb/sandbox`；其他路径显式传入。

## 指标口径

报告里需要注明口径。

- **飞线**：每网络（除 exclude）焊盘中心做 MST（Prim，从第一焊盘开始）。
- **crossings**：来自不同网络的飞线对中，两线段严格相交（端点接触和共线不算）的个数。
- **ratsnest_mil**：飞线总长。
- **bbox_overlaps**：两器件 bbox 正面积相交的对数。
- **min_pad_gap_mil**：异器件焊盘多边形的最小距离（只在 500 mil 内粗筛）。
- **legal**：约束违规条数为 0。
- **官方 `layout-lint` 的 `crossingCount` / `ratsnestLenMil` 与此口径不同**（是否包含电源网、MST 规则、边界判定不同），数字不会相等；两者都写进报告。

## opt 目标与用法

`score = ratsnest_mil + cross_weight × crossings + 1e6 × 违规条数`（`cross_weight` 默认 200）

- 动作：平移（`grid` 的 1/2/4/8 倍随机步长）、同网对齐（把某焊盘与同网另一焊盘的 x 或 y 对齐）；仅当 `rotations` 显式列出允许角度时才旋转，默认所有器件保持当前角度。
- 退火：`T0=3000`、`T1=5`、`iters=8000`、`time_limit=180`、`seed_rng=1`；换 `seed_rng` 可重复运行比较结果。
- **它是局部细化**：它不知道真实器件体、晶振禁布区、过孔拓扑或走线通道。裸跑且 `fixed` 为空时会在 `warnings` 里提示；落板前必须把主干芯片、晶振、接插件等关键器件写进 `fixed`，只在 `rotations` 里显式允许必须旋转的器件。应先按脚列对齐原则手排 `seed.json`，再用 `action="opt", seed="..."` 微调；运行后检查 `data.changed` 是否合理，不合适就减小 `iters` 或增加 `fixed`。
- 基线本身有违规（例如 bbox 重叠）时，1e6 惩罚会先修违规；达到 legal 后继续优化指标。
- 输出 `out` 指定的 `best.json`（全器件 `[x,y,rot]`），省略时默认 `pcb/sandbox/best.json`；返回体 `data` 包含 `start / best / changed_count / changed / movables / warnings`。

## 工具返回约定

- 返回体：`{ok, action, exit_code, summary, data, next, ...}`。`next` 是下一步动作提示。
- `ok=false` 且 `exit_code=1` 是业务结果：约束不合法、`opt` 未得到合法解或 `verify` 不一致；此时 `data` 仍有效。
- `compare` 只要指标计算完成就 `ok=true`、`exit_code=0`；指定了 `png` 但 matplotlib/Pillow 都不可用时，`png_ok=false`、`png=null`、`note` 说明原因，左右指标与 `delta` 仍完整。
- `exit_code=2` 时 `error={code, message, hint}` 表示参数或数据错误。
- `eval` 的完整 JSON 在 `data`；可以用 `json` 参数另存文件。指定 `png` 时优先 matplotlib，缺失 matplotlib 自动用 Pillow 回退，否则由 `pngNote` 说明。
- `compare` 的 `data = {ok, png, png_ok, left, right, delta}`：`left` 是基线（现状或 `base_place`），`right` 是候选 `place`；`delta.crossings` / `delta.ratsnest_mil` 是“候选 − 基线”。指定 `png` 时回传并排图（共用坐标范围和比例尺，图例包含器件 bbox、焊盘、MST 飞线、红叉交叉）；`png` 省略时默认写 `pcb/sandbox/compare.png`。CLI 直接调用且不传 `--png` 时只返回指标。
- `action="describe"` 返回机器可读的能力清单、输入格式和默认值。
