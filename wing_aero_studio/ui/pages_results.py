"""Run monitor, Results and Compare pages."""
from __future__ import annotations

import time

import numpy as np
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTableWidget, QTableWidgetItem,
                               QHeaderView, QAbstractItemView, QComboBox, QCheckBox, QTabWidget, QProgressBar,
                               QPlainTextEdit, QFileDialog, QMessageBox, QApplication, QGridLayout, QListWidget,
                               QListWidgetItem, QGroupBox, QFormLayout)

from ..core.campaign import run_case, export_csv, export_geometry, param_label
from ..core.geometry import WingSpec, build_assembly
from ..core.solver import solve, velocity_field
from ..core.report import write_report, pareto_front
from . import theme as T
from .plots import (Canvas, plot_geometry, plot_cp, plot_field, plot_bl, plot_trend, plot_pareto, plot_map,
                    tidy, label_end)
from .widgets import label, button, NumItem, PageHeader, fmt

STATUS_COL = {"Attached": T.OK, "Partly separated": T.WARN, "TE separation": T.WARN, "Separated": T.BAD}
METRICS = [("Downforce_N_per_m", "Downforce (N/m)", 1), ("Drag_N_per_m", "Drag (N/m)", 2),
           ("L_over_D", "Downforce/drag", 1), ("CL", "CL", 3), ("CD", "CD", 4), ("CM", "CM", 3),
           ("Cp_min", "Cp min", 2)]


# =============================================================== worker
class RunWorker(QThread):
    started_case = Signal(str, str)
    done_case = Signal(str, str, dict)
    failed_case = Signal(str, str, str)
    idle = Signal()

    def __init__(self, state):
        super().__init__()
        self.state = state
        self.queue: list[tuple[str, str]] = []
        self.paused = False
        self.stopped = False

    def enqueue(self, cid, ids):
        self.queue.extend((cid, i) for i in ids)
        self.stopped = False
        if not self.isRunning():
            self.start()

    def stop(self):
        self.queue.clear()
        self.stopped = True

    def run(self):
        lib = self.state.library
        while self.queue and not self.stopped:
            while self.paused and not self.stopped:
                self.msleep(100)
            if not self.queue:
                break
            cid, case_id = self.queue.pop(0)
            camp = self.state.project.campaigns.get(cid) if self.state.project else None
            case = next((c for c in camp.cases if c.case_id == case_id), None) if camp else None
            if case is None:
                continue
            self.started_case.emit(cid, case_id)
            try:
                res, _ = run_case(case, lib)
                self.done_case.emit(cid, case_id, res.summary())
            except Exception as exc:
                self.failed_case.emit(cid, case_id, str(exc))
        self.idle.emit()


