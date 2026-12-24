# -*- coding: utf-8 -*-
"""pcb-sandbox CLI：probe / extract / eval / compare / check / opt / plan / verify / describe

退出码：0 成功且合法/一致（compare 出图失败但指标完整时仍为 0）；1 约束违规、verify 不一致或 opt 结果不合法；2 数据/用法错误（结构化错误 JSON 打到 stderr）。
所有子命令只读输入文件；只写 --out/--json/--png 指定的输出文件。
"""
import argparse
import json
import math
import sys

from . import __version__
from .errors import SandboxError
from .evaluate import evaluate, get_pad_idx, resolve_pad
from .geometry import norm_rot, rot_diff
from .model import (DEFAULT_EXCLUDE, cmd_probe, extract_from_dump, jdump, jload, place_all)
from .optimize import optimize
from .render import render, render_compare


def _load_cons(path):
    return jload(path) if path else {}


def _summary(m):
    return {k: v for k, v in m.items() if k not in ("crossings_detail",)}


def _panel_brief(m):
    """compare 输出里的单侧摘要（不含 crossings_detail）。"""
    return {
        "legal": m.get("legal"),
        "crossings": m.get("crossings"),
        "ratsnest_mil": round(m.get("ratsnest_mil", 0.0), 1),
        "bbox_overlap_count": len(m.get("bbox_overlaps") or []),
        "min_pad_gap_mil": m.get("min_pad_gap_mil"),
        "constraint_violation_count": m.get("constraint_violation_count", 0),
        "constraint_violations": m.get("constraint_violations", []),
    }


def _panel_title(label, m):
    return "%s: crossings=%d  ratsnest=%.0f mil  legal=%s" % (
        label, m["crossings"], m["ratsnest_mil"], m["legal"])


# ---------------- 子命令 ----------------
def cmd_probe_cli(args):
    info = cmd_probe(jload(args.dump))
    print(json.dumps(info, ensure_ascii=False, indent=1))
    if not info.get("components_found"):
        raise SandboxError("E_SCHEMA_COMPONENTS", "probe 没找到器件列表",
                           "对照 references/dump-adapter.md 写 profile 映射字段")
    return 0


def cmd_extract_cli(args):
    raw = jload(args.dump)
    profile = jload(args.profile) if args.profile else {}
    comps, stats = extract_from_dump(raw, profile=profile, outline_override=args.outline,
                                     rot_sign=args.rot_sign if args.rot_sign in (1, -1) else None)
    jdump(comps, args.out)
    stats["out"] = args.out
    print(json.dumps({"ok": True, **stats}, ensure_ascii=False, indent=1))
    return 0


def cmd_eval_cli(args):
    comps = jload(args.comps)
    placement = jload(args.place) if args.place else None
    cons = _load_cons(args.constraints)
    if args.exclude is not None:
        cons["exclude_nets"] = [x.strip() for x in args.exclude.split(",") if x.strip()]
    placed = place_all(comps, placement)
    m, edges, _ = evaluate(placed, comps.get("outline"), cons)
    out = _summary(m)
    if args.dist:
        idx = get_pad_idx(placed)
        out["dist"] = {}
        for spec in args.dist:
            a, b = spec.split(":")
            pa, pb = resolve_pad(idx, a), resolve_pad(idx, b)
            d = math.hypot(pa["cx"] - pb["cx"], pa["cy"] - pb["cy"])
            out["dist"][spec] = round(d, 1)
    if args.json:
        jdump(m, args.json)
    if args.png:
        title = args.title or ("crossings=%d  ratsnest=%.0f mil  legal=%s"
                               % (m["crossings"], m["ratsnest_mil"], m["legal"]))
        r = render(placed, edges, m["crossings_detail"], comps.get("outline"), args.png, title)
        if r.get("ok"):
            print("saved %s" % args.png, file=sys.stderr)
        else:
            print("[warn] %s" % r.get("reason"), file=sys.stderr)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if m["legal"] else 1


