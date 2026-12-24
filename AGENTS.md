# AGENTS.md

本文件供读取本仓库的 Agent 使用。用户把仓库链接或目录交给你时，由你完成安装、自检和后续使用；不要把安装命令、自检命令和环境变量配置转述给用户让他执行。

## 1. 安装

1. 仓库不在本地时，克隆到 DSH 插件目录并保留永久的绝对路径，不要放临时目录：
   ```bash
   git clone https://github.com/ggyqjm/dsh-pcb-layout-sandbox.git
   ```
2. 二选一安装 bundle：
   - 调用 `plugin_manager`：`action: install_bundle`，`target: "<克隆目录绝对路径>"`；需要授权时按流程发起；
   - 或执行 `dsh plugin --profile desktop add "link:<克隆目录绝对路径>"`。
3. 重启或重载 DSH，确认插件列表里 `dsh-pcb-layout-sandbox` 为运行中，工具 `pcb_layout_sandbox` 已注册，随包技能 `pcb-layout-sandbox` 可见。

## 2. 自检

在克隆目录执行：

```bash
node test/selftest.mjs
python -m unittest discover -s tests -v
```

期望 `24/24 通过` 与 `Ran 11 tests ... OK`。任何一项失败都不要声称安装成功，先排查并修复。

Python 解释器查找顺序：`DSH_PCB_SANDBOX_PYTHON` → `DSH_MECH_PYTHON` → `DSH_VIZ_PYTHON` → DSH 自带运行时 → `py -3` / `python` / `python3`。PNG 渲染优先 matplotlib，缺失时自动用 Pillow（DSH 自带 Python 通常带 Pillow），两者都缺时 `eval` / `compare` 仍返回全部指标（`compare` 也返回左右摘要和 delta，只是 `png_ok=false`），不要因此阻塞流程。

## 3. 在真实 PCB 工程中的执行规则

涉及重排、摆件、修改器件坐标或角度时：

1. 先完整读取 `skills/pcb-layout-sandbox/SKILL.md` 及其按需引用的 references，按其中流程执行。
2. **先沙盘，后落位**：执行任何 `pcb modify` / `pcb clear` 前，必须已有往返自检通过的 `comps.json`、基线 `eval`、至少一个 `legal=true` 的候选 `eval` 和 `plan.json`。
3. 向用户汇报候选时，用 `action="compare"` 出「基线 vs 候选」并排图（`comps` + 候选 `place`，省略 `png` 时默认写 `pcb/sandbox/compare.png`），附 `left / right / delta` 指标；单张规划图用 `action="eval"` + `place` + `png`。只有 `png_ok=false` 时才说明未出图，只报数字。
4. **仿真阶段只读**：沙盘期间禁止 `pcb modify`、`pcb clear`、`pcb pour*`、`pcb route*`、`pcb auto-place`、`pcb place-constrained`、`pcb refine`、`pcb tidy`。
5. **真机 dump 先 probe 再 extract**：`profiles/easyeda.json` 已在真实 easyeda-agent 数字秒表板 dump（42 器件/170 焊盘/57 网）验证，自动支持 polygon/bbox 板框与 `shape` 局部宽高；字段对不上时仍按 `references/dump-adapter.md` 用 `probe` 输出写 profile JSON（必要时传 `rot_sign=-1`），不要改引擎代码硬编码字段。
6. **约束阈值从 easyeda-agent 规则或源码确认**，写进 `pcb/sandbox/constraints.json` 并记录来源；后续调用省略 `constraints` 时工具会在工作区依次查找 `pcb/sandbox/constraints.json`、`sandbox/constraints.json`、`constraints.json` 并自动使用。
7. **用户授权边界**：用户没有明确授权重排时，只做沙盘、对比表和 PNG，等用户确认；用户已明确要求重排时，可以连续完成沙盘、落位、重布和验收。
8. **禁止官方 autoroute**（用户当轮明确允许除外）；落位后的重布走 easyeda-agent 自带流程。
9. **落位后必须验收**：回读后 `action="verify"` 必须 `data.ok=true`（偏差超过 0.05 mil 即失败）；再跑官方 `pcb drc` / `pcb check` / `pcb layout-lint`。汇报时同时给沙盘预测和官方实测两套数字，不把沙盘数字写成官方结果。
10. **沙盘不是 DRC、不是布线器、不写工程**：不计算铜皮、过孔和可布通性，不能替代官方验收。

调用工具时可以利用以下默认行为：`extract` 省略 `out` 写 `pcb/sandbox/comps.json`；`opt` 省略 `out` 写 `pcb/sandbox/best.json`；`compare` 省略 `png` 写 `pcb/sandbox/compare.png`；`place` / `base_place` 可直接传对象，`place_data` 是兼容别名；每次返回的 `next` 给出下一步动作。

## 4. 常见故障处理

| 现象 | 处理 |
|---|---|
| 找不到 Python | 设置 `DSH_PCB_SANDBOX_PYTHON` 指向可用的 Python 3 |
| 不出 PNG | 优先 matplotlib，其次 Pillow；二者都没有时指标仍有效，需要图时用 `DSH_PCB_SANDBOX_PYTHON` 指向带依赖的解释器 |
| `probe` 找不到器件列表 / `extract` 缺字段 | 查看 `probe` 输出的 keys，按 `references/dump-adapter.md` 写 profile |
| `E_ROUNDTRIP` 往返自检失败 | 先试 `rot_sign=-1`；再检查焊盘坐标是相对还是绝对；w/h 需为局部未旋转尺寸 |
| `verify` 旋转不一致 | 换等价角度（`360−θ`、`θ+180`）重落；不要改 x/y 凑坐标 |
| `opt` 结果偏离预期 | 减小 `iters`、把关键器件写进 `fixed`、只在 `rotations` 里显式允许旋转，或退回手排 seed 只做局部微调 |

## 5. 边界

- 默认 easyeda dump profile 拟合 easyeda-agent 导出格式，已在数字秒表板 dump 上验证；首次接其他工具/版本仍需走 `probe → extract`，核对 `comps / pads / nets` 数量和 `rot_histogram`。
- 引擎负责评估和约束内局部搜索；`opt` 不识别真实器件体、禁布区、过孔拓扑和走线通道，初始排布仍需按 `references/placement-playbook.md` 的脚列对齐、固有置换、分块扫描和通道策略设计，关键器件先用 `fixed` 锁死。
- 未达到 `legal=true` 的方案不得落位，不得放宽规则凑过。