# =============================================================== run page
class RunPage(QWidget):
    def __init__(self, state, win):
        super().__init__()
        self.state, self.win = state, win
        self.cid, self.t0, self.n = None, None, 0
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        hdr = PageHeader("Run")
        self.pause_btn = hdr.add(button("Pause", self.pause, "pause"))
        hdr.add(button("Stop", self.stop, "stop"))
        hdr.add(button("Open results", lambda: self.win.show_results(self.cid), "chart"))
        v.addWidget(hdr)
        body = QVBoxLayout()
        body.setContentsMargins(12, 4, 12, 10)
        top = QGridLayout()
        self.lbl = {}
        for i, (k, t) in enumerate([("name", "Campaign"), ("state", "State"), ("done", "Solved"),
                                    ("sep", "Separated"), ("fail", "Failed"), ("eta", "Time remaining")]):
            top.addWidget(label(t, "Muted"), 0, i)
            self.lbl[k] = label("", "Value")
            top.addWidget(self.lbl[k], 1, i)
        body.addLayout(top)
        self.bar = QProgressBar()
        body.addWidget(self.bar)
        sp = QSplitter(Qt.Horizontal)
        self.live = QTableWidget(0, 5)
        self.live.setHorizontalHeaderLabels(["Case", "Downforce (N/m)", "Drag (N/m)", "Downforce/drag", "Status"])
        self.live.verticalHeader().setVisible(False)
        self.live.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.live.setEditTriggers(QAbstractItemView.NoEditTriggers)
        sp.addWidget(self.live)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setStyleSheet("font-family: Consolas, 'Courier New', monospace;")
        sp.addWidget(self.log)
        sp.setSizes([700, 500])
        body.addWidget(sp, 1)
        v.addLayout(body, 1)
        w = win.worker
        w.started_case.connect(self.on_start)
        w.done_case.connect(self.on_done)
        w.failed_case.connect(self.on_fail)
        w.idle.connect(self.on_idle)

    def track(self, cid):
        self.cid, self.t0, self.n = cid, time.perf_counter(), 0
        self.live.setRowCount(0)
        c = self.state.project.campaigns[cid]
        self.lbl["name"].setText(c.name)
        self.write(f"Started {c.name}, {len(c.cases)} cases")
        self.refresh()

    def write(self, t):
        self.log.appendPlainText(f"{time.strftime('%H:%M:%S')}  {t}")

    def on_start(self, cid, case_id):
        if cid != self.cid:
            self.track(cid)
        self.lbl["state"].setText("Running")

    def on_done(self, cid, case_id, s):
        camp = self.state.project.campaigns[cid]
        case = next(c for c in camp.cases if c.case_id == case_id)
        case.result, case.status = s, s["status"]
        self.n += 1
        self.state.dirty = True
        r = self.live.rowCount()
        self.live.insertRow(r)
        for j, val in enumerate([case_id, fmt(s["Downforce_N_per_m"], 1), fmt(s["Drag_N_per_m"], 2),
                                 fmt(s["L_over_D"], 1), s["status"]]):
            it = QTableWidgetItem(val)
            if j:
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if j == 4:
                it.setForeground(QColor(STATUS_COL.get(val, T.BAD)))
            self.live.setItem(r, j, it)
        self.live.scrollToBottom()
        self.refresh()

    def on_fail(self, cid, case_id, msg):
        camp = self.state.project.campaigns[cid]
        case = next(c for c in camp.cases if c.case_id == case_id)
        case.status = "Failed"
        self.write(f"{case_id} failed: {msg}")
        self.refresh()

    def on_idle(self):
        self.refresh()
        if self.cid and self.state.project and self.cid in self.state.project.campaigns:
            c = self.state.project.campaigns[self.cid]
            self.write(f"Finished. {c.n_done} solved.")
            self.lbl["state"].setText("Stopped" if self.win.worker.stopped else "Finished")
            self.state.mark_dirty()
            self.state.emit("campaigns")
            self.win.status("Run finished")

    def refresh(self):
        if not self.cid or not self.state.project or self.cid not in self.state.project.campaigns:
            return
        c = self.state.project.campaigns[self.cid]
        n = len(c.cases)
        done = c.n_done
        fail = sum(1 for x in c.cases if x.status == "Failed")
        sep = sum(1 for x in c.cases if x.result and x.result["status"] == "Separated")
        self.lbl["done"].setText(f"{done} of {n}")
        self.lbl["sep"].setText(str(sep))
        self.lbl["fail"].setText(str(fail))
        self.bar.setMaximum(max(n, 1))
        self.bar.setValue(done + fail)
        rem = sum(1 for q in self.win.worker.queue if q[0] == self.cid)
        if self.n:
            per = (time.perf_counter() - self.t0) / self.n
            self.lbl["eta"].setText(f"{per * rem:.0f} s")

    def pause(self):
        w = self.win.worker
        w.paused = not w.paused
        self.pause_btn.setText("Resume" if w.paused else "Pause")
        self.lbl["state"].setText("Paused" if w.paused else "Running")

    def stop(self):
        self.win.worker.stop()
        self.write("Stopped by user. Solved cases are kept.")


