"""PDF campaign report."""
from __future__ import annotations

import time

import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

from .campaign import Campaign, param_label, run_case
from .solver import velocity_field


def pareto_front(dr, df):
    idx = []
    for i in range(len(dr)):
        if not any((dr[j] <= dr[i] and df[j] >= df[i]) and (dr[j] < dr[i] or df[j] > df[i])
                   for j in range(len(dr))):
            idx.append(i)
    return idx


def write_report(path: str, project_name: str, camp: Campaign, library: dict, cmap="viridis"):
    from ..ui import plots as P  # plotting functions only, no widgets are created
    solved = [c for c in camp.cases if c.result]
    if not solved:
        raise ValueError("The campaign has no solved cases.")
    ranked = sorted(solved, key=lambda c: c.result["Downforce_N_per_m"], reverse=True)
    best = ranked[0]
    res, asm = run_case(best, library)
    with PdfPages(path) as pdf:
        # page 1: summary table
        fig = Figure(figsize=(8.27, 11.69))
        ax = fig.add_axes([0.08, 0.05, 0.84, 0.9])
        ax.axis("off")
        lines = [f"{project_name}", f"Campaign: {camp.name}", f"Created {camp.created}, report {time.strftime('%Y-%m-%d %H:%M')}",
                 f"Sweep mode: {camp.mode}. Cases solved: {len(solved)} of {len(camp.cases)}.", ""]
        for k, v in camp.sweeps.items():
            lines.append(f"{param_label(k)}: {v}")
        ax.text(0, 1, "\n".join(lines), va="top", fontsize=10, family="sans-serif")
        keys = list(camp.sweeps)[:4]
        cols = ["Case"] + [param_label(k, False) for k in keys] + ["Downforce (N/m)", "Drag (N/m)", "DF/drag", "Status"]
        rows = []
        for c in ranked[:30]:
            r = c.result
            rows.append([c.case_id] + [f"{c.params.get(k)}" for k in keys] +
                        [f"{r['Downforce_N_per_m']:.1f}", f"{r['Drag_N_per_m']:.2f}", f"{r['L_over_D']:.1f}", r["status"]])
        tb = ax.table(cellText=rows, colLabels=cols, loc="lower center", bbox=[0, 0, 1, 0.68], cellLoc="right")
        tb.auto_set_font_size(False)
        tb.set_fontsize(7.5)
        for (i, j), cell in tb.get_celld().items():
            cell.set_linewidth(0.3)
            if i == 0:
                cell.set_text_props(weight="bold")
        ax.text(0, 0.7, "Table 1. Cases ranked by downforce (top 30).", fontsize=9)
        pdf.savefig(fig)
        # page 2: best case
        fig = Figure(figsize=(8.27, 11.69), constrained_layout=True)
        a1, a2, a3 = fig.subplots(3, 1, gridspec_kw={"height_ratios": [1, 1.1, 1.3]})
        P.plot_geometry(a1, asm)
        P.plot_cp(a2, res)
        bx = asm.bbox
        w = bx[1] - bx[0]
        X, Y, U, W = velocity_field(res, asm, (bx[0] - 0.2 * w, bx[1] + 0.35 * w), (0, bx[3] + 0.3 * w), 260, 130)
        P.plot_field(a3, X, Y, U, W, asm, "speed", res._sol["V"], 0, res.vmax, cmap, True, True, fig)
        fig.suptitle(f"Figure 1. Case {best.case_id}: geometry, surface pressure and velocity field. "
                     f"Downforce {res.downforce:.1f} N/m, drag {res.drag:.2f} N/m.", fontsize=9, x=0.02, ha="left")
        pdf.savefig(fig)
        # page 3: pareto
        fig = Figure(figsize=(8.27, 5.8), constrained_layout=True)
        ax = fig.add_subplot(111)
        dr = [c.result["Drag_N_per_m"] for c in solved]
        df = [c.result["Downforce_N_per_m"] for c in solved]
        P.plot_pareto(ax, dr, df, pareto_front(dr, df), [c.case_id for c in solved])
        fig.suptitle("Figure 2. Downforce against drag. Filled circles: non-dominated designs.",
                     fontsize=9, x=0.02, ha="left")
        pdf.savefig(fig)
