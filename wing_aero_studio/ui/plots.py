"""Figures in a publication style.

Rules followed (Gustavii, How to Write and Illustrate a Scientific Paper, ch. 5):
curves heavier than the axes, outward ticks, separated axes, few ticks on a 1-2-5 basis,
axis labels parallel to the axes with units in parentheses, curves labelled directly
instead of with a key, open and filled circles to tell series apart, no grid, no 3D.
"""
from __future__ import annotations

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from matplotlib.patches import Polygon, Rectangle
from matplotlib.ticker import MaxNLocator
from PySide6.QtCore import Qt, QSize
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel

from . import theme as T

STEPS = [1, 2, 2.5, 5, 10]


class Canvas(QWidget):
    """Figure with a slim toolbar and a caption line underneath (as in a paper)."""

    def __init__(self, parent=None, toolbar=True):
        super().__init__(parent)
        self.fig = Figure(figsize=(6, 4), dpi=100, constrained_layout=True)
        self.fig.get_layout_engine().set(w_pad=0.08, h_pad=0.08)
        self.canvas = FigureCanvasQTAgg(self.fig)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        if toolbar:
            from .icons import icon, TOOLBAR_MAP, TOOLBAR_TIPS
            tb = NavigationToolbar2QT(self.canvas, self)
            tb.setIconSize(QSize(18, 18))
            for a in tb.actions():
                if a.text() in ("Subplots", "Customize"):
                    tb.removeAction(a)
                elif a.text() in TOOLBAR_MAP:
                    a.setIcon(icon(TOOLBAR_MAP[a.text()], "#424242", 18))
                    a.setToolTip(TOOLBAR_TIPS[a.text()])
            tb.setStyleSheet("QToolBar { border: none; }")
            lay.addWidget(tb)
        lay.addWidget(self.canvas, 1)
        self.caption = QLabel("")
        self.caption.setObjectName("Caption")
        self.caption.setWordWrap(True)
        lay.addWidget(self.caption)
        self.ax = self.fig.add_subplot(111)

    def clear(self, nrows=1, ncols=1, **kw):
        self.fig.clear()
        axs = self.fig.subplots(nrows, ncols, squeeze=False, **kw)
        self.axes = list(axs.ravel())
        self.ax = self.axes[0]
        return self.axes

    def message(self, text):
        self.fig.clear()
        self.ax = self.fig.add_subplot(111)
        self.ax.axis("off")
        self.ax.text(0.5, 0.5, text, ha="center", va="center", color=T.MUTED, transform=self.ax.transAxes)
        self.caption.setText("")
        self.draw()

    def draw(self):
        self.canvas.draw_idle()


# ------------------------------------------------------------------ helpers
def tidy(ax, offset=True, nx=6, ny=6, box=None):
    if offset:
        ax.spines["left"].set_position(("outward", 6))
        ax.spines["bottom"].set_position(("outward", 6))
    ax.xaxis.set_major_locator(MaxNLocator(nx, steps=STEPS))
    ax.yaxis.set_major_locator(MaxNLocator(ny, steps=STEPS))
    if box:
        ax.set_box_aspect(box)


def ground(ax, x0, x1, z=2):
    ax.add_patch(Rectangle((x0, -400), x1 - x0, 400, fc="white", ec="#8a8a8a", hatch="////", lw=0.0, zorder=z))
    ax.axhline(0, color="black", lw=1.4, zorder=z + 1)


def label_end(ax, x, y, text, dx=4, dy=0, ha="left", color="black"):
    ax.annotate(text, (x, y), xytext=(dx, dy), textcoords="offset points", va="center", ha=ha,
                fontsize=8.5, color=color, clip_on=False)


def series_style(i):
    return dict(color="black", ls=T.LINE_STYLES[i % 4], marker=T.MARKERS[i % 7],
                mfc="black" if T.MARKER_FILLED[i % 7] else "white", mec="black", ms=5, mew=1.0)


