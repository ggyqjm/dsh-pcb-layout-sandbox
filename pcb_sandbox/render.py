# -*- coding: utf-8 -*-
"""PNG 渲染（matplotlib 优先；缺失时用 Pillow 标准回退，纯标准库环境仍可跑指标）。

视觉语言与几何沙盘参考图一致：
- 黑框 = 板框；浅蓝框 = 器件 bbox（焊盘并集）；灰块 = 焊盘；
- 蓝色细线 = 各网络 MST 飞线；红叉 = 不同网络飞线的严格交叉点；
- 器件中心标位号，标题写 crossings / ratsnest / legal。

`render()` 出单张现状或规划图；`render_compare()` 把两个方案按同一坐标范围并排出对比图。
"""
import os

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


def _import_pil():
    try:
        from PIL import Image, ImageDraw, ImageFont
        return Image, ImageDraw, ImageFont
    except Exception as exc:  # pragma: no cover
        raise RuntimeError("matplotlib 与 Pillow 均不可用: %s" % exc)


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
    parent = os.path.dirname(os.path.abspath(png_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    fig.savefig(png_path, bbox_inches="tight")


# ---------------- Pillow 回退渲染 ----------------
def _pil_font(ImageFont, size):
    candidates = [
        os.environ.get("DSH_PCB_SANDBOX_FONT", ""),
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/PingFang.ttc",
    ]
    for path in candidates:
        if path and os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=size)
    except Exception:  # Pillow < 10
        return ImageFont.load_default()


def _pil_limits(panels):
    limits = _bounds(panels)
    if limits:
        return limits
    return 0.0, 1.0, 0.0, 1.0


def _pil_draw_panel(draw, panel, box, limits, fonts):
    ImageDraw, font_label = fonts
    x0, y0, x1, y1 = box
    xmin, xmax, ymin, ymax = limits
    w, h = max(x1 - x0, 1), max(y1 - y0, 1)
    scale = min(w / max(xmax - xmin, 1e-9), h / max(ymax - ymin, 1e-9))
    ox = (x0 + x1) / 2.0 - (xmin + xmax) / 2.0 * scale
    oy = (y0 + y1) / 2.0 + (ymin + ymax) / 2.0 * scale

    def px(pt):
        return (ox + pt[0] * scale, oy - pt[1] * scale)

    outline = panel.get("outline")
    for c in panel.get("placed", []):
        pts = [pt for p in c.get("pads", []) for pt in p.get("poly", [])]
        if not pts:
            continue
        bx0, by0, bx1, by1 = poly_bbox(pts)
        tl, br = px((bx0, by1)), px((bx1, by0))
        draw.rectangle([tl, br], fill=C_COMP_FC, outline=C_COMP_EC)
        for p in c.get("pads", []):
            poly = [px(pt) for pt in p.get("poly", [])]
            if len(poly) >= 3:
                draw.polygon(poly, fill=C_PAD_FC, outline=C_PAD_EC)
        cx, cy = px(((bx0 + bx1) / 2.0, (by0 + by1) / 2.0))
        if font_label is not None:
            draw.text((cx, cy), str(c.get("des", "")), fill="#111111", font=font_label, anchor="mm")
    for e in panel.get("edges", []):
        draw.line([px(e["a"]), px(e["b"])], fill=C_RAT, width=1)
    for x in panel.get("crossings", panel.get("crossing", [])):
        cx, cy = px((x["x"], x["y"]))
        r = 5
        draw.line([(cx - r, cy - r), (cx + r, cy + r)], fill=C_X, width=2)
        draw.line([(cx - r, cy + r), (cx + r, cy - r)], fill=C_X, width=2)
    if outline:
        tl, br = px((outline["minX"], outline["maxY"])), px((outline["maxX"], outline["minY"]))
        draw.rectangle([tl, br], outline=C_BOARD, width=2)


def _pil_legend(draw, ImageDraw, W, H, font):
    y = H - 42
    items = [
        (C_COMP_FC, C_COMP_EC, "component bbox"),
        (C_PAD_FC, C_PAD_EC, "pad"),
        (C_RAT, None, "ratsnest (MST)"),
        (C_X, None, "crossing"),
    ]
    x = 40
    for fill, edge, label in items:
        if edge is not None:
            draw.rectangle([x, y - 7, x + 16, y + 7], fill=fill, outline=edge)
        elif fill == C_RAT:
            draw.line([(x, y), (x + 18, y)], fill=fill, width=2)
        else:
            draw.line([(x + 2, y - 6), (x + 12, y + 6)], fill=fill, width=2)
            draw.line([(x + 2, y + 6), (x + 12, y - 6)], fill=fill, width=2)
        draw.text((x + 24, y), label, fill="#111111", font=font, anchor="lm")
        x += 24 + max(120, int(draw.textlength(label, font=font)) + 45)


def _render_pil_single(panel, png_path, title):
    Image, ImageDraw, ImageFont = _import_pil()
    W, H = 1700, 1250
    img = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(img)
    font_title = _pil_font(ImageFont, 22)
    font_panel = _pil_font(ImageFont, 17)
    font_label = _pil_font(ImageFont, 11)
    font_legend = _pil_font(ImageFont, 14)
    limits = _pil_limits([panel])
    draw.text((W // 2, 24), str(title or panel.get("title", "")), fill="#111111", font=font_title, anchor="mm")
    _pil_draw_panel(draw, panel, (45, 60, W - 45, H - 85), limits, (ImageDraw, font_label))
    _pil_legend(draw, ImageDraw, W, H, font_legend)
    parent = os.path.dirname(os.path.abspath(png_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    img.save(png_path, format="PNG")
    return {"ok": True, "path": png_path, "renderer": "pillow"}


def _render_pil_compare(panels, outline, png_path, title):
    Image, ImageDraw, ImageFont = _import_pil()
    n = len(panels)
    W, H = max(2200, 1150 * n), 1200
    img = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(img)
    font_title = _pil_font(ImageFont, 22)
    font_panel = _pil_font(ImageFont, 17)
    font_label = _pil_font(ImageFont, 11)
    font_legend = _pil_font(ImageFont, 14)
    limits = _pil_limits(panels)
    if title:
        draw.text((W // 2, 24), str(title), fill="#111111", font=font_title, anchor="mm")
    pad = 30
    panel_w = (W - pad * (n + 1)) / max(n, 1)
    for i, panel in enumerate(panels):
        x0 = pad + i * (panel_w + pad)
        x1 = x0 + panel_w
        draw.text(((x0 + x1) / 2, 56), str(panel.get("title", "")), fill="#111111", font=font_panel, anchor="mm")
        _pil_draw_panel(draw, panel, (x0 + 20, 82, x1 - 20, H - 85), limits, (ImageDraw, font_label))
    _pil_legend(draw, ImageDraw, W, H, font_legend)
    parent = os.path.dirname(os.path.abspath(png_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    img.save(png_path, format="PNG")
    return {"ok": True, "path": png_path, "renderer": "pillow", "panels": n}


def render(placed, edges, crossing, outline, png_path, title):
    """单张图：现状或某个候选排布。matplotlib 不可用时自动用 Pillow。"""
    panel = {"placed": placed, "edges": edges, "crossings": crossing, "outline": outline, "title": title}
    try:
        plt, MPoly, Rectangle, Patch, Line2D = _import_mpl()
    except RuntimeError as exc:  # pragma: no cover
        try:
            return _render_pil_single(panel, png_path, title)
        except RuntimeError as exc2:
            return {"ok": False, "reason": "%s；%s" % (exc, exc2)}
    limits = _bounds([panel])
    fig, ax = plt.subplots(figsize=(17, 13), dpi=110)
    _draw_panel(ax, panel, MPoly, Rectangle, limits)
    fig.legend(handles=_legend_handles(Patch, Line2D), loc="lower center", ncol=4,
               fontsize=8, frameon=False, bbox_to_anchor=(0.5, 0.005))
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    _save(fig, png_path)
    plt.close(fig)
    return {"ok": True, "path": png_path, "renderer": "matplotlib"}


def render_compare(panels, outline, png_path, title=None):
    """并排对比图：panels = [{placed, edges, crossings, title, label?}, ...]（通常 2 个）。

    所有子图共用同一坐标范围与比例尺，直接比较交叉密度与线长。
    """
    if not panels:
        return {"ok": False, "reason": "compare 至少需要一个面板"}
    for panel in panels:
        panel.setdefault("outline", outline)
        panel.setdefault("edges", [])
        panel.setdefault("crossings", panel.get("crossing", []))
    try:
        plt, MPoly, Rectangle, Patch, Line2D = _import_mpl()
    except RuntimeError as exc:  # pragma: no cover
        try:
            return _render_pil_compare(panels, outline, png_path, title)
        except RuntimeError as exc2:
            return {"ok": False, "reason": "%s；%s" % (exc, exc2)}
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
    return {"ok": True, "path": png_path, "renderer": "matplotlib", "panels": n}
