# -*- coding: utf-8 -*-
"""纯几何基元：旋转、线段相交、多边形距离、矩形间隙。无第三方依赖。"""
import math

EPS = 1e-9


def rpt(x, y, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return x * c - y * s, x * s + y * c


def norm_rot(r):
    r = float(r) % 360.0
    return int(round(r)) if abs(r - round(r)) < 1e-6 else round(r, 3)


def rot_diff(a, b):
    d = (a - b) % 360.0
    return min(d, 360.0 - d)


def orient(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def proper_intersection(p1, p2, p3, p4):
    """严格相交（端点接触、共线不算）→ 返回交点，否则 None"""
    o1 = orient(p1, p2, p3)
    o2 = orient(p1, p2, p4)
    o3 = orient(p3, p4, p1)
    o4 = orient(p3, p4, p2)
    if o1 * o2 < -EPS and o3 * o4 < -EPS:
        d1x, d1y = p2[0] - p1[0], p2[1] - p1[1]
        d2x, d2y = p4[0] - p3[0], p4[1] - p3[1]
        den = d1x * d2y - d1y * d2x
        if abs(den) < EPS:
            return None
        t = ((p3[0] - p1[0]) * d2y - (p3[1] - p1[1]) * d2x) / den
        return (p1[0] + t * d1x, p1[1] + t * d1y)
    return None


def _pt_seg_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    if L2 < EPS:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2
    t = max(0.0, min(1.0, t))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def seg_seg_dist(a, b, c, d):
    if proper_intersection(a, b, c, d) is not None:
        return 0.0
    return min(_pt_seg_dist(a, c, d), _pt_seg_dist(b, c, d),
               _pt_seg_dist(c, a, b), _pt_seg_dist(d, a, b))


def poly_dist(A, B):
    best = 1e18
    for i in range(len(A)):
        a, b = A[i], A[(i + 1) % len(A)]
        for j in range(len(B)):
            c, d = B[j], B[(j + 1) % len(B)]
            v = seg_seg_dist(a, b, c, d)
            if v < best:
                best = v
    return best


def poly_bbox(P):
    xs = [p[0] for p in P]
    ys = [p[1] for p in P]
    return min(xs), min(ys), max(xs), max(ys)


def rect_gap(a, b):
    """两 bbox 的间隙；重叠时返回负值"""
    dx = max(b[0] - a[2], a[0] - b[2])
    dy = max(b[1] - a[3], a[1] - b[3])
    if dx > 0 and dy > 0:
        return math.hypot(dx, dy)
    if dx <= 0 and dy <= 0:
        return -(min(-dx, -dy))
    return max(dx, dy)
