# -*- coding: utf-8 -*-
"""数据模型：comps.json 读取、dump 抽取（profile/别名可配）、摆放、飞线。"""
import json
import math

from .errors import SandboxError
from .geometry import EPS, rpt, norm_rot

DEFAULT_EXCLUDE = ["GND", "VCC5"]
DEFAULT_ROTS = [0, 90, 180, 270]

# 内置别名字典（从上到下取第一个命中）；真实 dump 结构不同时用 profile 覆盖，或在这里加名字
ALIASES = {
    "components": ["components", "devices", "parts", "comps", "footprints"],
    "des": ["designator", "designation", "des", "refdes", "ref", "reference", "name"],
    "x": ["x", "px", "posx", "anchorx", "xmil"],
    "y": ["y", "py", "posy", "anchory", "ymil"],
    "rot": ["rotation", "rot", "angle", "rotationdeg", "rotationdegree"],
    "pads": ["pads", "pinlist", "pins", "padlist", "terminals"],
    "pid": ["primitiveid", "pid", "id", "uuid"],
    "num": ["num", "number", "padnumber", "pinnumber", "pin", "name", "id"],
    "net": ["net", "netname", "net_name", "netlabel"],
    "px": ["x", "px", "absx", "cx", "centerx", "xmil"],
    "py": ["y", "py", "absy", "cy", "centery", "ymil"],
    "w": ["w", "width", "padwidth", "sizex", "dx"],
    "h": ["h", "height", "padheight", "sizey", "dy"],
    "outline": ["outline", "boardoutline", "board", "boardinfo", "boardbox"],
}