# ------------------------------------------------------------------ geometry
def plot_geometry(ax, asm, show_env=True, labels=True, fill="#d4d4d4"):
    for g in asm.elements:
        ax.add_patch(Polygon(np.c_[g.x, g.y], closed=True, fc=fill, ec="black", lw=1.0, zorder=3))
        if labels:
            i = int(np.argmin(g.y))
            ax.annotate(g.name, (float(np.mean(g.x)), g.y[i]), xytext=(0, -5), textcoords="offset points",
                        ha="center", va="top", fontsize=8.5, zorder=6)
    x0, x1, y0, y1 = asm.envelope
    if show_env:
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec="#7a7a7a", ls=(0, (4, 3)), lw=0.8))
        ax.annotate("Envelope", (x1, y1), xytext=(-3, -3), textcoords="offset points", ha="right", va="top",
                    fontsize=8, color="#555555")
    bx = asm.bbox
    xmin, xmax = min(bx[0], x0) - 30, max(bx[1], x1) + 30
    ground(ax, xmin - 1e3, xmax + 1e3)
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(-14, max(bx[3], y1) + 25)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    tidy(ax)


# ------------------------------------------------------------------ pressure
def plot_cp(ax, res, ls="-", lw=1.4, tag=None, label_elements=True):
    for e in res.elements:
        x = np.r_[e.xc, e.xc[:1]]
        y = np.r_[e.cp, e.cp[:1]]
        ax.plot(x, y, color="black", ls=ls, lw=lw)
        if label_elements:
            i = int(np.argmin(e.cp))
            ax.annotate(e.name, (e.xc[i], e.cp[i]), xytext=(0, 8), textcoords="offset points",
                        ha="center", fontsize=8.5)
    if tag:
        e = res.elements[0]
        i = int(np.argmin(e.cp))
        ax.annotate(tag, (e.xc[i], e.cp[i]), xytext=(-10, -2), textcoords="offset points", ha="right",
                    fontsize=8.5)
    if not ax.yaxis_inverted():
        ax.invert_yaxis()
    ax.axhline(0, color="#9a9a9a", lw=0.6, zorder=0)
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("Pressure coefficient, Cp")
    tidy(ax)


# ------------------------------------------------------------------ flow field
def plot_field(ax, X, Y, U, W, asm, field="speed", V=1.0, vmin=None, vmax=None, cmap="viridis",
               streamlines=True, isolines=True, fig=None, colorbar=True):
    spd = np.ma.sqrt(U ** 2 + W ** 2)
    if field == "speed":
        Z, lab = spd, "Velocity magnitude (m/s)"
    elif field == "cp":
        Z, lab = 1 - (spd / V) ** 2, "Pressure coefficient, Cp"
    elif field == "u":
        Z, lab = U, "Streamwise velocity, u (m/s)"
    else:
        Z, lab = W, "Vertical velocity, v (m/s)"
    vmin = float(Z.min()) if vmin is None else vmin
    vmax = float(Z.max()) if vmax is None else vmax
    if vmax <= vmin:
        vmax = vmin + 1e-6
    levels = np.linspace(vmin, vmax, 65)
    cs = ax.contourf(X, Y, np.ma.clip(Z, vmin, vmax), levels=levels, cmap=cmap, extend="neither",
                     antialiased=True)
    for c in getattr(cs, "collections", []):
        c.set_edgecolor("face")
        c.set_linewidth(0.15)
    if isolines:
        il = MaxNLocator(8, steps=STEPS).tick_values(vmin, vmax)[1:-1]
        ax.contour(X, Y, np.ma.clip(Z, vmin, vmax), levels=il, colors="black", linewidths=0.4, alpha=0.5)
    if streamlines:
        try:
            ys = np.linspace(Y.min() + 4, Y.max() - 4, 22)
            seeds = np.c_[np.full_like(ys, X.min() + 1), ys]
            ax.streamplot(X[0], Y[:, 0], U.filled(np.nan), W.filled(np.nan), color=(1, 1, 1, 0.75),
                          start_points=seeds, density=4, linewidth=0.55, arrowstyle="-",
                          broken_streamlines=False)
        except Exception:
            pass
    for g in asm.elements:
        ax.add_patch(Polygon(np.c_[g.x, g.y], closed=True, fc="white", ec="black", lw=0.8, zorder=5))
    ground(ax, X.min(), X.max(), 6)
    ax.set_xlim(X.min(), X.max())
    ax.set_ylim(-8, Y.max())
    ax.set_aspect("equal")
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    tidy(ax, offset=False)
    if colorbar and fig is not None:
        cb = fig.colorbar(cs, ax=ax, orientation="horizontal", fraction=0.06, pad=0.08, aspect=45)
        cb.set_label(lab)
        cb.locator = MaxNLocator(7, steps=STEPS)
        cb.update_ticks()
        cb.outline.set_linewidth(0.6)
    return cs


