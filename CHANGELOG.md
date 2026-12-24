# 更新日志

## 0.4.0（2026-12-24）

- 修复真实 easyeda-agent dump 的旋转焊盘尺寸：优先从焊盘 `shape`（`["RECT", 局部宽, 局部高, ...]`）读取未旋转 `w/h`；没有 `shape` 时默认 `wh_are_rotated_bbox=true` 对调 `rot=90/270` 的 AABB 宽高；`extract` 增加 `pad_size_source` 统计。
- 修复板框识别：`outline` 支持 `{"bbox": {...}}`、`{"points": [[x,y],...]}` polygon、点字典和四数 bbox；`--outline` 以负号开头（如 `-5,-5,...`）不再被 argparse 当选项，tool 与 CLI 都可用。
- 约束自动查找扩展到 `pcb/sandbox/constraints.json`、`sandbox/constraints.json`、`constraints.json`，`workspace` 传工程根、`pcb` 或 `pcb/sandbox` 都能命中，`opt` 不再被迫手传约束路径。
- PNG 渲染在 matplotlib 缺失时自动用 Pillow 回退（DSH 自带 Python 带 Pillow）；`compare` 出图失败改为 `ok=true`、`png_ok=false`、`note` 说明，不再把两侧指标判成失败。
- `opt` 默认只保持各器件当前角度，只有 `constraints.rotations` 显式列出才旋转；`fixed` 为空时在 `data.warnings` 提醒不要裸跑落板。
- 新增通用约束模板 `examples/constraints.template.json`，并明确 `stopwatch_constraints.json` 和排布手册里的具体位号/坐标只属于秒表板。
- 新增真实 dump 适配测试：Python 11 项、DSH mock 契约 24 项。

## 0.3.0（2026-12-24）

- 减少工具调用参数：`extract` 省略 `out` 默认写 `pcb/sandbox/comps.json`；`opt` 省略 `out` 默认写 `pcb/sandbox/best.json`；`compare` 省略 `png` 默认写 `pcb/sandbox/compare.png`；`eval / compare / check / opt / plan` 省略 `constraints` 且工作区存在 `pcb/sandbox/constraints.json` 时自动读取。
- `place` 与 `base_place` 同时支持文件路径和对象，保留 `place_data` 作为兼容别名；对象会写成临时文件并在执行后清理。
- 工具返回体增加 `next` 字段，按 action 给出下一步提示；错误提示改为直接说明缺少的参数。
- CLI：`extract --out` 和 `opt --out` 提供默认路径；`compare --png` 改为可选，不传时只返回两侧指标和 delta。
- 重写 README、AGENTS、SKILL 和 references，去掉口号式措辞，保留流程与验收规则。
- 测试更新为 Python 7 项、DSH mock 契约 20 项。


## 0.2.0（2026-12-24）

- 新增 `compare` action：基线（`comps` 当前摆放或 `base_place`）与候选 `place`/`place_data` 并排渲染对比 PNG，两侧共用同一坐标范围与比例尺；输出 `left / right / delta`，PNG 经 DSH 附件服务回传；缺 matplotlib 时仍返回两侧指标并提示未出图。
- 渲染统一视觉语言并加图例：黑框板框、浅蓝器件 bbox、灰焊盘、蓝 MST 飞线、红叉交叉点；`eval` 单张图与 `compare` 对比图共用同一绘制函数。
- 测试更新为 Python 6 项、DSH mock 契约自测 17 项。

## 0.1.0（2026-12-24）

- 首次以 DSH 插件形态发布：`dsh-pcb-layout-sandbox`。
- 新增 DSH 工具 `pcb_layout_sandbox`（单工具 8 个 action：`describe / probe / extract / eval / check / opt / plan / verify`），随包 Python 引擎无需 `pip install`；`eval` 带 `png` 时经 DSH 附件服务回传图片，缺 matplotlib 时降级为 `pngNote`。
- 新增随包技能 `pcb-layout-sandbox`：先沙盘后落位的执行规则、工作流、约束和排布参考。
- 修复引擎 profile 的 `outline` 支持字符串或候选别名数组（此前 `profiles/easyeda.json` 里 `outline` 为数组时 `extract` 会 `AttributeError`）。
- 新增 `test/selftest.mjs`（15 项 mock DSH 契约自测）与 5 项 Python 引擎单测；GitHub Actions 跑两套测试。