def jload(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise SandboxError("E_FILE_NOT_FOUND", "文件不存在: %s" % path, "检查路径；必要时先 mkdir 目录")
    except json.JSONDecodeError as exc:
        raise SandboxError("E_BAD_JSON", "不是合法 JSON: %s (%s)" % (path, exc), "确认是 json 输出而不是日志文本")


def jdump(obj, path):
    import os
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    return path


def _lower(d):
    return {str(k).lower(): v for k, v in d.items()}


def _pick(d, names):
    lk = _lower(d)
    for n in names:
        if n.lower() in lk and lk[n.lower()] is not None:
            return lk[n.lower()]
    return None


def get_path(obj, path):
    """点路径取值，如 'board.outline'；找不到返回 None"""
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            lk = _lower(cur)
            if part.lower() not in lk:
                return None
            cur = lk[part.lower()]
        else:
            return None
    return cur


def find_components(raw):
    if isinstance(raw, dict):
        lk = _lower(raw)
        for k in ALIASES["components"]:
            if k in lk and isinstance(lk[k], list) and lk[k] and isinstance(lk[k][0], dict):
                return lk[k]
        for v in lk.values():
            if isinstance(v, dict):
                r = find_components(v)
                if r:
                    return r
    return None


def _outline_from_dict(v):
    lk = _lower(v)
    for ks in (("minx", "miny", "maxx", "maxy"), ("x1", "y1", "x2", "y2"),
               ("left", "top", "right", "bottom"), ("xmin", "ymin", "xmax", "ymax")):
        if all(k in lk for k in ks):
            a, b, c, d = [float(lk[k]) for k in ks]
            return {"minX": min(a, c), "minY": min(b, d), "maxX": max(a, c), "maxY": max(b, d)}
    for k in ("bbox", "box", "bounds", "rect"):
        b = lk.get(k)
        if isinstance(b, list) and len(b) >= 4:
            return {"minX": float(b[0]), "minY": float(b[1]), "maxX": float(b[2]), "maxY": float(b[3])}
    return None


def find_outline(raw):
    if isinstance(raw, dict):
        lk = _lower(raw)
        for k in ALIASES["outline"]:
            v = lk.get(k)
            if isinstance(v, dict):
                o = _outline_from_dict(v)
                if o:
                    return o
            if isinstance(v, list) and len(v) >= 4 and all(isinstance(q, (int, float)) for q in v[:4]):
                return {"minX": float(v[0]), "minY": float(v[1]), "maxX": float(v[2]), "maxY": float(v[3])}
        for v in lk.values():
            if isinstance(v, dict):
                o = find_outline(v)
                if o:
                    return o
    return None


def _resolve(raw, path_or_none, key, default_aliases=None):
    """profile 给的点路径优先；否则用内置别名（组件列表另走 find_components）"""
    if path_or_none:
        v = get_path(raw, path_or_none)
        if v is not None:
            return v
    return None


def extract_from_dump(raw, profile=None, outline_override=None, rot_sign=None):
    """返回 (comps, stats)。profile 结构见 profiles/easyeda.json；任一键可省，省则用内置别名。"""
    profile = profile or {}
    rs = rot_sign if rot_sign is not None else profile.get("rot_sign", 1)
    comps_raw = None
    if profile.get("components"):
        comps_raw = get_path(raw, profile["components"])
    if not comps_raw:
        comps_raw = find_components(raw)
    if not comps_raw:
        raise SandboxError("E_SCHEMA_COMPONENTS",
                           "找不到器件列表（components/devices/parts 都没命中）",
                           "跑 `pcb-sandbox probe --dump <dump>` 看结构，在 profile JSON 里写 components 路径")
    outline = None
    if profile.get("outline"):
        names = profile["outline"]
        if isinstance(names, str):
            names = [names]
        for name in names:
            ov = get_path(raw, name)
            if isinstance(ov, dict):
                outline = _outline_from_dict(ov)
            elif isinstance(ov, list) and len(ov) >= 4 and all(isinstance(q, (int, float)) for q in ov[:4]):
                outline = {"minX": float(ov[0]), "minY": float(ov[1]), "maxX": float(ov[2]), "maxY": float(ov[3])}
            if outline:
                break
    if outline is None:
        outline = find_outline(raw)
    if outline_override:
        a = [float(x) for x in outline_override.split(",")]
        outline = {"minX": a[0], "minY": a[1], "maxX": a[2], "maxY": a[3]}

    out, max_err, total_pads = [], 0.0, 0
    for c in comps_raw:
        def cp(key):
            names = profile.get(key) or ALIASES[key]
            if isinstance(names, str):
                names = [names]
            return _pick(c, names)
        des, x, y = cp("des"), cp("x"), cp("y")
        rot = cp("rot") or 0
        pads_raw = cp("pads")
        pid = cp("pid")
        if des is None or x is None or y is None or pads_raw is None:
            raise SandboxError("E_SCHEMA_COMP",
                               "器件字段缺失 des=%r x=%r y=%r pads=%r keys=%s" % (des, x, y, pads_raw, list(c.keys())),
                               "按 probe 输出的真实字段名写 profile JSON（键：des/x/y/rot/pads/pid）")
        x, y, rot = float(x), float(y), float(rot) * rs
        pads = []
        for p in pads_raw:
            def pp(key):
                names = profile.get(key) or ALIASES[key]
                if isinstance(names, str):
                    names = [names]
                return _pick(p, names)
            num, net = pp("num"), pp("net") or ""
            px, py, w, h = pp("px"), pp("py"), pp("w"), pp("h")
            if num is None or px is None or py is None or w is None or h is None:
                raise SandboxError("E_SCHEMA_PAD", "焊盘字段缺失 at %s keys=%s" % (des, list(p.keys())),
                                   "按 probe 输出写 profile 的 num/net/px/py/w/h")
            px, py, w, h = float(px), float(py), float(w), float(h)
            dx, dy = rpt(px - x, py - y, -rot)
            bx, by = rpt(dx, dy, rot)
            max_err = max(max_err, math.hypot(x + bx - px, y + by - py))
            pads.append({"num": str(num), "net": str(net), "dx": round(dx, 4), "dy": round(dy, 4),
                         "w": round(w, 4), "h": round(h, 4)})
            total_pads += 1
        item = {"des": str(des), "x": round(x, 4), "y": round(y, 4), "rot": norm_rot(rot), "pads": pads}
        if pid is not None:
            item["pid"] = str(pid)
        out.append(item)

    if max_err > 1e-3:
        raise SandboxError("E_ROUNDTRIP",
                           "旋转往返自检失败，最大误差 %.4f mil" % max_err,
                           "若宿主旋转方向相反：--rot-sign -1（或 profile 里 rot_sign=-1）；"
                           "否则检查焊盘坐标是否为绝对中心（不是 bbox 角点/相对偏移）")
    nets = set(p["net"] for c in out for p in c["pads"] if p["net"])
    stats = {"comps": len(out), "pads": total_pads, "nets": len(nets),
             "roundtrip_max_err": max_err,
             "rot_histogram": {str(k): sum(1 for c in out if c["rot"] == k) for k in sorted(set(c["rot"] for c in out))}}
    return {"outline": outline, "comps": out}, stats


def cmd_probe(raw):
    """返回给 CLI 打印的 probe 信息"""
    info = {"top_level_keys": list(raw.keys()) if isinstance(raw, dict) else str(type(raw))}
    comps = find_components(raw)
    if not comps:
        info["components_found"] = False
        return info
    c0 = comps[0]
    info["components_found"] = True
    info["components_count"] = len(comps)
    info["first_comp_keys"] = list(c0.keys())
    info["first_comp_sample"] = {k: (v if not isinstance(v, str) or len(v) < 80 else v[:80]) for k, v in c0.items()
                                 if not isinstance(v, list)}
    for k, v in c0.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            info["list_field"] = k
            info["list_len"] = len(v)
            info["first_item_keys"] = list(v[0].keys())
            info["first_item_sample"] = v[0]
            break
    info["outline_guess"] = find_outline(raw)
    return info


def place_all(comps, placement=None):
    out = []
    for c in comps["comps"]:
        des = c["des"]
        x, y, rot = c["x"], c["y"], c["rot"]
        if placement and des in placement:
            x, y, rot = placement[des]
        pads = []
        for p in c["pads"]:
            dx, dy = rpt(p["dx"], p["dy"], rot)
            cx, cy = x + dx, y + dy
            hw, hh = p["w"] / 2.0, p["h"] / 2.0
            poly = []
            for ux, uy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)):
                ox, oy = rpt(ux, uy, rot)
                poly.append((cx + ox, cy + oy))
            pads.append({"des": des, "num": str(p["num"]), "net": p.get("net") or "",
                         "cx": cx, "cy": cy, "poly": poly})
        out.append({"des": des, "x": x, "y": y, "rot": rot, "pads": pads})
    return out


