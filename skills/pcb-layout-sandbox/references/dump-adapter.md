# dump 字段适配（profile）

`pcb_layout_sandbox` 的 `extract` 动作内置常见别名；真实 dump 字段不同时，**不要改代码**，写一个 profile JSON 用 `profile` 参数传即可。

## 1. 先看结构

```
pcb_layout_sandbox(action="probe", dump="pcb/sandbox/dump_base.json")
```
输出（JSON）：顶层键、器件数、第一器件的字段样例、list 字段（pads）的条目字段样例、outline 猜测。
没找到器件列表时，读 `data.top_level_keys`，或按 `references/placement-playbook.md` 用一段 Python 打印真实字段。

## 2. profile 键（照 `profiles/easyeda.json` 改；每个值可以是字段名或候选名数组）

| 键 | 含义 | 内置别名（无 profile 时的 fallback） |
|---|---|---|
| `components` | 器件列表路径（点路径，如 `board.components`） | 递归找 `components/devices/parts/comps/footprints` |
| `des` `x` `y` `rot` `pads` `pid` | 器件字段 | `designator…` / `x,px,posX…` / `rotation,rot,angle…` / `pads,pinList…` / `primitiveId,pid,id,uuid` |
| `num` `net` `px` `py` `w` `h` | 焊盘字段（px/py 是**绝对**中心坐标；w/h 是**局部 rot=0 系**的宽高） | `num,number,padNumber…` / `net,netName…` / `x,px,absX,cx…` / `w,width,padWidth,sizeX` |
| `outline` | 板框字段/路径（dict 含 minX.. 或 `[minX,minY,maxX,maxY]`） | `outline,boardOutline,board,boardInfo,bbox…` |
| `rot_sign` | 1 逆时针为正（默认）；宿主相反写 -1 | 1 |

优先级：profile 字段 → 内置别名。profile 值写成字符串或数组都行。抽不到时错误 JSON 会告诉你缺哪个字段、该条目的 keys 是什么。

## 3. 输出 `comps.json` 结构

```json
{"outline": {"minX": -5, "minY": -5, "maxX": 3154.6, "maxY": 2367.2},
 "comps": [{"des": "U1", "x": 1575, "y": 984, "rot": 0, "pid": "<primitiveId>",
            "pads": [{"num": "1", "net": "P10", "dx": -50.0, "dy": 0.0, "w": 60.0, "h": 60.0}]}]}
```
- `x/y/rot` = 器件锚点（**不是 bbox 中心**）；`dx/dy` = `R(-rot)·(pad_abs − anchor)` 的局部偏移；
- 抽出时自动做往返自检（`pad_abs = anchor + R(rot)·(dx,dy)`），`roundtrip_max_err > 1e-3` 会报 `E_ROUNDTRIP`。

## 4. 三个常见坑

1. **自检失败**：多数是旋转方向反了 → `extract` 传 `rot_sign=-1`（或 profile `"rot_sign": -1`）；其次：焊盘坐标是相对偏移（先写小段 python 预处理成绝对坐标再 extract）；或是 bbox 角点不是中心（+w/2 再传给 extract）。
2. **w/h 方向**：若 dump 只给当前朝向的轴对齐框，rot=90/270 时局部 w/h 要对调；拿方形焊盘（U1）或 0603 对照确认。
3. **outline 没认出/是板框 bbox 含线宽外扩**：`extract` 传 `outline="-5,-5,3154.6,2367.2"` 手传。

## 5. 抽完核对

- `comps / pads / nets` 与 dump 一致（例：42 / 170 / 57）；
- `rot_histogram` 合理（全 0 往往读错字段）；
- 随机挑 2 个器件手算一个焊盘坐标对照；
- 基线 `eval` 的 crossings/ratsnest 与项目印象同量级（与官方 lint 不要求相等）。