# =============================================================== results
class ResultsPage(QWidget):
    def __init__(self, state, win):
        super().__init__()
        self.state, self.win = state, win
        self.camp = None
        self.cur = None
        self.cache = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        hdr = PageHeader("Results")
        self.combo = QComboBox()
        self.combo.setMinimumWidth(280)
        self.combo.currentIndexChanged.connect(self.load)
        hdr.add(self.combo)
        self.hide_sep = QCheckBox("Hide separated")
        self.hide_sep.toggled.connect(self.fill)
        hdr.add(self.hide_sep)
        hdr.add(button("Use as baseline", self.use_baseline, "baseline"))
        hdr.add(button("Export CSV", self.export_csv, "export"))
        hdr.add(button("Report", self.export_report, "report"))
        hdr.add(button("Delete", self.delete, "trash"))
        v.addWidget(hdr)
        sp = QSplitter(Qt.Vertical)
        self.table = QTableWidget(0, 0)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self.select)
        sp.addWidget(self.table)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.summary = QTableWidget(0, 2)
        self.summary.horizontalHeader().setVisible(False)
        self.summary.verticalHeader().setVisible(False)
        self.summary.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.summary.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.summary.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.c_geo, self.c_cp, self.c_bl, self.c_conv = Canvas(), Canvas(), Canvas(), Canvas()
        # field tab
        fw = QWidget()
        fl = QVBoxLayout(fw)
        fl.setContentsMargins(0, 4, 0, 0)
        row = QHBoxLayout()
        row.setContentsMargins(8, 0, 8, 0)
        self.field = QComboBox()
        self.field.addItems(["Velocity magnitude", "Pressure coefficient", "Streamwise velocity", "Vertical velocity"])
        self.field.currentIndexChanged.connect(self.draw_field)
        self.stream = QCheckBox("Streamlines")
        self.iso = QCheckBox("Contour lines")
        for cb, key in ((self.stream, "streamlines"), (self.iso, "isolines")):
            cb.setChecked(bool(state.options.get(key, True)))
            cb.toggled.connect(self.draw_field)
        self.cmap = QComboBox()
        self.cmap.addItems(["viridis", "cividis", "magma", "turbo", "RdBu_r", "Greys"])
        self.cmap.setCurrentText(state.options.get("colormap", "viridis"))
        self.cmap.currentIndexChanged.connect(self.draw_field)
        for w in (label("Quantity"), self.field, self.stream, self.iso, label("Colour map"), self.cmap):
            row.addWidget(w)
        row.addStretch(1)
        fl.addLayout(row)
        self.c_field = Canvas()
        fl.addWidget(self.c_field, 1)
        # trends tab
        tw = QWidget()
        tl = QVBoxLayout(tw)
        tl.setContentsMargins(0, 4, 0, 0)
        row = QHBoxLayout()
        row.setContentsMargins(8, 0, 8, 0)
        self.tx, self.ty, self.tg, self.tagg = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        self.tagg.addItems(["Best value", "Mean", "Baseline value"])
        for t, cb in (("Horizontal", self.tx), ("Vertical", self.ty), ("Series", self.tg),
                      ("Other parameters", self.tagg)):
            row.addWidget(label(t))
            row.addWidget(cb)
            cb.currentIndexChanged.connect(self.draw_trend)
        row.addStretch(1)
        tl.addLayout(row)
        self.c_trend = Canvas()
        tl.addWidget(self.c_trend, 1)
        # map tab
        mw = QWidget()
        ml = QVBoxLayout(mw)
        ml.setContentsMargins(0, 4, 0, 0)
        row = QHBoxLayout()
        row.setContentsMargins(8, 0, 8, 0)
        self.mx, self.my, self.mz = QComboBox(), QComboBox(), QComboBox()
        for t, cb in (("Horizontal", self.mx), ("Vertical", self.my), ("Quantity", self.mz)):
            row.addWidget(label(t))
            row.addWidget(cb)
            cb.currentIndexChanged.connect(self.draw_map)
        row.addStretch(1)
        ml.addLayout(row)
        self.c_map = Canvas()
        ml.addWidget(self.c_map, 1)
        self.c_pareto = Canvas()
        # panel study
        pw = QWidget()
        pl = QVBoxLayout(pw)
        pl.setContentsMargins(0, 4, 0, 0)
        row = QHBoxLayout()
        row.setContentsMargins(8, 0, 8, 0)
        row.addWidget(button("Run panel study", self.panel_study, "play"))
        row.addWidget(label("Solves the selected case with 60 to 320 panels per element.", "Muted"))
        row.addStretch(1)
        pl.addLayout(row)
        self.c_panel = Canvas()
        pl.addWidget(self.c_panel, 1)
        for w, t in ((self.summary, "Summary"), (self.c_geo, "Geometry"), (self.c_cp, "Pressure"),
                     (fw, "Flow field"), (self.c_bl, "Boundary layer"), (self.c_conv, "Convergence"),
                     (tw, "Trends"), (mw, "Response map"), (self.c_pareto, "Downforce and drag"),
                     (pw, "Panel study")):
            self.tabs.addTab(w, t)
        self.tabs.currentChanged.connect(self.draw_tab)
        sp.addWidget(self.tabs)
        sp.setSizes([280, 560])
        body = QVBoxLayout()
        body.setContentsMargins(12, 0, 12, 10)
        body.addWidget(sp)
        v.addLayout(body, 1)
        state.on("project", self.refresh)
        state.on("campaigns", self.refresh)

    # ------------------------------------------------------------ data
    def refresh(self):
        cur = self.combo.currentData()
        self.combo.blockSignals(True)
        self.combo.clear()
        if self.state.project:
            for c in sorted(self.state.project.campaigns.values(), key=lambda c: c.created, reverse=True):
                self.combo.addItem(f"{c.name}  ({c.n_done}/{len(c.cases)})", c.campaign_id)
        i = self.combo.findData(cur)
        self.combo.setCurrentIndex(max(i, 0))
        self.combo.blockSignals(False)
        self.load()

    def open(self, cid):
        i = self.combo.findData(cid)
        if i >= 0:
            self.combo.setCurrentIndex(i)
            self.load()

    def load(self, *_):
        self.camp = self.state.project.campaigns.get(self.combo.currentData()) if self.state.project else None
        self.cache.clear()
        self.fill()
        self.fill_combos()

    def rows(self):
        if not self.camp:
            return []
        return [c for c in self.camp.cases if c.result and
                (not self.hide_sep.isChecked() or c.result["status"] != "Separated")]

    def fill(self, *_):
        self.table.setSortingEnabled(False)
        self.table.clear()
        rows = self.rows()
        if not self.camp:
            self.table.setRowCount(0)
            self.table.setColumnCount(0)
            for c in (self.c_geo, self.c_cp, self.c_bl, self.c_field, self.c_trend):
                c.message("No results yet. Run a sweep or the baseline.")
            return
        keys = list(self.camp.sweeps)
        els = [k[:-3] for k in (rows[0].result if rows else {}) if k.endswith("_CL") and k != "CL"]
        cols = ["Case"] + [param_label(k) for k in keys] + [m[1] for m in METRICS] + [f"{e} CL" for e in els] + ["Status"]
        self.table.setColumnCount(len(cols))
        self.table.setHorizontalHeaderLabels(cols)
        self.table.setRowCount(len(rows))
        for r, c in enumerate(rows):
            it = QTableWidgetItem(c.case_id)
            it.setData(Qt.UserRole, c.case_id)
            self.table.setItem(r, 0, it)
            j = 1
            for k in keys:
                self.table.setItem(r, j, NumItem(c.params.get(k), None))
                j += 1
            for key, _, d in METRICS:
                self.table.setItem(r, j, NumItem(c.result.get(key), d))
                j += 1
            for e in els:
                self.table.setItem(r, j, NumItem(c.result.get(f"{e}_CL"), 3))
                j += 1
            st = QTableWidgetItem(c.result["status"])
            st.setForeground(QColor(STATUS_COL.get(c.result["status"], T.BAD)))
            self.table.setItem(r, j, st)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.setSortingEnabled(True)
        self.table.sortItems(1 + len(keys), Qt.DescendingOrder)
        if rows:
            self.table.selectRow(0)
        else:
            self.cur = None

    def select(self):
        it = self.table.selectedItems()
        if not it or not self.camp:
            return
        cid = self.table.item(it[0].row(), 0).data(Qt.UserRole)
        case = next(c for c in self.camp.cases if c.case_id == cid)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            res, asm = run_case(case, self.state.library)
            self.cur = (case, res, asm)
        except Exception as exc:
            self.cur = None
            self.win.status(f"Case could not be loaded: {exc}")
        finally:
            QApplication.restoreOverrideCursor()
        self.draw_tab(self.tabs.currentIndex())

    # ------------------------------------------------------------ tabs
    def draw_tab(self, idx):
        name = self.tabs.tabText(idx)
        if name in ("Trends",):
            return self.draw_trend()
        if name == "Response map":
            return self.draw_map()
        if name == "Downforce and drag":
            return self.draw_pareto()
        if not self.cur:
            return
        case, res, asm = self.cur
        if name == "Summary":
            self.draw_summary()
        elif name == "Geometry":
            plot_geometry(self.c_geo.clear()[0], asm)
            self.c_geo.caption.setText(f"Case {case.case_id}. Assembly in the ground frame.")
            self.c_geo.draw()
        elif name == "Pressure":
            plot_cp(self.c_cp.clear()[0], res)
            self.c_cp.caption.setText(f"Case {case.case_id}. Surface pressure coefficient on each element, "
                                      f"negative upwards.")
            self.c_cp.draw()
        elif name == "Flow field":
            self.draw_field()
        elif name == "Boundary layer":
            a, b = self.c_bl.clear(2, 1, sharex=True)
            plot_bl(a, b, res)
            self.c_bl.caption.setText("Solid lines: suction side, facing the ground. Dashed lines: pressure "
                                      "side. Open circle: transition. Filled circle: turbulent separation.")
            self.c_bl.draw()
        elif name == "Convergence":
            ax = self.c_conv.clear()[0]
            h = [-x for x in res.history]
            ax.plot(range(1, len(h) + 1), h, "-o", color="black", mfc="black", ms=5)
            ax.set_xlabel("Viscous coupling iteration")
            ax.set_ylabel("Downforce coefficient, -CL")
            tidy(ax, box=0.6)
            self.c_conv.caption.setText(f"Case {case.case_id}. Coupling "
                                        f"{'converged' if res.coupled else 'did not converge'} after "
                                        f"{res.iterations} iterations (limit: change below 0.2 %).")
            self.c_conv.draw()

    def draw_summary(self):
        case, res, asm = self.cur
        spec = WingSpec.from_dict(case.spec)
        rows = [("Case", case.case_id), ("Status", res.status),
                ("Downforce", f"{res.downforce:,.1f} N/m"), ("Drag", f"{res.drag:,.2f} N/m"),
                ("Downforce/drag", fmt(res.efficiency, 1)),
                (f"Downforce over {spec.span:g} m span", f"{res.downforce * spec.span:,.1f} N"),
                ("Lift coefficient, CL", fmt(res.cl, 4)), ("Drag coefficient, CD", fmt(res.cd, 4)),
                ("Pitching moment coefficient, CM", fmt(res.cm, 4)), ("Minimum Cp", fmt(res.cp_min, 2)),
                ("Peak surface speed", f"{res.vmax:.2f} m/s"), ("Reynolds number", f"{res.re:,.0f}"),
                ("Envelope", "Pass" if asm.envelope_ok else "; ".join(asm.envelope_msgs)),
                ("Viscous coupling", f"{'converged' if res.coupled else 'not converged'}, {res.iterations} iterations"),
                ("Panels", str(res.n_panels)), ("Solve time", f"{res.solve_time * 1000:.0f} ms")]
        for e in res.elements:
            sep = [f"{s.sep_fraction * 100:.0f} %" for s in (e.upper, e.lower) if s and s.x_sep is not None]
            rows.append((f"{e.name}", f"CL {e.cl:.3f}, CD {e.cd_v:.4f}" + (f", separated over {', '.join(sep)}" if sep else "")))
        for w in res.warnings:
            rows.append(("Note", w))
        self.summary.setRowCount(len(rows))
        for i, (k, v) in enumerate(rows):
            a = QTableWidgetItem(k)
            b = QTableWidgetItem(v)
            if k == "Status":
                b.setForeground(QColor(STATUS_COL.get(v, T.BAD)))
            self.summary.setItem(i, 0, a)
            self.summary.setItem(i, 1, b)

    def field_data(self, case, res, asm, camp_id=None):
        key = (camp_id or (self.camp.campaign_id if self.camp else ""), case.case_id)
        if key not in self.cache:
            bx = asm.bbox
            w = bx[1] - bx[0]
            xl = (bx[0] - 0.22 * w, bx[1] + 0.38 * w)
            yl = (0.0, bx[3] + 0.32 * w)
            nx = int(self.state.options.get("field_resolution", 320))
            ny = max(int(nx * (yl[1] - yl[0]) / (xl[1] - xl[0])), 60)
            self.cache[key] = velocity_field(res, asm, xl, yl, nx, ny)
            if len(self.cache) > 10:
                self.cache.pop(next(iter(self.cache)))
        return self.cache[key]

    def draw_field(self, *_):
        if not self.cur:
            return
        case, res, asm = self.cur
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            X, Y, U, W = self.field_data(case, res, asm)
            fld = ["speed", "cp", "u", "v"][self.field.currentIndex()]
            lim = {"speed": (0.0, res.vmax), "cp": (res.cp_min, 1.0)}.get(fld, (None, None))
            ax = self.c_field.clear()[0]
            plot_field(ax, X, Y, U, W, asm, fld, res._sol["V"], lim[0], lim[1], self.cmap.currentText(),
                       self.stream.isChecked(), self.iso.isChecked(), self.c_field.fig)
            self.c_field.caption.setText(f"Case {case.case_id}. {self.field.currentText()} around the wing "
                                         f"with the moving ground. Colour limits follow the surface extremes.")
            self.c_field.draw()
        finally:
            QApplication.restoreOverrideCursor()

    # ------------------------------------------------------------ campaign plots
    def fill_combos(self):
        for cb in (self.tx, self.ty, self.tg, self.mx, self.my, self.mz):
            cb.blockSignals(True)
            cb.clear()
        if self.camp:
            num = [k for k in self.camp.sweeps if not k.endswith(".profile")]
            for k in num:
                self.tx.addItem(param_label(k), k)
                self.mx.addItem(param_label(k), k)
                self.my.addItem(param_label(k), k)
            self.tg.addItem("None", None)
            for k in self.camp.sweeps:
                self.tg.addItem(param_label(k), k)
            for key, lab, _ in METRICS:
                self.ty.addItem(lab, key)
                self.mz.addItem(lab, key)
            if len(num) > 1:
                self.tg.setCurrentIndex(2)
                self.my.setCurrentIndex(1)
        for cb in (self.tx, self.ty, self.tg, self.mx, self.my, self.mz):
            cb.blockSignals(False)

    def draw_trend(self, *_):
        xk, yk, gk = self.tx.currentData(), self.ty.currentData(), self.tg.currentData()
        if not self.camp or not xk:
            self.c_trend.message("Sweep at least one numeric parameter to plot trends.")
            return
        others = [k for k in self.camp.sweeps if k not in (xk, gk)]
        base = WingSpec.from_dict(self.camp.baseline)
        from ..core.campaign import get_param
        mode = self.tagg.currentText()
        cells = {}
        for c in self.rows():
            if mode == "Baseline value" and any(c.params.get(k) != get_param(base, k) for k in others):
                continue
            g = c.params.get(gk) if gk and gk != xk else None
            x = c.params.get(xk)
            if x is None:
                continue
            cells.setdefault((g, x), []).append((c.result.get(yk), c.result["status"] != "Separated"))
        groups = {}
        for (g, x), vals in cells.items():
            ys = [v[0] for v in vals]
            if mode == "Mean":
                y, ok = float(np.mean(ys)), all(v[1] for v in vals)
            else:
                i = int(np.argmax(ys)) if yk != "Drag_N_per_m" else int(np.argmin(ys))
                y, ok = ys[i], vals[i][1]
            groups.setdefault(g, []).append((x, y, ok))
        if not groups:
            self.c_trend.message("No cases match. Choose another option for the other parameters.")
            return
        if len(groups) > 7:
            keep = sorted(groups, key=lambda g: str(g))
            keep = [keep[i] for i in np.linspace(0, len(keep) - 1, 7).astype(int)]
            groups = {g: groups[g] for g in keep}
        data = []
        for g in sorted(groups, key=lambda g: (isinstance(g, str), g if g is not None else 0)):
            pts = sorted(groups[g])
            lab = "" if g is None else (fmt(g, None) if isinstance(g, (int, float)) else str(g))
            data.append((lab, [p[0] for p in pts], [p[1] for p in pts], [p[2] for p in pts]))
        ax = self.c_trend.clear()[0]
        plot_trend(ax, data, self.tx.currentText(), self.ty.currentText())
        cap = f"{self.ty.currentText()} against {self.tx.currentText().lower()}"
        if gk and gk != xk:
            cap += f"; curves are labelled with {self.tg.currentText().lower()}"
        if others:
            cap += {"Best value": "; best result over the other swept parameters",
                    "Mean": "; mean over the other swept parameters",
                    "Baseline value": "; other parameters at their baseline values"}[mode]
        self.c_trend.caption.setText(cap + ". Crossed markers: separated flow predicted.")
        self.c_trend.draw()

    def draw_map(self, *_):
        xk, yk, zk = self.mx.currentData(), self.my.currentData(), self.mz.currentData()
        if not self.camp or not xk or not yk or xk == yk:
            self.c_map.message("Choose two different swept parameters.")
            return
        rows = self.rows()
        xs = sorted({c.params.get(xk) for c in rows if c.params.get(xk) is not None})
        ys = sorted({c.params.get(yk) for c in rows if c.params.get(yk) is not None})
        if len(xs) < 2 or len(ys) < 2 or len(xs) * len(ys) > 40000:
            self.c_map.message("A response map needs a full-factorial sweep of both parameters.")
            return
        Z = np.full((len(ys), len(xs)), np.nan)
        cnt = np.zeros_like(Z)
        for c in rows:
            try:
                i, j = ys.index(c.params.get(yk)), xs.index(c.params.get(xk))
            except ValueError:
                continue
            v = c.result.get(zk)
            Z[i, j] = v if np.isnan(Z[i, j]) else max(Z[i, j], v)
        if np.isnan(Z).any():
            from scipy.interpolate import griddata
            ok = ~np.isnan(Z)
            if ok.sum() < 4:
                self.c_map.message("Not enough solved cases for a map.")
                return
            XX, YY = np.meshgrid(xs, ys)
            Z = griddata((XX[ok], YY[ok]), Z[ok], (XX, YY), method="nearest")
        ax = self.c_map.clear()[0]
        plot_map(ax, np.array(xs), np.array(ys), Z, self.mx.currentText(), self.my.currentText(),
                 self.mz.currentText(), self.c_map.fig, self.cmap.currentText())
        self.c_map.caption.setText(f"{self.mz.currentText()} over {self.mx.currentText().lower()} and "
                                   f"{self.my.currentText().lower()}. Dots: solved cases (best value where "
                                   "other parameters vary). Large circle: maximum.")
        self.c_map.draw()

    def draw_pareto(self):
        rows = self.rows()
        if len(rows) < 2:
            self.c_pareto.message("At least two solved cases are needed.")
            return
        dr = [c.result["Drag_N_per_m"] for c in rows]
        df = [c.result["Downforce_N_per_m"] for c in rows]
        f = pareto_front(dr, df)
        plot_pareto(self.c_pareto.clear()[0], dr, df, f, [c.case_id for c in rows])
        self.c_pareto.caption.setText(f"Downforce against drag for {len(rows)} cases. Filled circles joined by "
                                      f"the line: the {len(f)} designs that no other case beats on both.")
        self.c_pareto.draw()

    def panel_study(self):
        if not self.cur:
            return
        case = self.cur[0]
        levels = [60, 90, 120, 160, 220, 320]
        df, dr = [], []
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for n in levels:
                s = WingSpec.from_dict(case.spec)
                s.panels_per_element = n
                r = solve(build_assembly(s, self.state.library), s)
                df.append(r.downforce)
                dr.append(r.drag)
                QApplication.processEvents()
        finally:
            QApplication.restoreOverrideCursor()
        a, b = self.c_panel.clear(1, 2)
        for ax, vals, lab in ((a, df, "Downforce (N/m)"), (b, dr, "Drag (N/m)")):
            ax.plot(levels, vals, "-o", color="black", mfc="black", ms=5)
            for x, y in zip(levels, vals):
                ax.annotate(f"{(y - vals[-1]) / abs(vals[-1]) * 100:+.1f} %", (x, y), xytext=(0, 7),
                            textcoords="offset points", ha="center", fontsize=8)
            ax.set_xlabel("Panels per element")
            ax.set_ylabel(lab)
            tidy(ax, box=0.75)
        self.c_panel.caption.setText(f"Case {case.case_id}. Labels give the change from the finest level "
                                     f"(320 panels per element).")
        self.c_panel.draw()

    # ------------------------------------------------------------ actions
    def use_baseline(self):
        if self.cur:
            self.state.snapshot()
            self.state.project.baseline = WingSpec.from_dict(self.cur[0].spec)
            self.state.mark_dirty()
            self.state.emit("baseline")
            self.win.status(f"Case {self.cur[0].case_id} is now the baseline")

    def export_csv(self):
        if self.camp:
            p, _ = QFileDialog.getSaveFileName(self, "Export results", f"{self.camp.name}.csv", "CSV file (*.csv)")
            if p:
                export_csv(self.camp, p)
                self.win.status(f"Results exported to {p}")

    def export_report(self):
        if not self.camp:
            return
        p, _ = QFileDialog.getSaveFileName(self, "Export report", f"{self.camp.name}.pdf", "PDF (*.pdf)")
        if p:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                write_report(p, self.state.project.name, self.camp, self.state.library, self.cmap.currentText())
                self.win.status(f"Report saved to {p}")
            except Exception as exc:
                QMessageBox.warning(self, "Report", str(exc))
            finally:
                QApplication.restoreOverrideCursor()

    def delete(self):
        if self.camp and QMessageBox.question(self, "Delete", f"Delete {self.camp.name} and its results?") \
                == QMessageBox.Yes:
            del self.state.project.campaigns[self.camp.campaign_id]
            self.state.mark_dirty()
            self.state.emit("campaigns")


