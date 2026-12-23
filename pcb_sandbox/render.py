# -*- coding: utf-8 -*-
"""PNG 渲染（可选依赖 matplotlib；没装则跳过不报错）。"""
from .geometry import poly_bbox


def render(placed, edges, crossing, outline, png_path, title):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Polygon as MPoly, Rectangle
    except Exception as exc:  # pragma: no cover
        return {"ok": False, "reason": "matplotlib 不可用: %s" % exc}
    fig, ax = plt.subplots(figsize=(17, 13), dpi=110)
    if outline:
        ax.add_patch(Rectangle((outline["minX"], outline["minY"]),
                               outline["maxX"] - outline["minX"], outline["maxY"] - outline["minY"],
                               fill=False, ec="black", lw=1.4))
    for c in placed:
        P = [pt for p in c["pads"] for pt in p["poly"]]
        x0, y0, x1, y1 = poly_bbox(P)
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc="#cfe2f3", ec="#9fc5e8",
                               lw=0.6, alpha=0.45, zorder=1))
        for p in c["pads"]:
            ax.add_patch(MPoly(p["poly"], closed=True, fc="#8c8c8c", ec="#555555", lw=0.4, zorder=3))
        ax.text((x0 + x1) / 2, (y0 + y1) / 2, c["des"], ha="center", va="center", fontsize=7, zorder=6)
    for e in edges:
        ax.plot([e["a"][0], e["b"][0]], [e["a"][1], e["b"][1]], color="#2f6fdd", lw=0.55, zorder=2)
    for x in crossing:
        ax.plot(x["x"], x["y"], marker="x", color="red", ms=6, mew=1.3, zorder=5)
    ax.set_aspect("equal")
    ax.set_title(title, fontsize=11)
    ax.autoscale_view()
    fig.savefig(png_path, bbox_inches="tight")
    plt.close(fig)
    return {"ok": True, "path": png_path}
