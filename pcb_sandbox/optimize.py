# -*- coding: utf-8 -*-
"""约束下的局部搜索（模拟退火）：平移 / 旋转 / 同网焊盘对齐。"""
import copy
import math
import random
import time

from .evaluate import evaluate, get_pad_idx
from .model import DEFAULT_EXCLUDE, place_all
from .geometry import norm_rot


def score(m, cross_w):
    return m["ratsnest_mil"] + cross_w * m["crossings"] + 1e6 * m["constraint_violation_count"]


def optimize(comps, seed_pl, cons, iters=8000, time_limit=180, seed_rng=1, grid=5,
             cross_weight=200, t0=3000, t1=5, listener=None):
    """返回 (best_pl, info)。best_pl 含全部器件 [x,y,rot]。"""
    exclude = set(cons.get("exclude_nets", DEFAULT_EXCLUDE))
    fixed = set(cons.get("fixed", []))
    rot_map = cons.get("rotations", {})
    outline = comps.get("outline")
    des_all = [c["des"] for c in comps["comps"]]
    movables = [d for d in des_all if d not in fixed]
    base_pl = {c["des"]: [float(c["x"]), float(c["y"]), norm_rot(c["rot"])] for c in comps["comps"]}
    if seed_pl:
        for d, v in seed_pl.items():
            if d in base_pl:
                base_pl[d] = [float(v[0]), float(v[1]), norm_rot(v[2])]
    cur = {d: list(base_pl[d]) for d in des_all}
    rots = {c["des"]: [norm_rot(r) for r in rot_map.get(c["des"], [c["rot"]])] for c in comps["comps"]}
    if not movables:
        raise ValueError("没有可移动器件（fixed 包含了全部）")

    def eval_pl(pl):
        return evaluate(place_all(comps, pl), outline, cons)[0]

    rng = random.Random(seed_rng)
    m_cur = eval_pl(cur)
    s_cur = score(m_cur, cross_weight)
    start_base = {k: m_cur[k] for k in ("crossings", "ratsnest_mil", "constraint_violation_count", "legal")}

    best_pl = copy.deepcopy(cur)
    m_best, s_best = m_cur, s_cur
    best_legal = m_cur["legal"]
    ts = time.time()
    accepted = 0
    it = -1
    for it in range(iters):
        if time_limit and (time.time() - ts) > time_limit:
            break
        frac = it / max(1, iters - 1)
        T = t0 * ((t1 / t0) ** frac)
        des = rng.choice(movables)
        old = cur[des]
        nx, ny, nr = old
        mv = rng.random()
        if mv < 0.55:
            k = rng.choice([1, 1, 2, 2, 4, 8])
            step = k * grid
            axis = rng.random()
            if axis < 0.45:
                nx += rng.choice([-1, 1]) * step
            elif axis < 0.90:
                ny += rng.choice([-1, 1]) * step
            else:
                nx += rng.choice([-1, 1]) * step
                ny += rng.choice([-1, 1]) * step
        elif mv < 0.75:
            if len(rots[des]) <= 1:
                continue
            nr = rng.choice([r for r in rots[des] if r != norm_rot(old[2])])
        else:
            idx = get_pad_idx(place_all(comps, cur))
            mypads = [p for p in idx.values() if p["des"] == des and p["net"] and p["net"] not in exclude]
            if not mypads:
                continue
            mynets = set(q["net"] for q in mypads)
            targets = [p for p in idx.values() if p["des"] != des and p["net"] in mynets and p["net"] not in exclude]
            if not targets:
                continue
            pa, pb = rng.choice(mypads), rng.choice(targets)
            if rng.random() < 0.5:
                nx = round((old[0] + pb["cx"] - pa["cx"]) / grid) * grid
            else:
                ny = round((old[1] + pb["cy"] - pa["cy"]) / grid) * grid
        new = [nx, ny, nr]
        if new == old:
            continue
        cur[des] = new
        m_new = eval_pl(cur)
        s_new = score(m_new, cross_weight)
        d = s_new - s_cur
        if d <= 0 or rng.random() < math.exp(-min(50.0, d / max(T, 1e-9))):
            s_cur, m_cur = s_new, m_new
            accepted += 1
            better_legal = m_new["legal"] and (not best_legal or s_new < s_best - 1e-9)
            better_repair = (not best_legal and
                             (m_new["constraint_violation_count"] < m_best["constraint_violation_count"] or
                              (m_new["constraint_violation_count"] == m_best["constraint_violation_count"] and s_new < s_best - 1e-9)))
            if better_legal or better_repair:
                best_pl = copy.deepcopy(cur)
                m_best, s_best, best_legal = m_new, s_new, m_new["legal"]
        else:
            cur[des] = old
        if listener and it % 500 == 0:
            listener(it, m_cur)

    out_pl = {d: [float(best_pl[d][0]), float(best_pl[d][1]), norm_rot(float(best_pl[d][2]))] for d in des_all}
    changed = {d: out_pl[d] for d in des_all if [round(v, 3) for v in out_pl[d]] != [round(v, 3) for v in base_pl[d]]}
    info = {
        "iters_done": it + 1, "accepted": accepted, "elapsed_s": round(time.time() - ts, 2),
        "start": start_base,
        "best": {k: m_best[k] for k in ("crossings", "ratsnest_mil", "constraint_violation_count", "legal")},
        "violations": m_best["constraint_violations"],
        "changed_count": len(changed),
        "changed": {d: {"from": base_pl[d], "to": out_pl[d]} for d in sorted(changed)},
        "movables": movables,
        "warnings": [] if fixed else ["constraints.fixed 为空：opt 会移动所有器件；落板前请先锁死主干芯片、晶振、接插件等关键器件"],
    }
    return out_pl, info