# =============================================================== compare
class ComparePage(QWidget):
    def __init__(self, state, win):
        super().__init__()
        self.state, self.win = state, win
        self.items = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        hdr = PageHeader("Compare")
        self.pick = QComboBox()
        self.pick.setMinimumWidth(340)
        hdr.add(self.pick)
        hdr.add(button("Add", self.add, "add"))
        hdr.add(button("Remove", self.remove, "remove"))
        hdr.add(button("Clear", self.clear, "trash"))
        v.addWidget(hdr)
        sp = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(12, 0, 6, 10)
        self.list = QListWidget()
        self.list.setMaximumHeight(130)
        lv.addWidget(self.list)
        self.delta = QTableWidget(0, 0)
        self.delta.verticalHeader().setVisible(False)
        self.delta.setEditTriggers(QAbstractItemView.NoEditTriggers)
        lv.addWidget(self.delta, 1)
        sp.addWidget(left)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.c_cp, self.c_field, self.c_geo = Canvas(), Canvas(), Canvas()
        fw = QWidget()
        fl = QVBoxLayout(fw)
        fl.setContentsMargins(0, 4, 0, 0)
        row = QHBoxLayout()
        row.setContentsMargins(8, 0, 8, 0)
        self.fq = QComboBox()
        self.fq.addItems(["Velocity magnitude", "Pressure coefficient"])
        self.fq.currentIndexChanged.connect(self.draw)
        self.shared = QCheckBox("Same colour limits")
        self.shared.setChecked(True)
        self.shared.toggled.connect(self.draw)
        row.addWidget(self.fq)
        row.addWidget(self.shared)
        row.addStretch(1)
        fl.addLayout(row)
        fl.addWidget(self.c_field, 1)
        self.tabs.addTab(self.c_cp, "Pressure")
        self.tabs.addTab(fw, "Flow field")
        self.tabs.addTab(self.c_geo, "Geometry")
        self.tabs.currentChanged.connect(self.draw)
        sp.addWidget(self.tabs)
        sp.setSizes([480, 900])
        v.addWidget(sp, 1)
        state.on("project", self.refresh)
        state.on("campaigns", self.refresh)

    def refresh(self):
        self.pick.clear()
        if not self.state.project:
            self.items = []
            return
        for c in self.state.project.campaigns.values():
            for case in c.cases:
                if case.result:
                    self.pick.addItem(f"{c.name} / {case.case_id}   {case.result['Downforce_N_per_m']:.0f} N/m",
                                      (c.campaign_id, case.case_id))
        valid = {(c.campaign_id, x.case_id) for c in self.state.project.campaigns.values() for x in c.cases if x.result}
        self.items = [i for i in self.items if i[0] in valid]
        self.update_list()

    def add(self):
        d = self.pick.currentData()
        if not d or any(i[0] == d for i in self.items) or len(self.items) >= 4:
            if len(self.items) >= 4:
                self.win.status("Up to four cases can be compared")
            return
        camp = self.state.project.campaigns[d[0]]
        case = next(c for c in camp.cases if c.case_id == d[1])
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            res, asm = run_case(case, self.state.library)
        finally:
            QApplication.restoreOverrideCursor()
        self.items.append((d, camp, case, res, asm))
        self.update_list()

    def remove(self):
        r = self.list.currentRow()
        if r >= 0:
            self.items.pop(r)
            self.update_list()

    def clear(self):
        self.items = []
        self.update_list()

    def update_list(self):
        self.list.clear()
        for k, (d, camp, case, *_x) in enumerate(self.items):
            self.list.addItem(f"{'ABCD'[k]}   {camp.name} / {case.case_id}")
        n = len(self.items)
        rows = [("Downforce (N/m)", lambda r: r.downforce, 1), ("Drag (N/m)", lambda r: r.drag, 2),
                ("Downforce/drag", lambda r: r.efficiency, 1), ("CL", lambda r: r.cl, 3),
                ("CD", lambda r: r.cd, 4), ("Cp min", lambda r: r.cp_min, 2), ("Status", lambda r: r.status, 0)]
        self.delta.clear()
        self.delta.setColumnCount(1 + 2 * max(n - 1, 0) + (1 if n else 0))
        heads = ["Quantity"] + (["A"] if n else [])
        for k in range(1, n):
            heads += ["ABCD"[k], f"{'ABCD'[k]} against A (%)"]
        self.delta.setHorizontalHeaderLabels(heads)
        self.delta.setRowCount(len(rows) if n else 0)
        for i, (lab, f, d) in enumerate(rows if n else []):
            self.delta.setItem(i, 0, QTableWidgetItem(lab))
            a = f(self.items[0][3])
            self.delta.setItem(i, 1, NumItem(a, d) if d else QTableWidgetItem(a))
            for k in range(1, n):
                b = f(self.items[k][3])
                self.delta.setItem(i, 2 * k, NumItem(b, d) if d else QTableWidgetItem(b))
                if d:
                    self.delta.setItem(i, 2 * k + 1, NumItem((b - a) / abs(a) * 100 if a else 0.0, 1))
        self.delta.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.draw()

    def draw(self, *_):
        if not self.items:
            for c in (self.c_cp, self.c_field, self.c_geo):
                c.message("Add cases to compare.")
            return
        t = self.tabs.tabText(self.tabs.currentIndex())
        if t == "Pressure":
            ax = self.c_cp.clear()[0]
            for k, (_, _, case, res, _a) in enumerate(self.items):
                plot_cp(ax, res, ls=["-", "--", ":", "-."][k], lw=1.3, tag="ABCD"[k], label_elements=(k == 0))
            self.c_cp.caption.setText("Surface pressure coefficient. " + "; ".join(
                f"{'ABCD'[k]} {['solid', 'dashed', 'dotted', 'dash-dot'][k]}" for k in range(len(self.items))) + ".")
            self.c_cp.draw()
        elif t == "Geometry":
            axs = self.c_geo.clear(len(self.items), 1)
            for k, (ax, it) in enumerate(zip(axs, self.items)):
                plot_geometry(ax, it[4], show_env=True)
                ax.set_title("ABCD"[k], loc="left", fontweight="bold")
            self.c_geo.caption.setText("Assemblies in the ground frame.")
            self.c_geo.draw()
        else:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                rp = self.win.pages["results"]
                fld = "speed" if self.fq.currentIndex() == 0 else "cp"
                data = [rp.field_data(case, res, asm, d[0]) for (d, _c, case, res, asm) in self.items]
                lims = [((0.0, r.vmax) if fld == "speed" else (r.cp_min, 1.0)) for (_d, _c, _x, r, _a) in self.items]
                if self.shared.isChecked():
                    lo, hi = min(l[0] for l in lims), max(l[1] for l in lims)
                    lims = [(lo, hi)] * len(lims)
                n = len(self.items)
                axs = self.c_field.clear(n if n <= 2 else 2, 1 if n <= 2 else 2)
                for k, (ax, (d, _c, case, res, asm), f, lim) in enumerate(zip(axs, self.items, data, lims)):
                    plot_field(ax, *f, asm, fld, res._sol["V"], lim[0], lim[1], self.state.options["colormap"],
                               False, True, self.c_field.fig,
                               colorbar=(not self.shared.isChecked()) or k == n - 1)
                    ax.set_title("ABCD"[k], loc="left", fontweight="bold")
                for ax in axs[n:]:
                    ax.axis("off")
                self.c_field.caption.setText("Flow fields " + ("with the same colour limits." if self.shared.isChecked()
                                                               else "with individual colour limits."))
                self.c_field.draw()
            finally:
                QApplication.restoreOverrideCursor()
