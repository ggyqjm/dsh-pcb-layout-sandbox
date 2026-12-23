# 约束、指标与 opt 说明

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
| `exclude_nets` | 飞线统计时排除的网络（默认 GND、VCC5；`[]` 全算） | eval / opt |
| `fixed` | 不许动的位号 | opt |
| `board_margin` | 器件焊盘并集 bbox 必须在 outline 内缩该 mil 内 | eval / opt |
| `body_gap` | 任意两器件 bbox 间隙下限（bbox 是焊盘并集近似，不是真空体） | eval / opt |
| `rotations` | 某器件允许角度（度，同 dump；默认四向 [0,90,180,270]） | opt |
| `rules[].type` | `max_pad_dist`（中心距 ≤ max）/ `min_pad_dist`（焊盘边缘距 ≥ min）/ `align_x` `align_y`（pads 的 x/y 跨度 ≤ tol） | eval / opt 硬约束 |

- `a`/`b`、`pads` 写法：`位号.焊盘号`，按最后一个 `.` 切；焊盘号可能是 `"1"` 或 `"A"`。
- **阈值从 easyeda-agent 的规则/源码读**，别拍脑袋。已确认例子（1.27.0 `pcb_check_dfm2.go`）：decap-too-far 阈值 `pcbDecapMaxMil=100` mil，只统计两脚、一脚 GND、一脚全局电源轨的电容（位号 `^C\d`），IC 只认 `^U\d`，算焊盘中心距。旧版若只对"电容最近的 IC 脚"判定，约束要对着你要保的那只脚写；规则变了重新核对。

## 指标口径（报告里注明）

- **飞线**：每网络（除 exclude）焊盘中心做 MST（Prim，起于第一焊盘）。
- **crossings**：来自**不同网络**的飞线对、两线段**严格相交**（端点接触/共线不算）的个数。
- **ratsnest_mil**：飞线总长。
- **bbox_overlaps**：两器件 bbox 正面积相交的对。
- **min_pad_gap_mil**：异器件焊盘多边形最小距离（只粗筛 500 mil 内）。
- **legal**：约束违规条数为 0。
- **官方 layout-lint 的 crossingCount/ratsnestLenMil 与此口径不同**（含不含电源网、MST 规则、边界判定），数字不会相等；两者都写进报告。

## opt 目标与用法

`score = ratsnest_mil + cross_weight × crossings + 1e6 × 违规条数`（`opt` 的 `cross_weight`，默认 200）

- 动作：平移（`grid` 的 1/2/4/8 倍随机步长）、旋转（`rotations` 允许值）、同网对齐（把某焊盘与同网另一焊盘 x 或 y 对齐）。
- 退火：`T0=3000`, `T1=5`, `iters=8000`, `time_limit=180`, `seed_rng=1`；换 `seed_rng` 可重复跑几次比谁好。
- **它是局部细化**：直接对现状跑可能把整板挪成奇怪的"最优"。应先由 DSH 按脚列对齐原则手排 `seed.json`，再 `action="opt", seed="..."` 微调；跑完检查 `data.changed` 是否合理，不合适就减 `iters`/锁 `rotations` 只允许平移/加 `fixed`。
- 基线本身违规（有 bbox 重叠等）时，1e6 惩罚会先修违规；修完 legal 后继续优化指标。
- 输出 `out` 指定的 `best.json`（全器件 `[x,y,rot]`）与返回体 `data`（start/best/changed_count/changed）。

## 工具返回约定（DSH）

- 返回体：`{ok, action, exit_code, summary, data, ...}`；`ok=false` 且 `exit_code=1` 是领域结果（约束不合法 / verify 不一致）或 compare 未出图，`data` 仍有效；`exit_code=2` 时 `error={code,message,hint}` 是参数/数据错误。
- `eval` 的 stdout 全量 JSON 在 `data`；也可以给 `json` 参数另存文件；给 `png` 时 Environment 有 matplotlib 就回传单张图附件，否则 `pngNote` 说明。
- `compare` 的 `data = {ok, png, left, right, delta}`：`left` 是基线（现状或 `base_place`）、`right` 是候选 `place`；`delta.crossings / delta.ratsnest_mil` 为「候选 − 基线」；`png` 给了且环境有 matplotlib 就回传并排对比图附件（两子图共用同一坐标范围与比例尺，图例：器件 bbox/焊盘/MST 飞线/红叉交叉）。
- `action="describe"` 给出机器可读的能力清单与输入格式。