# ------------------------------------------------------------------ boundary layer
def plot_bl(axH, axCf, res):
    for e in res.elements:
        for sb, ls in ((e.upper, "-"), (e.lower, "--")):
            if sb is None:
                continue
            axH.plot(sb.x, sb.H, color="black", ls=ls, lw=1.2)
            axCf.plot(sb.x, sb.cf * 1000, color="black", ls=ls, lw=1.2)
            if sb.x_tr is not None:
                axH.plot([sb.x_tr], [np.interp(sb.x_tr, sb.x, sb.H)], "o", mfc="white", mec="black", ms=5, zorder=4)
            if sb.x_sep is not None:
                axH.plot([sb.x_sep], [np.interp(sb.x_sep, sb.x, sb.H)], "o", mfc="black", mec="black", ms=5, zorder=4)
        axH.annotate(e.name, (e.upper.x[0] if e.upper else e.xc[0], 1.25), fontsize=8.5)
    axH.axhline(2.4, color="#7a7a7a", lw=0.7, ls=(0, (4, 3)))
    axH.annotate("Separation limit, H = 2.4", (axH.get_xlim()[1], 2.4), xytext=(-2, 4),
                 textcoords="offset points", ha="right", fontsize=8, color="#555555")
    axH.set_ylim(1.0, 3.6)
    axH.set_ylabel("Shape factor, H")
    axCf.set_ylabel("Skin friction, 1000 Cf")
    axCf.set_xlabel("x (mm)")
    allcf = np.concatenate([s.cf for e in res.elements for s in (e.upper, e.lower) if s is not None] or [np.zeros(1)])
    top = float(np.percentile(allcf * 1000, 92)) * 1.6 if allcf.size else 10
    axCf.set_ylim(0, max(top, 1.0))
    tidy(axH)
    tidy(axCf)


# ------------------------------------------------------------------ trends
def plot_trend(ax, groups, xlabel, ylabel):
    """groups: list of (label, xs, ys, ok_flags)."""
    for i, (lab, xs, ys, oks) in enumerate(groups):
        st = series_style(i)
        ax.plot(xs, ys, color="black", ls=st["ls"] if len(groups) > 4 else "-", lw=1.3, zorder=2)
        for x, y, ok in zip(xs, ys, oks):
            ax.plot(x, y, marker=st["marker"], ms=5.5, mec="black", mew=1.0,
                    mfc=st["mfc"] if ok else "#ffffff", ls="none", zorder=3)
            if not ok:
                ax.plot(x, y, marker="x", ms=4, color="#666666", ls="none", zorder=4)
        if lab and len(xs):
            label_end(ax, xs[-1], ys[-1], lab)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    tidy(ax, box=0.72)


def plot_pareto(ax, dr, df, front_idx, labels=None):
    ax.plot(dr, df, "o", mfc="white", mec="#7a7a7a", ms=5, ls="none")
    f = sorted(front_idx, key=lambda i: dr[i])
    ax.plot([dr[i] for i in f], [df[i] for i in f], "-o", color="black", mfc="black", ms=5.5, lw=1.4)
    if labels:
        for i in f[:: max(1, len(f) // 6)]:
            ax.annotate(labels[i], (dr[i], df[i]), xytext=(5, -3), textcoords="offset points", fontsize=8)
    ax.set_xlabel("Drag (N/m)")
    ax.set_ylabel("Downforce (N/m)")
    tidy(ax, box=0.72)


def plot_map(ax, xs, ys, Z, xlabel, ylabel, zlabel, fig, cmap="viridis"):
    X, Y = np.meshgrid(xs, ys)
    cs = ax.contourf(X, Y, Z, levels=40, cmap=cmap)
    il = MaxNLocator(8, steps=STEPS).tick_values(np.nanmin(Z), np.nanmax(Z))
    cl = ax.contour(X, Y, Z, levels=il, colors="black", linewidths=0.6)
    ax.clabel(cl, fmt="%g", fontsize=7.5)
    ax.plot(X.ravel(), Y.ravel(), ".", color="white", ms=2.5, mec="black", mew=0.3)
    i, j = np.unravel_index(np.nanargmax(Z), Z.shape)
    ax.plot(xs[j], ys[i], "o", mfc="white", mec="black", ms=8, mew=1.4)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    tidy(ax, offset=False)
    cb = fig.colorbar(cs, ax=ax, fraction=0.05, pad=0.03)
    cb.set_label(zlabel)
    cb.locator = MaxNLocator(7, steps=STEPS)
    cb.update_ticks()
    cb.outline.set_linewidth(0.6)
