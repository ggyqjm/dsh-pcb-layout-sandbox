# 更新日志

## 0.2.0（2026-12-24）

- 新增 `compare` action：基线（`comps` 当前摆放或 `base_place`）与候选 `place`/`place_data` 并排渲染对比 PNG，两侧共用同一坐标范围与比例尺；输出 `left / right / delta`，PNG 经 DSH 附件服务回传；缺 matplotlib 时仍返回两侧指标并提示未出图。
- 渲染统一视觉语言并加图例：黑框板框、浅蓝器件 bbox、灰焊盘、蓝 MST 飞线、红叉交叉点；`eval` 单张图与 `compare` 对比图共用同一绘制函数。
- 测试更新为 Python 6 项、DSH mock 契测 17 项。

## 0.1.0（2026-12-24）

- 首次以 DSH 插件形态发布：`dsh-pcb-layout-sandbox`。
- 新增 DSH 工具 `pcb_layout_sandbox`（单工具 8 个 action：`describe / probe / extract / eval / check / opt / plan / verify`），随包 Python 引擎无需 `pip install`；`eval` 带 `png` 时经 DSH 附件服务回传图片，缺 matplotlib 时降级为 `pngNote`。
- 新增随包技能 `pcb-layout-sandbox`：先沙盘后落位铁律、工作流门禁、约束/排布/适配参考。
- 修复引擎 profile 的 `outline` 支持字符串或候选别名数组（此前 `profiles/easyeda.json` 里 `outline` 为数组时 `extract` 会 `AttributeError`）。
- 新增 `test/selftest.mjs`（15 项 mock DSH 契约自测）与 5 项 Python 引擎单测；GitHub Actions 跑两套测试。