def mst_edges(pts):
    n = len(pts)
    if n < 2:
        return []
    used = [False] * n
    used[0] = True
    edges = []
    for _ in range(n - 1):
        best = None
        for i in range(n):
            if not used[i]:
                continue
            for j in range(n):
                if used[j]:
                    continue
                d = math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1])
                if best is None or d < best[0] - EPS:
                    best = (d, i, j)
        d, i, j = best
        used[j] = True
        edges.append((i, j, d))
    return edges


def build_edges(placed, exclude):
    nets = {}
    for c in placed:
        for p in c["pads"]:
            if p["net"] and p["net"] not in exclude:
                nets.setdefault(p["net"], []).append(p)
    edges = []
    for net, ps in nets.items():
        if len(ps) < 2:
            continue
        pts = [(p["cx"], p["cy"], p["des"], p["num"]) for p in ps]
        for i, j, d in mst_edges(pts):
            a, b = (pts[i][0], pts[i][1]), (pts[j][0], pts[j][1])
            edges.append({"net": net, "a": a, "b": b, "len": d,
                          "a_des": pts[i][2], "a_num": pts[i][3],
                          "b_des": pts[j][2], "b_num": pts[j][3],
                          "bb": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))})
    return edges


def count_crossings(edges):
    from .geometry import proper_intersection
    crossing, pair_cnt = [], {}
    for i in range(len(edges)):
        e1 = edges[i]
        for j in range(i + 1, len(edges)):
            e2 = edges[j]
            if e1["net"] == e2["net"]:
                continue
            b1, b2 = e1["bb"], e2["bb"]
            if b1[2] < b2[0] - EPS or b2[2] < b1[0] - EPS or b1[3] < b2[1] - EPS or b2[3] < b1[1] - EPS:
                continue
            pt = proper_intersection(e1["a"], e1["b"], e2["a"], e2["b"])
            if pt is not None:
                crossing.append({"x": round(pt[0], 1), "y": round(pt[1], 1),
                                 "net1": e1["net"], "net2": e2["net"]})
                k = tuple(sorted((e1["net"], e2["net"])))
                pair_cnt[k] = pair_cnt.get(k, 0) + 1
    return crossing, pair_cnt
