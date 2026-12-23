# AGENTS.md — 给 DSH / 编码 Agent 的安装与执行说明

本文件是写给**读取本仓库的 Agent**的，不是写给用户的操作手册。
用户把仓库链接或目录交给你，即视为授权你自行完成安装、自检和后续使用；**不要把安装命令、自检命令、环境变量配置转述给用户让他手工执行**，你自己做。

## 1. 安装（自己完成）

1. 如果仓库还不在本地，先克隆到 DSH 的插件目录：
   ```bash
   git clone https://github.com/ggyqjm/dsh-pcb-layout-sandbox.git
   ```
   目录要有永久的绝对路径，不要放临时目录。
2. 二选一安装 bundle：
   - `plugin_manager` 调用 `action: install_bundle`, `target: "<克隆目录绝对路径>"`（需授权时按流程发起授权）；
   - 或执行 `dsh plugin --profile desktop add "link:<克隆目录绝对路径>"`。
3. 重启或重载 DSH 插件，确认插件列表中 `dsh-pcb-layout-sandbox` 为运行中，工具 `pcb_layout_sandbox` 已注册，随包技能 `pcb-layout-sandbox` 可见。

## 2. 自检（自己完成）

在克隆目录执行：

```bash
node test/selftest.mjs
python -m unittest discover -s tests -v
```

期望 `17/17 通过` 与 `Ran 6 tests ... OK`。任何一项失败都不要声称安装成功，先排查并修复。

Python 解释器定位顺序：`DSH_PCB_SANDBOX_PYTHON` → `DSH_MECH_PYTHON` → `DSH_VIZ_PYTHON` → DSH 自带运行时 → `py -3` / `python` / `python3`。运行环境缺 matplotlib 时 `eval` / `compare` 仍会返回全部指标（compare 仍返回左右摘要与 delta），只是不出 PNG；需要出图再配置带 matplotlib 的 Python，不要因此阻塞流程。

## 3. 在真实 PCB 工程中的执行规则

涉及重排、摆件、改器件坐标或角度时：

1. 先完整读取随包技能 `skills/pcb-layout-sandbox/SKILL.md` 及它按需引用的 references；按其中工作流执行。
2. **先沙盘、后落位**：写出任何 `pcb modify` / `pcb clear` 之前，必须已有往返自检通过的 `comps.json`、基线 `eval`、至少一个 `legal=true` 的候选 `eval`、`plan.json`。

   向用户汇报候选时，先 `action="compare"` 出「基线 vs 候选」并排对比图（`comps` + 候选 `place`/`place_data` + `png`，可给 `constraints`、`left_label`、`right_label`、`title`），并附 `left/right/delta` 指标；单张规划图用 `action="eval"` + `place` + `png`。两张图都靠运行环境带 matplotlib 才能出 PNG；缺 matplotlib 时明确说明未出图，只报数字。
3. **仿真阶段只读**：沙盘期间禁止 `pcb modify`、`pcb clear`、`pcb pour*`、`pcb route*`、`pcb auto-place`、`pcb place-constrained`、`pcb refine`、`pcb tidy`。
4. **真机 dump 先 probe 再 extract**：`profiles/easyeda.json` 只是通用模板；真实字段对不上时，按 `references/dump-adapter.md` 用 `probe` 输出写 profile JSON（可传 `rot_sign=-1`），**不要改引擎代码硬编码字段**。
5. **约束阈值从 easyeda-agent 规则/源码读**，不要拍脑袋；写进 `constraints.json` 并保留来源。
6. **用户授权边界**：用户没有明确授权重排时，只做沙盘、出对比表和 PNG，等用户拍板；已明确要求重排时，可连续完成沙盘→落位→重布→验收。
7. **禁止官方 autoroute**（用户当轮明确允许除外）；落位后重布走 easyeda-agent 自带流程。
8. **落位后必须验收**：回读后 `action="verify"` 必须 `data.ok=true`（>0.05 mil 即失败）；再跑官方 `pcb drc` / `pcb check` / `pcb layout-lint`。汇报同时给“沙盘预测”和“官方实测”两套数字，不把沙盘数字冒充官方结果。
9. **沙盘不是 DRC、不是布线器、不写工程**；不算铜、过孔、可布通性，不能替代官方验收。

## 4. 常见故障处理

| 现象 | 处理 |
|---|---|
| 找不到 Python | 设 `DSH_PCB_SANDBOX_PYTHON` 指向可用 Python 3 |
| 不出 PNG | 缺 matplotlib，指标仍有效；需要图时改用带 matplotlib 的解释器 |
| `probe` 找不到器件列表 / `extract` 缺字段 | 读 `probe` 输出的 keys，按 `references/dump-adapter.md` 写 profile |
| `E_ROUNDTRIP` 往返自检失败 | 先试 `rot_sign=-1`；再检查焊盘坐标是相对还是绝对、w/h 是否随旋转对调 |
| `verify` 旋转不一致 | 换等价角度（`360−θ`、`θ+180`）重落；不要改 x/y 凑坐标 |
| `opt` 跑飞或改动不合理 | 减 `iters`、锁 `rotations`、加 `fixed`，或退回手排 seed 只做局部微调 |

## 5. 边界与诚实性

- `0.2.0` 的默认 easyeda dump profile 尚未在真实秒表板 dump 上逐字段验证；首次接真实工程必须走 `probe → extract` 并核对 `comps / pads / nets` 数量与 `rot_histogram`。
- 不承诺“100% 复刻人工布局”：引擎负责评估与约束下局部搜索，好的初始排布仍要按 `references/placement-playbook.md` 的脚列对齐、固有置换、分块扫描、通道策略来设计。
- 未达 `legal=true` 的方案不得落位；不得放宽规则凑过。