def cmd_compare_cli(args):
    """现状（或 base_place）对比候选 place：同一坐标范围并排渲染 PNG，并给两侧指标与差值。"""
    comps = jload(args.comps)
    cons = _load_cons(args.constraints)
    if args.exclude is not None:
        cons["exclude_nets"] = [x.strip() for x in args.exclude.split(",") if x.strip()]
    base_place = jload(args.base_place) if args.base_place else None
    cand_place = jload(args.place)
    outline = comps.get("outline")
    sides = []
    for label, placement in ((args.left_label or "CURRENT", base_place),
                             (args.right_label or "CANDIDATE", cand_place)):
        placed = place_all(comps, placement)
        m, edges, _ = evaluate(placed, outline, cons)
        sides.append((label, placed, m, edges))
    if args.png:
        panels = [{"placed": placed, "edges": edges, "crossings": m["crossings_detail"],
                   "outline": outline, "title": _panel_title(label, m)}
                  for label, placed, m, edges in sides]
        r = render_compare(panels, outline, args.png, args.title)
        png_ok = bool(r.get("ok"))
    else:
        r, png_ok = {"ok": True}, True
    left_m, right_m = sides[0][2], sides[1][2]
    data = {
        # 指标计算成功后 ok 保持 true；出图失败只影响 png_ok/note，不吞掉两侧指标。
        "ok": True,
        "png": args.png if args.png and png_ok else None,
        "png_ok": png_ok if args.png else None,
        "left": _panel_brief(left_m),
        "right": _panel_brief(right_m),
        "delta": {
            "crossings": right_m["crossings"] - left_m["crossings"],
            "ratsnest_mil": round(right_m["ratsnest_mil"] - left_m["ratsnest_mil"], 1),
            "legal_before": left_m["legal"],
            "legal_after": right_m["legal"],
        },
    }
    if not args.png:
        data["note"] = "未传 --png，仅返回指标"
    elif not png_ok:
        data["note"] = r.get("reason")
    if args.json:
        jdump(data, args.json)
    if args.png:
        if png_ok:
            print("saved %s" % args.png, file=sys.stderr)
        else:
            print("[warn] %s" % r.get("reason"), file=sys.stderr)
    print(json.dumps(data, ensure_ascii=False, indent=1))
    return 0


def cmd_check_cli(args):
    comps = jload(args.comps)
    placement = jload(args.place) if args.place else None
    cons = _load_cons(args.constraints)
    m, _, _ = evaluate(place_all(comps, placement), comps.get("outline"), cons)
    if m["legal"]:
        print("LEGAL: 全部约束通过（规则 %d 条）" % len(cons.get("rules", [])))
        return 0
    print("ILLEGAL: %d 条违规" % m["constraint_violation_count"])
    for v in m["constraint_violations"]:
        print(" -", v)
    return 1


def cmd_opt_cli(args):
    comps = jload(args.comps)
    cons = _load_cons(args.constraints)
    seed = jload(args.seed) if args.seed else None
    out_pl, info = optimize(comps, seed, cons, iters=args.iters, time_limit=args.time_limit,
                            seed_rng=args.seed_rng, grid=args.grid, cross_weight=args.cross_weight,
                            t0=args.T0, t1=args.T1)
    jdump(out_pl, args.out)
    info["out"] = args.out
    print(json.dumps({"ok": info["best"]["legal"], **info}, ensure_ascii=False, indent=1))
    return 0 if info["best"]["legal"] else 1


def cmd_plan_cli(args):
    comps = jload(args.comps)
    placement = jload(args.place)
    cons = _load_cons(args.constraints) if args.constraints else {}
    m, _, _ = evaluate(place_all(comps, placement), comps.get("outline"), cons)
    pid_by_des = {c["des"]: c.get("pid") for c in comps["comps"]}
    changes = []
    for c in comps["comps"]:
        des = c["des"]
        if des not in placement:
            continue
        tx, ty, tr = placement[des]
        tr = norm_rot(tr)
        if abs(tx - c["x"]) < 1e-6 and abs(ty - c["y"]) < 1e-6 and rot_diff(tr, c["rot"]) < 1e-6:
            continue
        changes.append({"des": des, "pid": pid_by_des.get(des),
                        "from": [c["x"], c["y"], norm_rot(c["rot"])], "to": [tx, ty, tr]})
    plan = {"legal": m["legal"], "crossings": m["crossings"], "ratsnest_mil": m["ratsnest_mil"],
            "constraint_violation_count": m["constraint_violation_count"],
            "constraint_violations": m["constraint_violations"], "changes": changes}
    if args.out:
        jdump(plan, args.out)
    print(json.dumps(plan, ensure_ascii=False, indent=1))
    return 0 if m["legal"] else 1


