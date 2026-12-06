"""Optimizer page: best airfoils, gaps and overlaps from the online database."""
from __future__ import annotations

import time
import uuid

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTableWidget, QTableWidgetItem,
                               QHeaderView, QAbstractItemView, QComboBox, QCheckBox, QGroupBox, QFormLayout,
                               QProgressBar, QPlainTextEdit, QMessageBox, QSpinBox, QTabWidget, QScrollArea)

from ..core import optimizer as O
from ..core.campaign import Campaign, CaseDef, element_name
from ..core.geometry import WingSpec, build_assembly
from . import theme as T
from .plots import Canvas, plot_geometry
from .widgets import label, button, NumEdit, NumItem, PageHeader, fmt


class OptWorker(QThread):
    progress = Signal(str, int, int)
    log = Signal(str)
    done = Signal(object, str)

    def __init__(self, spec, lib, db, cfg):
        super().__init__()
        self.spec, self.lib, self.db, self.cfg = spec, lib, db, cfg
        self.cancel = False

    def run(self):
        try:
            r = O.run(self.spec, self.lib, self.db, self.cfg,
                      lambda s, a, b: self.progress.emit(s, a, b), lambda: self.cancel,
                      lambda s: self.log.emit(s))
            self.done.emit(r, "" if r else "Stopped.")
        except Exception as exc:
            self.done.emit(None, str(exc))


