# 更新日志

## 0.1.0（2026-12-24）

- 首次以 DSH 插件形态发布：`dsh-pcb-layout-sandbox`。
- 新增 DSH 工具 `pcb_layout_sandbox`（单工具 8 个 action：`describe / probe / extract / eval / check / opt / plan / verify`），随包 Python 引擎无需 `pip install`；`eval` 带 `png` 时经 DSH 附件服务回传图片，缺 matplotlib 时降级为 `pngNote`。
- 新增随包技能 `pcb-layout-sandbox`：先沙盘后落位铁律、工作流门禁、约束/排布/适配参考。
- 修复引擎 profile 的 `outline` 支持字符串或候选别名数组（此前 `profiles/easyeda.json` 里 `outline` 为数组时 `extract` 会 `AttributeError`）。
- 新增 `test/selftest.mjs`（15 项 mock DSH 契约自测）与 5 项 Python 引擎单测；GitHub Actions 跑两套测试。