def cmd_verify_cli(args):
    before = jload(args.before)
    after = jload(args.after)
    placement = jload(args.place)
    placed_before = {c["des"]: c for c in place_all(before, placement)}
    placed_after = {c["des"]: c for c in place_all(after, None)}
    bad = []
    max_pad_err = 0.0
    checked = 0
    for des, cb in placed_before.items():
        if des not in placed_after:
            bad.append("%s: after 里不存在" % des)
            continue
        ca = placed_after[des]
        tx, ty, tr = placement.get(des, [cb["x"], cb["y"], cb["rot"]])
        if abs(ca["x"] - tx) > 0.05 or abs(ca["y"] - ty) > 0.05 or rot_diff(ca["rot"], tr) > 0.05:
            bad.append("%s: 锚点/角度实际 (%s,%s,%s) ≠ 期望 (%s,%s,%s)"
                       % (des, ca["x"], ca["y"], norm_rot(ca["rot"]), tx, ty, norm_rot(tr)))
        pb = {p["num"]: p for p in cb["pads"]}
        pa = {p["num"]: p for p in ca["pads"]}
        if set(pb) != set(pa):
            bad.append("%s: 焊盘编号集合不一致" % des)
            continue
        one = {"comps": [dict(bc, x=tx, y=ty, rot=tr) for bc in before["comps"] if bc["des"] == des]}
        exp = {p["num"]: p for p in place_all(one, None)[0]["pads"]}
        for num in exp:
            e = math.hypot(exp[num]["cx"] - pa[num]["cx"], exp[num]["cy"] - pa[num]["cy"])
            max_pad_err = max(max_pad_err, e)
            checked += 1
            if e > 0.05:
                bad.append("%s.%s: 焊盘偏差 %.3f mil (期望 %.1f,%.1f 实际 %.1f,%.1f)" % (
                    des, num, e, exp[num]["cx"], exp[num]["cy"], pa[num]["cx"], pa[num]["cy"]))
    res = {"ok": not bad, "comps": len(placed_before), "pads_checked": checked,
           "max_pad_err_mil": round(max_pad_err, 4), "mismatch_count": len(bad), "mismatches": bad[:30]}
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if not bad else 1


def cmd_describe(_args):
    doc = {
        "name": "pcb-sandbox", "version": __version__,
        "what": "只读 PCB 器件布局评估：飞线交叉、线长、间距、约束违规、方案对比、局部微调和落位回读核对",
        "is_not": "不处理铜皮、过孔、布线可通性和真实间距规则；落位后仍要跑 easyeda-agent 的 pcb drc / check / layout-lint",
        "defaults": {
            "extract --out": "pcb/sandbox/comps.json",
            "opt --out": "pcb/sandbox/best.json",
            "compare --png": "由 pcb_layout_sandbox 工具补为 pcb/sandbox/compare.png；CLI 不传时只返回指标",
        },
        "inputs": {
            "raw dump": "pcb dump --json 的输出（结构随插件版本而异，用 profile 映射字段）",
            "comps.json": "{outline:{minX,minY,maxX,maxY}, comps:[{des,x,y,rot,pid?,pads:[{num,net,dx,dy,w,h}]}]}",
            "place.json": "{des:[x,y,rot], ...}（只写要动的器件；DSH 工具也接受直接传对象）",
            "constraints.json": "{exclude_nets,fixed,board_margin,body_gap,rotations,rules}",
        },
        "commands": {
            "probe": "打印 dump 结构（顶层键、器件样例、焊盘样例、outline 猜测）",
            "extract": "raw dump 转 comps.json；--profile 映射字段，--rot-sign 处理旋转方向，--outline 手动指定板框；--out 默认 pcb/sandbox/comps.json",
            "eval": "算 crossings/ratsnest/bbox_overlaps/min_pad_gap/约束违规；--place 候选、--png 出单张图（matplotlib 优先，Pillow 回退）、--json 存全量、--dist A.1:B.2",
            "compare": "对比基线（现状或 --base-place）和候选 --place，输出两侧指标与 delta；传 --png 时按同一坐标范围并排渲染，出图失败只置 png_ok=false，不丢指标",
            "check": "只查约束合法性（LEGAL/ILLEGAL）",
            "opt": "从 seed 或现状做满足约束的模拟退火细化（平移/同网对齐；默认保持当前角度，只有 constraints.rotations 显式列出才会旋转）；--out 默认 pcb/sandbox/best.json；--iters --time-limit --seed-rng --grid --cross-weight",
            "plan": "输出落位清单（des/pid/from/to），只读",
            "verify": "落位回读后，比对 before comps、after comps 和 place 的逐器件位姿及逐焊盘坐标（>0.05 mil 报错）",
            "describe": "返回本说明",
        },
        "exit_codes": {
            "0": "成功且 legal / verify OK；compare 指标完整但出图失败时也是 0（png_ok=false）",
            "1": "约束违规、verify 不一致或 opt 结果不合法",
            "2": "数据或用法错误（stderr 为结构化 JSON）",
        },
    }
    print(json.dumps(doc, ensure_ascii=False, indent=1))
    return 0