class OptimizerPage(QWidget):
    def __init__(self, state, win):
        super().__init__()
        self.state, self.win = state, win
        self.worker = None
        self.report = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        hdr = PageHeader("Optimizer")
        self.start_btn = hdr.add(button("Start", self.start, "play", True))
        self.stop_btn = hdr.add(button("Stop", self.stop, "stop"))
        self.stop_btn.setEnabled(False)
        hdr.add(button("Apply to baseline", self.apply, "baseline"))
        hdr.add(button("Send designs to Results", self.to_results, "chart"))
        v.addWidget(hdr)
        sp = QSplitter(Qt.Horizontal)
        # ---------------- settings
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(12, 4, 6, 10)
        self.db_lbl = label("", "Muted", True)
        lv.addWidget(self.db_lbl)
        g = QGroupBox("Elements to optimise")
        self.el_box = QVBoxLayout(g)
        lv.addWidget(g)
        g = QGroupBox("Objective")
        f = QFormLayout(g)
        self.obj = QComboBox()
        self.obj.addItems(O.OBJECTIVES)
        f.addRow(self.obj)
        self.drag_lim = NumEdit(0, 1e4, 20, 1, 1)
        self.target = NumEdit(0, 1e5, 500, 0, 10)
        f.addRow("Drag limit (N/m)", self.drag_lim)
        f.addRow("Target downforce (N/m)", self.target)
        self.allow_sep = QCheckBox("Accept designs with separated flow")
        f.addRow(self.allow_sep)
        lv.addWidget(g)
        g = QGroupBox("Airfoil candidates")
        f = QFormLayout(g)
        self.tc = (NumEdit(0, 60, 6, 1, 0.5), NumEdit(0, 60, 20, 1, 0.5))
        self.cb = (NumEdit(-10, 30, 0, 1, 0.5), NumEdit(-10, 30, 15, 1, 0.5))
        for lab, pair in (("Thickness from / to (%)", self.tc), ("Camber from / to (%)", self.cb)):
            h = QHBoxLayout()
            for e in pair:
                e.setMaximumWidth(70)
                e.valueChanged.connect(self.update_count)
                h.addWidget(e)
            f.addRow(lab, h)
        from ..core.database import SOURCES
        self.src_checks = {}
        sb = QVBoxLayout()
        for s in SOURCES:
            cb = QCheckBox(s)
            cb.setChecked(True)
            cb.toggled.connect(self.update_count)
            self.src_checks[s] = cb
            sb.addWidget(cb)
        f.addRow("Sources", sb)
        self.cap = QSpinBox()
        self.cap.setRange(0, 5000)
        self.cap.setSpecialValueText("All")
        self.cap.valueChanged.connect(self.update_count)
        f.addRow("Limit candidates", self.cap)
        self.count = label("", "Muted")
        f.addRow(self.count)
        lv.addWidget(g)
        g = QGroupBox("Search")
        f = QFormLayout(g)
        self.win_a = NumEdit(0, 15, 3, 1, 0.5)
        f.addRow("Screening angle window (deg)", self.win_a)
        self.top = QSpinBox()
        self.top.setRange(1, 20)
        self.top.setValue(5)
        f.addRow("Designs to refine", self.top)
        self.refine = QCheckBox("Refine flap angle, gap and overlap")
        self.refine.setChecked(True)
        f.addRow(self.refine)
        self.gap = (NumEdit(0, 200, 4, 1, 0.5), NumEdit(0, 200, 25, 1, 0.5))
        self.ovl = (NumEdit(-100, 300, -5, 1, 0.5), NumEdit(-100, 300, 30, 1, 0.5))
        for lab, pair in (("Gap from / to (mm)", self.gap), ("Overlap from / to (mm)", self.ovl)):
            h = QHBoxLayout()
            for e in pair:
                e.setMaximumWidth(70)
                h.addWidget(e)
            f.addRow(lab, h)
        self.ang_r = NumEdit(0, 30, 8, 1, 0.5)
        f.addRow("Flap angle range, ± (deg)", self.ang_r)
        self.sp_panels = QSpinBox()
        self.sp_panels.setRange(40, 200)
        self.sp_panels.setValue(70)
        f.addRow("Panels per element, screening", self.sp_panels)
        lv.addWidget(g)
        lv.addStretch(1)
        scroll.setWidget(left)
        sp.addWidget(scroll)
        # ---------------- output
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(6, 4, 12, 10)
        self.bar = QProgressBar()
        rv.addWidget(self.bar)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        dw = QWidget()
        dl = QVBoxLayout(dw)
        dl.setContentsMargins(0, 4, 0, 0)
        self.designs = QTableWidget(0, 0)
        self.designs.verticalHeader().setVisible(False)
        self.designs.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.designs.setSelectionMode(QAbstractItemView.SingleSelection)
        self.designs.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.designs.itemSelectionChanged.connect(self.preview)
        dl.addWidget(self.designs, 1)
        self.canvas = Canvas(toolbar=False)
        self.canvas.setMinimumHeight(240)
        dl.addWidget(self.canvas, 1)
        self.tabs.addTab(dw, "Best designs")
        sw = QWidget()
        sl = QVBoxLayout(sw)
        sl.setContentsMargins(0, 4, 0, 0)
        self.scr_el = QComboBox()
        self.scr_el.currentIndexChanged.connect(self.fill_screening)
        sl.addWidget(self.scr_el)
        self.scr = QTableWidget(0, 0)
        self.scr.verticalHeader().setVisible(False)
        self.scr.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.scr.setSortingEnabled(True)
        sl.addWidget(self.scr, 1)
        self.tabs.addTab(sw, "Airfoil ranking")
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setStyleSheet("font-family: Consolas, 'Courier New', monospace;")
        self.tabs.addTab(self.log, "Log")
        rv.addWidget(self.tabs, 1)
        sp.addWidget(right)
        sp.setSizes([400, 960])
        v.addWidget(sp, 1)
        state.on("project", self.load)
        state.on("baseline", self.build_elements)

    def showEvent(self, e):
        self.update_count()
        super().showEvent(e)

    def load(self):
        self.build_elements()
        self.report = self.state.project.optimizations[-1] if self.state.project and self.state.project.optimizations else None
        self.show_report()

    def build_elements(self):
        while self.el_box.count():
            w = self.el_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.el_checks = []
        if not self.state.project:
            return
        for i, e in enumerate(self.state.project.baseline.elements):
            cb = QCheckBox(f"{element_name(i)}  (now {e.profile})")
            cb.setChecked(i == 0)
            self.el_box.addWidget(cb)
            self.el_checks.append(cb)

    def update_count(self, *_):
        db = self.state.db
        if not len(db):
            self.db_lbl.setText("The airfoil database is empty. Fill it in Profiles, Airfoil database, "
                                "before running the optimizer.")
            self.count.setText("")
            return
        n = len(db.filter(self.tc[0].value() / 100, self.tc[1].value() / 100,
                          self.cb[0].value() / 100, self.cb[1].value() / 100, sources=set(self.sources())))
        if self.cap.value():
            n = min(n, self.cap.value())
        self.db_lbl.setText(f"{len(db):,} airfoils in the database.")
        els = max(1, sum(c.isChecked() for c in getattr(self, "el_checks", [])))
        evals = n * els * (1 if self.win_a.value() == 0 else 3)
        lo, hi = evals * 0.035, evals * 0.07
        span = f"{lo:.0f} to {hi:.0f} s" if hi < 120 else f"{lo / 60:.0f} to {hi / 60:.0f} min"
        self.count.setText(f"{n:,} candidates, about {span} of screening")

    def sources(self):
        return [s for s, cb in getattr(self, "src_checks", {}).items() if cb.isChecked()]

    def cfg(self):
        els = [i for i, c in enumerate(self.el_checks) if c.isChecked()]
        return O.OptimizerConfig(
            elements=els, objective=self.obj.currentText(), drag_limit=self.drag_lim.value(),
            target_downforce=self.target.value(), tc_min=self.tc[0].value() / 100, tc_max=self.tc[1].value() / 100,
            camber_min=self.cb[0].value() / 100, camber_max=self.cb[1].value() / 100,
            allow_separated=self.allow_sep.isChecked(), angle_window=self.win_a.value(),
            screen_panels=self.sp_panels.value(), final_panels=self.state.project.baseline.panels_per_element,
            top_n=self.top.value(), refine=self.refine.isChecked(),
            gap_range=(self.gap[0].value(), self.gap[1].value()),
            overlap_range=(self.ovl[0].value(), self.ovl[1].value()), angle_range=self.ang_r.value(),
            max_candidates=self.cap.value(), sources=self.sources())

    def start(self):
        if not len(self.state.db):
            QMessageBox.information(self, "Optimizer", "Fill the airfoil database first (Profiles, "
                                                       "Airfoil database).")
            return
        cfg = self.cfg()
        if not cfg.elements:
            QMessageBox.information(self, "Optimizer", "Select at least one element.")
            return
        self.log.clear()
        self.log.appendPlainText(f"{time.strftime('%H:%M:%S')}  Started: {cfg.objective}")
        spec = self.state.apply_options(self.state.project.baseline.copy())
        self.worker = OptWorker(spec, self.state.library, self.state.db, cfg)
        self.worker.progress.connect(self.on_progress)
        self.worker.log.connect(lambda s: self.log.appendPlainText(f"{time.strftime('%H:%M:%S')}  {s}"))
        self.worker.done.connect(self.on_done)
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.t0 = time.perf_counter()
        self.worker.start()

    def stop(self):
        if self.worker:
            self.worker.cancel = True

    def on_progress(self, s, a, b):
        self.bar.setMaximum(max(b, 1))
        self.bar.setValue(a)
        self.bar.setFormat(f"{s}   {a} / {b}")
        self.win.status(s)

    def on_done(self, rep, err):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        if err:
            self.log.appendPlainText(f"{time.strftime('%H:%M:%S')}  {err}")
            if rep is None and err != "Stopped.":
                QMessageBox.warning(self, "Optimizer", err)
            return
        for n in rep["used_profiles"]:
            if n not in self.state.library and n in self.state.db.index:
                self.state.project.profiles[n] = self.state.db.get(n)
        self.state.project.optimizations.append(rep)
        self.report = rep
        self.state.mark_dirty()
        self.state.emit("library")
        self.log.appendPlainText(f"{time.strftime('%H:%M:%S')}  Finished in {rep['elapsed'] / 60:.1f} min, "
                                 f"{len(rep['designs'])} designs")
        self.show_report()
        self.win.status("Optimization finished")

    def show_report(self):
        rep = self.report
        self.designs.clear()
        self.designs.setRowCount(0)
        self.scr_el.blockSignals(True)
        self.scr_el.clear()
        if not rep:
            self.designs.setColumnCount(0)
            self.canvas.message("No optimisation has been run in this project.")
            self.scr_el.blockSignals(False)
            return
        ne = len(rep["designs"][0]["profiles"]) if rep["designs"] else 0
        cols = ["Rank", "Downforce (N/m)", "Drag (N/m)", "Downforce/drag", "Status"]
        for i in range(ne):
            cols += [f"{element_name(i)} profile", f"{element_name(i)} angle (deg)"]
            if i:
                cols += [f"{element_name(i)} gap (mm)", f"{element_name(i)} overlap (mm)"]
        self.designs.setColumnCount(len(cols))
        self.designs.setHorizontalHeaderLabels(cols)
        self.designs.setRowCount(len(rep["designs"]))
        for r, d in enumerate(rep["designs"]):
            vals = [r + 1, d["downforce"], d["drag"], d["efficiency"], d["status"]]
            for i in range(ne):
                vals += [d["profiles"][i], d["angles"][i]]
                if i:
                    vals += [d["gaps"][i], d["overlaps"][i]]
            for j, v in enumerate(vals):
                it = NumItem(v, 0 if j == 0 else 2)
                if j == 4:
                    it.setForeground(QColor({"Attached": T.OK, "Partly separated": T.WARN, "TE separation": T.WARN}.get(v, T.BAD)))
                self.designs.setItem(r, j, it)
        self.designs.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        for k in rep["screening"]:
            self.scr_el.addItem(element_name(int(k)), k)
        self.scr_el.blockSignals(False)
        self.fill_screening()
        if rep["designs"]:
            self.designs.selectRow(0)

    def fill_screening(self, *_):
        k = self.scr_el.currentData()
        rows = self.report["screening"].get(k, []) if self.report and k is not None else []
        cols = ["Rank", "Profile", "Thickness (%)", "Camber (%)", "Best angle (deg)", "Downforce (N/m)",
                "Drag (N/m)", "Status"]
        self.scr.setSortingEnabled(False)
        self.scr.setColumnCount(len(cols))
        self.scr.setHorizontalHeaderLabels(cols)
        self.scr.setRowCount(len(rows))
        for r, c in enumerate(rows):
            for j, v in enumerate([r + 1, c["profile"], c["tc"] * 100, c["camber"] * 100, c["angle"],
                                   c["downforce"], c["drag"], c["status"]]):
                self.scr.setItem(r, j, NumItem(v, 0 if j == 0 else 2))
        self.scr.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.scr.setSortingEnabled(True)

    def selected(self):
        r = self.designs.currentRow()
        if not self.report or r < 0:
            return None
        rank = int(self.designs.item(r, 0)._v) - 1
        return self.report["designs"][rank]

    def preview(self):
        d = self.selected()
        if not d:
            return
        try:
            asm = build_assembly(WingSpec.from_dict(d["spec"]), self.state.library, n_panels=90)
        except Exception as exc:
            self.canvas.message(str(exc))
            return
        plot_geometry(self.canvas.clear()[0], asm)
        self.canvas.caption.setText("Selected design: " + ", ".join(d["profiles"]) +
                                    f". Downforce {d['downforce']:.1f} N/m, drag {d['drag']:.2f} N/m.")
        self.canvas.draw()

    def apply(self):
        d = self.selected()
        if d:
            self.state.snapshot()
            self.state.project.baseline = WingSpec.from_dict(d["spec"])
            self.state.mark_dirty()
            self.state.emit("baseline")
            self.win.status("Design applied to the baseline")

    def to_results(self):
        if not self.report or not self.report["designs"]:
            return
        camp = Campaign(uuid.uuid4().hex[:8], f"Optimizer {self.report['created']}", time.strftime("%Y-%m-%d %H:%M"),
                        self.state.project.baseline.to_dict(), {}, "Optimizer", kind="optimizer")
        for i, d in enumerate(self.report["designs"], 1):
            camp.cases.append(CaseDef(f"D{i:02d}", {}, d["spec"]))
        self.win.start_campaign(camp)
