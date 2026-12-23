# -*- coding: utf-8 -*-
"""PNG 渲染（可选依赖 matplotlib；没装则跳过不报错）。

视觉语言与几何沙盘参考图一致：
- 黑框 = 板框；浅蓝框 = 器件 bbox（焊盘并集）；灰块 = 焊盘；
- 蓝色细线 = 各网络 MST 飞线；红叉 = 不同网络飞线的严格交叉点；
- 器件中心标位号，标题写 crossings / ratsnest / legal。

`render()` 出单张现状或规划图；`render_compare()` 把两个方案按同一坐标范围并排出对比图。
"""
from .geometry import poly_bbox

C_BOARD = "black"
C_COMP_FC = "#cfe2f3"
C_COMP_EC = "#9fc5e8"
C_PAD_FC = "#8c8c8c"
C_PAD_EC = "#555555"
C_RAT = "#2f6fdd"
C_X = "red"


def _import_mpl():
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.lines import Line2D
        from matplotlib.patches import Patch
        from matplotlib.patches import Polygon as MPoly
        from matplotlib.patches import Rectangle
        return plt, MPoly, Rectangle, Patch, Line2D
    except Exception as exc:  # pragma: no cover
        raise RuntimeError("matplotlib 不可用: %s" % exc)


def _bounds(panels):
    xs, ys = [], []
    for panel in panels:
        outline = panel.get("outline")
        if outline:
            xs += [outline["minX"], outline["maxX"]]
            ys += [outline["minY"], outline["maxY"]]
        for c in panel["placed"]:
            for p in c["pads"]:
                for x, y in p["poly"]:
                    xs.append(x)
                    ys.append(y)
    if not xs or not ys:
        return None
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
    margin = max(30.0, 0.025 * span)
    return min(xs) - margin, max(xs) + margin, min(ys) - margin, max(ys) + margin


def _legend_handles(Patch, Line2D):
    return [
        Patch(facecolor=C_COMP_FC, edgecolor=C_COMP_EC, alpha=0.6, label="component bbox"),
        Patch(facecolor=C_PAD_FC, edgecolor=C_PAD_EC, label="pad"),
        Line2D([0], [0], color=C_RAT, lw=0.9, label="ratsnest (MST)"),
        Line2D([0], [0], color=C_X, marker="x", ms=7, mew=1.4, ls="none", label="crossing"),
    ]


def _draw_panel(ax, panel, MPoly, Rectangle, limits):
    outline = panel.get("outline")
    if outline:
        ax.add_patch(Rectangle((outline["minX"], outline["minY"]),
                               outline["maxX"] - outline["minX"], outline["maxY"] - outline["minY"],
                               fill=False, ec=C_BOARD, lw=1.4, zorder=4))
    for c in panel["placed"]:
        pts = [pt for p in c["pads"] for pt in p["poly"]]
        if pts:
            x0, y0, x1, y1 = poly_bbox(pts)
            ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc=C_COMP_FC, ec=C_COMP_EC,
                                   lw=0.6, alpha=0.45, zorder=1))
            ax.text((x0 + x1) / 2, (y0 + y1) / 2, c["des"], ha="center", va="center",
                    fontsize=7, zorder=6)
        for p in c["pads"]:
            ax.add_patch(MPoly(p["poly"], closed=True, fc=C_PAD_FC, ec=C_PAD_EC, lw=0.4, zorder=3))
    for e in panel.get("edges", []):
        ax.plot([e["a"][0], e["b"][0]], [e["a"][1], e["b"][1]], color=C_RAT, lw=0.55, zorder=2)
    for x in panel.get("crossings", panel.get("crossing", [])):
        ax.plot(x["x"], x["y"], marker="x", color=C_X, ms=6, mew=1.3, zorder=5)
    ax.set_aspect("equal")
    ax.set_title(panel.get("title", ""), fontsize=11)
    if limits:
        ax.set_xlim(limits[0], limits[1])
        ax.set_ylim(limits[2], limits[3])
    else:
        ax.autoscale_view()


def _save(fig, png_path):
    fig.savefig(png_path, bbox_inches="tight")


def render(placed, edges, crossing, outline, png_path, title):
    """单张图：现状或某个候选排布。"""
    try:
        plt, MPoly, Rectangle, Patch, Line2D = _import_mpl()
    except RuntimeError as exc:  # pragma: no cover
        return {"ok": False, "reason": str(exc)}
    panel = {"placed": placed, "edges": edges, "crossings": crossing, "outline": outline, "title": title}
    limits = _bounds([panel])
    fig, ax = plt.subplots(figsize=(17, 13), dpi=110)
    _draw_panel(ax, panel, MPoly, Rectangle, limits)
    fig.legend(handles=_legend_handles(Patch, Line2D), loc="lower center", ncol=4,
               fontsize=8, frameon=False, bbox_to_anchor=(0.5, 0.005))
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    _save(fig, png_path)
    plt.close(fig)
    return {"ok": True, "path": png_path}


def render_compare(panels, outline, png_path, title=None):
    """并排对比图：panels = [{placed, edges, crossings, title, label?}, ...]（通常 2 个）。

    所有子图共用同一坐标范围与比例尺，直接比较交叉密度与线长。
    """
    if not panels:
        return {"ok": False, "reason": "compare 至少需要一个面板"}
    try:
        plt, MPoly, Rectangle, Patch, Line2D = _import_mpl()
    except RuntimeError as exc:  # pragma: no cover
        return {"ok": False, "reason": str(exc)}
    for panel in panels:
        panel.setdefault("outline", outline)
        panel.setdefault("edges", [])
        panel.setdefault("crossings", panel.get("crossing", []))
    limits = _bounds(panels)
    n = len(panels)
    fig, axes = plt.subplots(1, n, figsize=(12 * n, 11), dpi=110, squeeze=False, sharex=True, sharey=True)
    for i, panel in enumerate(panels):
        _draw_panel(axes[0][i], panel, MPoly, Rectangle, limits)
    if title:
        fig.suptitle(title, fontsize=15, y=0.985)
    fig.legend(handles=_legend_handles(Patch, Line2D), loc="lower center", ncol=4,
               fontsize=8, frameon=False, bbox_to_anchor=(0.5, 0.005))
    fig.tight_layout(rect=(0, 0.04, 1, 0.94 if title else 0.98))
    _save(fig, png_path)
    plt.close(fig)
    return {"ok": True, "path": png_path, "panels": n}
