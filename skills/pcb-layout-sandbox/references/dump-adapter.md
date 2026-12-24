# dump 字段适配（profile）

`pcb_layout_sandbox` 的 `extract` 内置常见别名。`profiles/easyeda.json` 已按真实 easyeda-agent dump（数字秒表板 42 器件/170 焊盘/57 网）验证；换工具或字段不同时，不要改引擎代码，写一个 profile JSON 用 `profile` 参数传入即可。

## 1. 先看结构

```
pcb_layout_sandbox(action="probe", dump="pcb/sandbox/dump_base.json")
```

输出为 JSON，包含顶层键、器件数、第一器件的字段样例、list 字段（pads）的条目字段样例和 outline 猜测。

如果没找到器件列表，查看 `data.top_level_keys`，或按 `references/placement-playbook.md` 写一段小脚本打印真实字段。

## 2. profile 键

照 `profiles/easyeda.json` 修改；每个值可以是字段名或候选名数组。

| 键 | 含义 | 内置别名（无 profile 时的回退） |
|---|---|---|
| `components` | 器件列表路径（点路径，如 `board.components`） | 递归查找 `components/devices/parts/comps/footprints` |
| `des` `x` `y` `rot` `pads` `pid` | 器件字段 | `designator…` / `x,px,posX…` / `rotation,rot,angle…` / `pads,pinList…` / `primitiveId,pid,id,uuid` |
| `num` `net` `px` `py` `w` `h` | 焊盘字段（`px` / `py` 是绝对中心坐标；`w` / `h` 必须给局部 rot=0 系的宽高，不是旋转后 AABB） | `num,number,padNumber…` / `net,netName…` / `x,px,absX,cx…` / `w,width,padWidth,sizeX` |
| `shape` | 焊盘 shape 数组，如 `["RECT", 31.8, 34, 0]`；有它时优先取 `shape[1]/shape[2]` 作为局部宽高（支持 RECT/OVAL/ELLIPSE/CIRCLE） | `shape,padShape,pad_shape` |
| `wh_are_rotated_bbox` | 为 `true` 且焊盘没有 `shape` 时，对器件 `rot=90/270` 的 `width/height` 按局部宽高对调（easyeda-agent dump 的 `width/height` 是旋转后 AABB） | `false` |
| `outline` | 板框字段或路径；支持 `{minX..}`、`{"bbox": {...}}`、`{"points":[[x,y],...]}`、`[minX,minY,maxX,maxY]` | `outline,boardOutline,board,boardInfo,boardBox` |
| `rot_sign` | 1 逆时针为正（默认）；宿主方向相反时写 -1 | 1 |

优先级：profile 字段优先，其次内置别名。profile 值可以写成字符串或数组。抽取失败时，错误 JSON 会指出缺失字段和该条目的 keys。

## 3. 输出 `comps.json` 结构

```json
{"outline": {"minX": -5, "minY": -5, "maxX": 3154.6, "maxY": 2367.2},
 "comps": [{"des": "U1", "x": 1575, "y": 984, "rot": 0, "pid": "<primitiveId>",
            "pads": [{"num": "1", "net": "P10", "dx": -50.0, "dy": 0.0, "w": 60.0, "h": 60.0}]}]}
```

- `x / y / rot` 是器件锚点（不是 bbox 中心）；`dx / dy` 是 `R(-rot)·(pad_abs − anchor)` 得到的局部偏移。
- 抽取时自动做往返自检（`pad_abs = anchor + R(rot)·(dx,dy)`），`roundtrip_max_err > 1e-3` 会报 `E_ROUNDTRIP`。

## 4. 常见问题

1. **自检失败**：多数是旋转方向反了，`extract` 传 `rot_sign=-1`（或 profile 写 `"rot_sign": -1`）。其次检查焊盘坐标是否为相对偏移（先用小脚本预处理成绝对坐标再 extract），或 bbox 角点是否为非中心点（加 `w/2` 后传给 extract）。
2. **旋转矩形焊盘宽高**：easyeda-agent dump 的 `width/height` 是旋转后的 AABB，不能直接当局部 `w/h`。默认 profile 会从焊盘 `shape` 读取局部尺寸（`["RECT", w, h, ...]`）；没有 `shape` 的其他 dump 设 `wh_are_rotated_bbox=true`，或先把局部 `w/h` 写进中间格式。`extract` 输出的 `pad_size_source` 会统计 `shape / fields / swapped_aabb` 各用了多少。
3. **outline 没认出或包含线宽外扩**：默认会从 `outline.bbox` dict、`outline.points` polygon 或 `[minX,minY,maxX,maxY]` 自动算 bbox；需要覆盖时传 `outline="-5,-5,3154.6,2367.2"`（tool 参数或 CLI 都支持负号开头的值，CLI 也可写成 `--outline=-5,-5,...`）。
4. **shape 数组格式**：目前识别 `RECT / OVAL / ELLIPSE / CIRCLE` 的 `shape[1]=宽, shape[2]=高`；若你的 dump 用别的枚举或顺序，写 profile 的 `shape` 指向正确字段，或预处理成明确 `w/h`。

## 5. 抽完核对

- `comps / pads / nets` 与 dump 一致（例：42 / 170 / 57）；
- `rot_histogram` 合理（全 0 往往是读错字段）；
- `outline` 与 `boardBox`/板框一致，`pad_size_source.shape` 接近全部焊盘数（真实秒表板 170/170）；
- 随机挑 2 个器件（尤其是 rot=90/270 的）手算一个焊盘坐标和宽高对照；
- 基线 `eval` 的 crossings / ratsnest 与项目印象同量级（不要求与官方 lint 相等）。
