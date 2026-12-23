# -*- coding: utf-8 -*-
"""评估：MST 飞线 + 交叉 + bbox/间距 + 约束违规。"""
import math

from .errors import SandboxError
from .geometry import EPS, poly_dist, poly_bbox, rect_gap
from .model import DEFAULT_EXCLUDE, build_edges, count_crossings


def get_pad_idx(placed):
    return {(c["des"], str(p["num"])): p for c in placed for p in c["pads"]}


def resolve_pad(idx, spec):
    if "." not in spec:
        raise SandboxError("E_BAD_PAD_REF", "约束引用写法应为 '位号.焊盘号': %s" % spec, "例：C5.1")
    des, num = spec.rsplit(".", 1)
    if (des, num) not in idx:
        raise SandboxError("E_PAD_NOT_FOUND", "约束引用了不存在的焊盘: %s" % spec,
                           "对照 comps.json 的位号/焊盘号；焊盘号可能是 '1' 或 'A'")
    return idx[(des, num)]


def check_constraints(placed, boxes, outline, cons):
    """返回 violations 字符串列表；[] = 合法"""
    cons = cons or {}
    idx = get_pad_idx(placed)
    viol = []
    margin = float(cons.get("board_margin", 0) or 0)
    if outline:
        lim = (outline["minX"] + margin, outline["minY"] + margin,
               outline["maxX"] - margin, outline["maxY"] - margin)
        for des, b in boxes.items():
            if b[0] < lim[0] - 1e-6 or b[1] < lim[1] - 1e-6 or b[2] > lim[2] + 1e-6 or b[3] > lim[3] + 1e-6:
                viol.append("board_margin: %s bbox 超出板内缩 %.1f mil" % (des, margin))
    else:
        if margin > 0:
            viol.append("board_margin: comps.json 没有 outline，无法检查出板（用 extract --outline 补）")

    gap = float(cons.get("body_gap", 0) or 0)
    des_list = sorted(boxes)
    for i in range(len(des_list)):
        for j in range(i + 1, len(des_list)):
            g = rect_gap(boxes[des_list[i]], boxes[des_list[j]])
            if g < gap - 1e-6:
                viol.append("body_gap: %s / %s 间隙 %.1f < %.1f mil（bbox 近似）"
                            % (des_list[i], des_list[j], g, gap))

    for r in cons.get("rules", []):
        t = r.get("type")
        if t == "max_pad_dist":
            pa, pb = resolve_pad(idx, r["a"]), resolve_pad(idx, r["b"])
            d = math.hypot(pa["cx"] - pb["cx"], pa["cy"] - pb["cy"])
            if d > float(r["max"]) + 1e-6:
                viol.append("max_pad_dist: %s→%s = %.1f > %.1f mil (%s)"
                            % (r["a"], r["b"], d, float(r["max"]), r.get("label", "")))
        elif t in ("align_x", "align_y"):
            vals = []
            for spec in r["pads"]:
                p = resolve_pad(idx, spec)
                vals.append(p["cx"] if t == "align_x" else p["cy"])
            spread = max(vals) - min(vals)
            if spread > float(r.get("tol", 1.0)) + 1e-6:
                viol.append("%s: %s 坐标跨度 %.1f > %.1f mil（%s）"
                            % (t, ",".join(r["pads"]), spread, float(r.get("tol", 1.0)), r.get("label", "")))
        elif t == "min_pad_dist":
            pa, pb = resolve_pad(idx, r["a"]), resolve_pad(idx, r["b"])
            d = poly_dist(pa["poly"], pb["poly"])
            if d < float(r["min"]) - 1e-6:
                viol.append("min_pad_dist: %s / %s = %.1f < %.1f mil" % (r["a"], r["b"], d, float(r["min"])))
        else:
            raise SandboxError("E_RULE_TYPE", "未知约束类型: %r" % (t,), "支持 max_pad_dist / min_pad_dist / align_x / align_y")
    return viol


def evaluate(placed, outline, cons):
    cons = cons or {}
    exclude = set(cons.get("exclude_nets", DEFAULT_EXCLUDE))
    edges = build_edges(placed, exclude)
    crossing, pair_cnt = count_crossings(edges)
    boxes = {}
    for c in placed:
        boxes[c["des"]] = poly_bbox([pt for p in c["pads"] for pt in p["poly"]])
    overlaps = []
    des_list = sorted(boxes)
    for i in range(len(des_list)):
        for j in range(i + 1, len(des_list)):
            a, b = boxes[des_list[i]], boxes[des_list[j]]
            w = min(a[2], b[2]) - max(a[0], b[0])
            h = min(a[3], b[3]) - max(a[1], b[1])
            if w > EPS and h > EPS:
                overlaps.append([des_list[i], des_list[j], round(w, 1), round(h, 1)])

    allp = [(c["des"], p) for c in placed for p in c["pads"]]
    best = (1e18, None, None)
    for i in range(len(allp)):
        da, pa = allp[i]
        for j in range(i + 1, len(allp)):
            db, pb = allp[j]
            if da == db:
                continue
            if abs(pa["cx"] - pb["cx"]) > 500 or abs(pa["cy"] - pb["cy"]) > 500:
                continue
            d = poly_dist(pa["poly"], pb["poly"])
            if d < best[0]:
                best = (d, (da, str(pa["num"])), (db, str(pb["num"])))

    viol = check_constraints(placed, boxes, outline, cons)
    metrics = {
        "crossings": len(crossing),
        "ratsnest_mil": round(sum(e["len"] for e in edges), 1),
        "edges": len(edges),
        "nets": len(set(e["net"] for e in edges)),
        "bbox_overlaps": overlaps,
        "min_pad_gap_mil": None if best[1] is None else round(best[0], 1),
        "min_pad_gap_pair": None if best[1] is None else [list(best[1]), list(best[2])],
        "constraint_violations": viol[:30],
        "constraint_violation_count": len(viol),
        "legal": len(viol) == 0,
        "crossings_detail": crossing,
        "cross_top": sorted(([k[0], k[1], v] for k, v in pair_cnt.items()), key=lambda t: -t[2])[:12],
    }
    return metrics, edges, boxes