# ---------------- 入口 ----------------
def build_parser():
    ap = argparse.ArgumentParser(prog="pcb-sandbox", description="PCB 布局几何沙盘（只读评估，不替代 DRC）")
    ap.add_argument("--version", action="version", version="pcb-sandbox " + __version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("probe"); p.add_argument("--dump", required=True); p.set_defaults(fn=cmd_probe_cli)

    p = sub.add_parser("extract")
    p.add_argument("--dump", required=True); p.add_argument("--out", default="pcb/sandbox/comps.json")
    p.add_argument("--profile", default=None, help="字段映射 profile JSON（见 profiles/easyeda.json）")
    p.add_argument("--outline", default=None, help="minX,minY,maxX,maxY（值以负号开头时也可写成 --outline=-5,-5,...）")
    p.add_argument("--rot-sign", type=int, default=0, choices=[-1, 0, 1], help="0=用 profile/默认1")
    p.set_defaults(fn=cmd_extract_cli)

    p = sub.add_parser("eval")
    p.add_argument("--comps", required=True); p.add_argument("--place", default=None)
    p.add_argument("--constraints", default=None); p.add_argument("--exclude", default=None)
    p.add_argument("--dist", action="append", default=[]); p.add_argument("--json", default=None)
    p.add_argument("--png", default=None); p.add_argument("--title", default=None)
    p.set_defaults(fn=cmd_eval_cli)

    p = sub.add_parser("compare")
    p.add_argument("--comps", required=True); p.add_argument("--place", required=True)
    p.add_argument("--base-place", default=None, help="基线摆放 JSON；缺省用 comps 当前摆放")
    p.add_argument("--constraints", default=None); p.add_argument("--exclude", default=None)
    p.add_argument("--png", default=None); p.add_argument("--title", default=None)
    p.add_argument("--left-label", default=None); p.add_argument("--right-label", default=None)
    p.add_argument("--json", default=None)
    p.set_defaults(fn=cmd_compare_cli)

    p = sub.add_parser("check")
    p.add_argument("--comps", required=True); p.add_argument("--place", default=None)
    p.add_argument("--constraints", required=True)
    p.set_defaults(fn=cmd_check_cli)

    p = sub.add_parser("opt")
    p.add_argument("--comps", required=True); p.add_argument("--seed", default=None)
    p.add_argument("--constraints", required=True); p.add_argument("--out", default="pcb/sandbox/best.json")
    p.add_argument("--iters", type=int, default=8000); p.add_argument("--time-limit", type=float, default=180)
    p.add_argument("--seed-rng", type=int, default=1); p.add_argument("--grid", type=float, default=5)
    p.add_argument("--cross-weight", type=float, default=200)
    p.add_argument("--T0", type=float, default=3000); p.add_argument("--T1", type=float, default=5)
    p.set_defaults(fn=cmd_opt_cli)

    p = sub.add_parser("plan")
    p.add_argument("--comps", required=True); p.add_argument("--place", required=True)
    p.add_argument("--constraints", default=None); p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_plan_cli)

    p = sub.add_parser("verify")
    p.add_argument("--before", required=True); p.add_argument("--after", required=True)
    p.add_argument("--place", required=True)
    p.set_defaults(fn=cmd_verify_cli)

    p = sub.add_parser("describe"); p.set_defaults(fn=cmd_describe)
    return ap


def _normalize_argv(argv):
    """允许 `--outline -5,-5,...` 这种以负号开头的值；argparse 默认会把它当成选项。"""
    out, i = [], 0
    while i < len(argv):
        if argv[i] == "--outline" and i + 1 < len(argv) and str(argv[i + 1]).startswith("-"):
            out.append("--outline=" + str(argv[i + 1]))
            i += 2
        else:
            out.append(argv[i])
            i += 1
    return out


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(_normalize_argv(list(sys.argv[1:] if argv is None else argv)))
    try:
        return int(args.fn(args) or 0)
    except SandboxError as exc:
        print(json.dumps(exc.to_dict(), ensure_ascii=False), file=sys.stderr)
        return 2
    except ValueError as exc:
        err = SandboxError("E_VALUE", str(exc))
        print(json.dumps(err.to_dict(), ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
