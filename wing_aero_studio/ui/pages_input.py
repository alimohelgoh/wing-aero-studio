"""Profiles, Geometry and Sweep pages."""
from __future__ import annotations

import os
import time

import numpy as np
from PySide6.QtCore import Qt, QTimer, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QListWidget, QListWidgetItem,
                               QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QComboBox,
                               QLineEdit, QGroupBox, QGridLayout, QFileDialog, QMessageBox, QInputDialog,
                               QTabWidget, QProgressBar, QApplication, QSpinBox, QCheckBox, QFormLayout)

from ..core.airfoil import naca4, load_dat
from ..core.geometry import ElementSpec, build_assembly
from ..core.campaign import (all_param_keys, param_label, get_param, parse_sweep, expand_campaign,
                             SWEEP_MODES, export_geometry, element_name)
from . import theme as T
from .plots import Canvas, plot_geometry, tidy
from .widgets import label, button, NumEdit, NumItem, PageHeader, fmt


# =============================================================== profiles
class DbWorker(QThread):
    """Runs a database job: job(progress, cancelled) -> result."""
    progress = Signal(str, int, int)
    done = Signal(object, str)

    def __init__(self, job):
        super().__init__()
        self.job, self.cancel = job, False

    def run(self):
        try:
            r = self.job(lambda s, a, b: self.progress.emit(s, int(a), int(b or 1)), lambda: self.cancel)
            self.done.emit(r, "")
        except Exception as exc:
            self.done.emit(None, str(exc))


class ProfilesPage(QWidget):
    def __init__(self, state, win):
        super().__init__()
        self.state, self.win = state, win
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        hdr = PageHeader("Profiles")
        v.addWidget(hdr)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        v.addWidget(self.tabs, 1)
        self.tabs.addTab(self._project_tab(), "Project profiles")
        self.tabs.addTab(self._db_tab(), "Airfoil database")
        self.tabs.addTab(self._search_tab(), "Search online")
        self.worker = None
        state.on("project", self.refresh)
        state.on("library", self.refresh)
        QTimer.singleShot(1500, self.ensure_naca)

    # ---------------------------------------------------------- project tab
    def _project_tab(self):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(12, 10, 12, 10)
        left = QVBoxLayout()
        row = QHBoxLayout()
        row.addWidget(button("Import", self.import_files, "import"))
        row.addWidget(button("NACA 4-digit", self.add_naca, "add"))
        row.addWidget(button("Remove", self.remove, "trash"))
        row.addStretch(1)
        left.addLayout(row)
        self.list = QListWidget()
        self.list.setMinimumWidth(240)
        self.list.currentItemChanged.connect(self.preview)
        left.addWidget(self.list, 1)
        h.addLayout(left)
        right = QVBoxLayout()
        self.info = QTableWidget(0, 2)
        self.info.horizontalHeader().setVisible(False)
        self.info.verticalHeader().setVisible(False)
        self.info.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.info.setMaximumHeight(120)
        self.info.setEditTriggers(QAbstractItemView.NoEditTriggers)
        right.addWidget(self.info)
        self.canvas = Canvas()
        right.addWidget(self.canvas, 1)
        h.addLayout(right, 1)
        return w

    def refresh(self):
        if not self.state.project:
            return
        cur = self.list.currentItem().text() if self.list.currentItem() else None
        self.list.clear()
        for name in sorted(self.state.library):
            it = QListWidgetItem(name)
            self.list.addItem(it)
            if name == cur:
                self.list.setCurrentItem(it)
        if not self.list.currentItem() and self.list.count():
            self.list.setCurrentRow(0)
        self.refresh_db()

    def _draw_profile(self, a, canvas):
        ax = canvas.clear()[0]
        ax.plot(a.x, a.y, color="black", lw=1.4)
        xu, yu, xl, yl = a.surfaces()
        xs = np.linspace(0, 1, 200)
        yc = 0.5 * (np.interp(xs, xu, yu) + np.interp(xs, xl, yl))
        ax.plot(xs, yc, color="black", lw=0.8, ls=(0, (4, 3)))
        ax.set_aspect("equal")
        lo, hi = float(np.min(a.y)), float(np.max(a.y))
        mid = 0.5 * (lo + hi)
        half = max(0.5 * (hi - lo) + 0.03, 0.12)
        ax.set_ylim(mid - half, mid + half)
        ax.set_xlim(-0.02, 1.02)
        ax.set_xlabel("x/c")
        ax.set_ylabel("y/c")
        tidy(ax, ny=4)
        canvas.caption.setText(f"{a.name}. Maximum thickness {a.max_thickness * 100:.1f} % of chord, "
                               f"maximum camber {a.max_camber * 100:.1f} %. Dashed line: camber line.")
        canvas.draw()

    def preview(self, item, _=None):
        if not item or item.text() not in self.state.library:
            return
        a = self.state.library[item.text()]
        rows = [("Name", a.name), ("Source", a.source), ("Points", str(len(a.x))),
                ("Maximum thickness", f"{a.max_thickness * 100:.2f} %"),
                ("Maximum camber", f"{a.max_camber * 100:.2f} %")]
        self.info.setRowCount(len(rows))
        for i, (k, val) in enumerate(rows):
            self.info.setItem(i, 0, QTableWidgetItem(k))
            self.info.setItem(i, 1, QTableWidgetItem(val))
        self._draw_profile(a, self.canvas)

    def import_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Import airfoil coordinates", "",
                                                "Coordinate files (*.dat *.txt *.csv);;All files (*)")
        bad = []
        for p in paths:
            try:
                a = load_dat(p)
                a.name = os.path.splitext(os.path.basename(p))[0]
                self.state.project.profiles[a.name] = a
            except Exception as exc:
                bad.append(f"{os.path.basename(p)}: {exc}")
        if paths:
            self.state.mark_dirty()
            self.state.emit("library")
            self.win.status(f"{len(paths) - len(bad)} profile(s) imported")
        if bad:
            QMessageBox.warning(self, "Import", "\n".join(bad))

    def add_naca(self):
        code, ok = QInputDialog.getText(self, "NACA 4-digit", "Designation, for example 6412")
        if ok and code.strip():
            try:
                a = naca4(code)
            except ValueError as exc:
                QMessageBox.warning(self, "NACA 4-digit", str(exc))
                return
            self.state.project.profiles[a.name] = a
            self.state.mark_dirty()
            self.state.emit("library")

    def remove(self):
        it = self.list.currentItem()
        if not it:
            return
        n = it.text()
        if n not in self.state.project.profiles:
            QMessageBox.information(self, "Remove", "Built-in profiles cannot be removed.")
            return
        if any(e.profile == n for e in self.state.project.baseline.elements):
            QMessageBox.information(self, "Remove", f"{n} is used by the baseline wing.")
            return
        del self.state.project.profiles[n]
        self.state.mark_dirty()
        self.state.emit("library")

    # ---------------------------------------------------------- database tab
    def _db_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 10, 12, 10)
        self.db_status = label("", None, True)
        v.addWidget(self.db_status)
        row = QHBoxLayout()
        self.db_btns = [button("Download UIUC database", self.download, "download", True),
                        button("Generate NACA families", self.gen_naca, "refresh"),
                        button("Index local folder", self.index_folder, "folder"),
                        button("Add from web address", self.add_url, "add"),
                        button("Clear", self.clear_db, "trash")]
        for b in self.db_btns:
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.db_bar = QProgressBar()
        self.db_bar.hide()
        v.addWidget(self.db_bar)
        f = QHBoxLayout()
        self.db_text = QLineEdit()
        self.db_text.setPlaceholderText("Filter by name or description")
        f.addWidget(self.db_text, 2)
        self.db_src = QComboBox()
        self.db_src.addItem("All sources", None)
        from ..core.database import SOURCES
        for s in SOURCES:
            self.db_src.addItem(s, s)
        self.db_src.currentIndexChanged.connect(self.refresh_db)
        f.addWidget(self.db_src)
        self.f_tc = (NumEdit(0, 60, 0, 1, 1), NumEdit(0, 60, 30, 1, 1))
        self.f_cb = (NumEdit(-10, 30, -10, 1, 0.5), NumEdit(-10, 30, 15, 1, 0.5))
        for lab, pair in (("Thickness (%)", self.f_tc), ("Camber (%)", self.f_cb)):
            f.addWidget(label(lab))
            for e in pair:
                e.setFixedWidth(56)
                f.addWidget(e)
        for e in (*self.f_tc, *self.f_cb):
            e.valueChanged.connect(self.refresh_db)
        self.db_text.textChanged.connect(self.refresh_db)
        f.addWidget(button("Add to project", self.add_from_db, "add"))
        v.addLayout(f)
        sp = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.db_table = QTableWidget(0, 5)
        self.db_table.setHorizontalHeaderLabels(["Name", "Description", "Source", "Thickness (%)", "Camber (%)"])
        self.db_table.verticalHeader().setVisible(False)
        self.db_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.db_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.db_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.db_table.setSortingEnabled(True)
        self.db_table.itemSelectionChanged.connect(self.preview_db)
        lv.addWidget(self.db_table, 1)
        self.db_shown = label("", "Muted")
        lv.addWidget(self.db_shown)
        sp.addWidget(left)
        self.db_canvas = Canvas()
        sp.addWidget(self.db_canvas)
        sp.setSizes([680, 520])
        v.addWidget(sp, 1)
        return w

    def refresh_db(self, *_):
        db = self.state.db
        c = db.counts()
        n = sum(c.values())
        if n:
            parts = ", ".join(f"{k} {v:,}" for k, v in sorted(c.items(), key=lambda kv: -kv[1]))
            self.db_status.setText(f"<b>{n:,} airfoils</b> stored on this computer: {parts}.")
        else:
            self.db_status.setText("The database is empty. Generate the NACA families (no internet needed) and "
                                   "download the UIUC Airfoil Coordinates Database (about 1,650 airfoils).")
        names = db.filter(self.f_tc[0].value() / 100, self.f_tc[1].value() / 100,
                          self.f_cb[0].value() / 100, self.f_cb[1].value() / 100, self.db_text.text(),
                          None if self.db_src.currentData() is None else {self.db_src.currentData()})
        shown = names[:5000]
        self.db_table.setSortingEnabled(False)
        self.db_table.setRowCount(len(shown))
        for i, nm in enumerate(shown):
            d = db.index[nm]
            self.db_table.setItem(i, 0, QTableWidgetItem(nm))
            self.db_table.setItem(i, 1, QTableWidgetItem(d.get("title", "") if d.get("title") != nm else ""))
            self.db_table.setItem(i, 2, QTableWidgetItem(d.get("source", "UIUC")))
            self.db_table.setItem(i, 3, NumItem(d["tc"] * 100, 1))
            self.db_table.setItem(i, 4, NumItem(d["camber"] * 100, 1))
        self.db_table.setSortingEnabled(True)
        self.db_shown.setText(f"{len(names):,} airfoils match" + (", first 5,000 shown" if len(names) > 5000 else ""))

    def preview_db(self):
        r = self.db_table.currentRow()
        if r < 0 or not self.db_table.item(r, 0):
            return
        try:
            self._draw_profile(self.state.db.get(self.db_table.item(r, 0).text()), self.db_canvas)
        except Exception as exc:
            self.db_canvas.message(str(exc))

    def add_from_db(self):
        rows = {i.row() for i in self.db_table.selectedItems()}
        for r in rows:
            n = self.db_table.item(r, 0).text()
            self.state.project.profiles[n] = self.state.db.get(n)
        if rows:
            self.state.mark_dirty()
            self.state.emit("library")
            self.win.status(f"{len(rows)} profile(s) added to the project")

    # ---------------------------------------------------------- jobs
    def _run_job(self, job, done=None):
        if self.worker and self.worker.isRunning():
            self.win.status("A database task is already running")
            return
        self.worker = DbWorker(job)
        self.db_bar.show()
        self.s_bar.show()
        for b in self.db_btns + [self.s_btn, self.s_add, self.s_add_all]:
            b.setEnabled(False)
        self.worker.progress.connect(self._prog)
        self.worker.done.connect(lambda r, e: self._job_done(r, e, done))
        self.worker.start()

    def _prog(self, s, a, b):
        for bar in (self.db_bar, self.s_bar):
            bar.setMaximum(max(b, 1))
            bar.setValue(a)
            bar.setFormat(f"{s}  %p%")

    def _job_done(self, r, err, done):
        self.db_bar.hide()
        self.s_bar.hide()
        for b in self.db_btns + [self.s_btn, self.s_add, self.s_add_all]:
            b.setEnabled(True)
        if err:
            QMessageBox.warning(self, "Airfoil database", f"{err}\n\nCheck the internet connection.")
        elif done:
            done(r)
        self.refresh_db()

    def ensure_naca(self):
        c = self.state.db.counts()
        if "NACA 4-digit" not in c:
            self._run_job(self.state.db.generate_naca, lambda n: self.win.status(f"{n:,} NACA sections generated"))

    def gen_naca(self):
        self._run_job(self.state.db.generate_naca, lambda n: self.win.status(f"{n:,} NACA sections added"))

    def download(self):
        self._run_job(self.state.db.update_online, lambda n: self.win.status(f"{n:,} UIUC airfoils indexed"))

    def index_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Folder with airfoil coordinate files")
        if d:
            self._run_job(lambda p, c: self.state.db.import_folder(d, p),
                          lambda n: self.win.status(f"{n:,} airfoils indexed"))

    def add_url(self):
        url, ok = QInputDialog.getText(self, "Add from web address",
                                       "Address of a coordinate file (Selig or Lednicer format)")
        if ok and url.strip():
            self._run_job(lambda p, c: self.state.db.add_url(url.strip()),
                          lambda n: self.win.status(f"{n} added to the database"))

    def clear_db(self):
        if QMessageBox.question(self, "Clear", "Remove the airfoil database from this computer?") == QMessageBox.Yes:
            self.state.db.clear()
            self.refresh_db()

    # ---------------------------------------------------------- online search
    def _search_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 10, 12, 10)
        row = QHBoxLayout()
        self.s_query = QLineEdit()
        self.s_query.setPlaceholderText("For example: selig high lift, eppler, wortmann, 230, 64")
        self.s_query.returnPressed.connect(self.search)
        row.addWidget(self.s_query, 1)
        self.s_refresh = QCheckBox("Refresh catalogue")
        row.addWidget(self.s_refresh)
        self.s_btn = button("Search", self.search, "target", True)
        row.addWidget(self.s_btn)
        v.addLayout(row)
        v.addWidget(label("Searches the UIUC Airfoil Coordinates Database and the NACA generators.",
                          "Muted", True))
        self.s_bar = QProgressBar()
        self.s_bar.hide()
        v.addWidget(self.s_bar)
        sp = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.s_table = QTableWidget(0, 4)
        self.s_table.setHorizontalHeaderLabels(["Name", "Description", "Source", "In database"])
        self.s_table.verticalHeader().setVisible(False)
        self.s_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.s_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.s_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.s_table.setSortingEnabled(True)
        self.s_table.itemSelectionChanged.connect(self.preview_search)
        lv.addWidget(self.s_table, 1)
        r2 = QHBoxLayout()
        self.s_info = label("", "Muted")
        r2.addWidget(self.s_info, 1)
        self.s_add = button("Add selected to database", self.search_add, "download")
        self.s_add_all = button("Add all results", lambda: self.search_add(True), "download")
        r2.addWidget(self.s_add)
        r2.addWidget(self.s_add_all)
        r2.addWidget(button("Add selected to project", self.search_to_project, "add"))
        lv.addLayout(r2)
        sp.addWidget(left)
        self.s_canvas = Canvas()
        sp.addWidget(self.s_canvas)
        sp.setSizes([700, 500])
        v.addWidget(sp, 1)
        self.s_rows = []
        return w

    def search(self):
        q = self.s_query.text().strip()
        if not q:
            return
        refresh = self.s_refresh.isChecked()

        def job(p, c):
            p("Searching", 0, 1)
            return self.state.db.search_online(q, refresh)

        self._run_job(job, self.show_search)

    def show_search(self, res):
        rows, err = res
        self.s_rows = rows
        self.s_table.setSortingEnabled(False)
        self.s_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            it = QTableWidgetItem(r["name"])
            it.setData(Qt.UserRole, i)
            self.s_table.setItem(i, 0, it)
            self.s_table.setItem(i, 1, QTableWidgetItem(r["description"]))
            self.s_table.setItem(i, 2, QTableWidgetItem(r["source"]))
            self.s_table.setItem(i, 3, QTableWidgetItem("Yes" if r["in_db"] else ""))
        self.s_table.setSortingEnabled(True)
        self.s_table.sortItems(0, Qt.AscendingOrder)
        msg = f"{len(rows):,} results"
        if err:
            msg += ". The online catalogue could not be reached, so only the NACA generators were searched."
        self.s_info.setText(msg)

    def _sel_rows(self):
        idx = sorted({self.s_table.item(i.row(), 0).data(Qt.UserRole) for i in self.s_table.selectedItems()})
        return [self.s_rows[i] for i in idx]

    def preview_search(self):
        rows = self._sel_rows()
        if not rows:
            return
        r = rows[0]
        if r["in_db"] and r["name"] in self.state.db.index:
            self._draw_profile(self.state.db.get(r["name"]), self.s_canvas)
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self._draw_profile(self.state.db.fetch(r), self.s_canvas)
        except Exception as exc:
            self.s_canvas.message(f"Preview not available: {exc}")
        finally:
            QApplication.restoreOverrideCursor()

    def search_add(self, all_rows=False):
        rows = [r for r in (self.s_rows if all_rows else self._sel_rows()) if not r["in_db"]]
        if not rows:
            return

        def done(n):
            for r in rows:
                r["in_db"] = r["name"] in self.state.db.index
            self.show_search((self.s_rows, ""))
            self.win.status(f"{n:,} airfoils added to the database")

        self._run_job(lambda p, c: self.state.db.add_rows(rows, p, c), done)

    def search_to_project(self):
        rows = self._sel_rows()
        if not rows:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for r in rows:
                a = self.state.db.get(r["name"]) if r["name"] in self.state.db.index else self.state.db.fetch(r)
                self.state.project.profiles[a.name] = a
        except Exception as exc:
            QMessageBox.warning(self, "Add to project", str(exc))
        finally:
            QApplication.restoreOverrideCursor()
        self.state.mark_dirty()
        self.state.emit("library")
        self.win.status(f"{len(rows)} profile(s) added to the project")


# =============================================================== geometry
GEO_FIELDS = [
    ("Operating point", [("velocity", "Velocity (m/s)", 1, 150, 2, 0.5),
                         ("ground_clearance", "Ground clearance (mm)", 1, 3000, 1, 1),
                         ("assembly_angle", "Assembly rotation (deg)", -30, 30, 2, 0.25),
                         ("ref_chord", "Reference chord (mm)", 10, 3000, 1, 1),
                         ("span", "Span for force estimate (m)", 0.01, 5, 3, 0.05)]),
    ("Air", [("rho", "Density (kg/m3)", 0.5, 2, 4, 0.005), ("nu", "Kinematic viscosity (m2/s)", 1e-6, 1e-4, -1, 1e-7)]),
    ("Envelope", [("envelope_w", "Length (mm)", 10, 5000, 1, 5), ("envelope_h", "Height (mm)", 10, 3000, 1, 5),
                  ("envelope_y0", "Bottom offset from main element (mm)", -1000, 1000, 1, 1)]),
    ("Discretisation", [("panels_per_element", "Panels per element", 40, 500, 0, 10)]),
]


class GeometryPage(QWidget):
    def __init__(self, state, win):
        super().__init__()
        self.state, self.win = state, win
        self._loading = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        hdr = PageHeader("Geometry")
        hdr.add(button("Run baseline", self.run_baseline, "play", True))
        hdr.add(button("Export geometry", self.export_geo, "export"))
        v.addWidget(hdr)
        sp = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(12, 4, 6, 10)
        self.f = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        r = 0
        for gname, fields in GEO_FIELDS:
            g = QGroupBox(gname)
            fl = QFormLayout(g)
            fl.setLabelAlignment(Qt.AlignLeft)
            for key, lab, lo, hi, dec, st in fields:
                w = NumEdit(lo, hi, lo, dec, st)
                w.setFixedWidth(96)
                w.valueChanged.connect(self.changed)
                self.f[key] = w
                fl.addRow(lab, w)
            grid.addWidget(g, r // 2, r % 2)
            r += 1
        lv.addLayout(grid)
        g2 = QGroupBox("Elements")
        v2 = QVBoxLayout(g2)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["", "Profile", "Chord (mm)", "Angle (deg)", "Gap (mm)", "Overlap (mm)"])
        self.table.verticalHeader().setVisible(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Fixed)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 52)
        for c in (2, 3, 4, 5):
            self.table.setColumnWidth(c, 86)
        v2.addWidget(self.table)
        row = QHBoxLayout()
        row.addWidget(button("Add flap", self.add_el, "add"))
        row.addWidget(button("Remove last", self.remove_el, "remove"))
        row.addStretch(1)
        v2.addLayout(row)
        v2.addWidget(label("A positive angle raises the trailing edge. Each flap starts at the previous "
                           "trailing edge, moved back by the overlap and up by the gap.", "Muted", True))
        lv.addWidget(g2, 1)
        sp.addWidget(left)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(6, 4, 12, 10)
        self.check = label("")
        rv.addWidget(self.check)
        self.canvas = Canvas()
        rv.addWidget(self.canvas, 1)
        sp.addWidget(right)
        sp.setSizes([560, 800])
        v.addWidget(sp, 1)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)
        state.on("project", self.load)
        state.on("baseline", self.load)
        state.on("library", self.load)

    def load(self):
        if not self.state.project:
            return
        self._loading = True
        s = self.state.project.baseline
        for k, w in self.f.items():
            w.setValue(getattr(s, k))
        self.table.setRowCount(0)
        lib = sorted(self.state.library)
        for i, e in enumerate(s.elements):
            self.table.insertRow(i)
            it = QTableWidgetItem(element_name(i))
            it.setFlags(Qt.ItemIsEnabled)
            self.table.setItem(i, 0, it)
            cb = QComboBox()
            cb.addItems(lib)
            cb.setCurrentText(e.profile)
            cb.currentTextChanged.connect(self.changed)
            self.table.setCellWidget(i, 1, cb)
            for c, (val, lo, hi) in enumerate([(e.chord, 5, 3000), (e.angle, -60, 90), (e.gap, -100, 300),
                                               (e.overlap, -200, 500)], start=2):
                w = NumEdit(lo, hi, val, 2, 0.5)
                w.valueChanged.connect(self.changed)
                if i == 0 and c >= 4:
                    w.setEnabled(False)
                    w.setText("")
                self.table.setCellWidget(i, c, w)
            self.table.setRowHeight(i, 28)
        self._loading = False
        self.redraw()

    def spec_from_widgets(self):
        s = self.state.project.baseline.copy()
        for k, w in self.f.items():
            setattr(s, k, int(w.value()) if k == "panels_per_element" else w.value())
        els = []
        for i in range(self.table.rowCount()):
            c = lambda j: self.table.cellWidget(i, j)
            els.append(ElementSpec(c(1).currentText(), c(2).value(), c(3).value(),
                                   c(4).value() if i else 0.0, c(5).value() if i else 0.0))
        s.elements = els
        return s

    def changed(self, *_):
        if self._loading:
            return
        self.state.snapshot()
        self.state.project.baseline = self.spec_from_widgets()
        self.state.mark_dirty()
        self.timer.start(120)

    def add_el(self):
        s = self.spec_from_widgets()
        if len(s.elements) >= 7:
            return
        last = s.elements[-1]
        self.state.snapshot()
        s.elements.append(ElementSpec(last.profile, max(40.0, round(last.chord * 0.75)), last.angle + 15, 10.0, 6.0))
        self.state.project.baseline = s
        self.state.mark_dirty()
        self.state.emit("baseline")

    def remove_el(self):
        s = self.spec_from_widgets()
        if len(s.elements) <= 1:
            return
        self.state.snapshot()
        s.elements.pop()
        self.state.project.baseline = s
        self.state.mark_dirty()
        self.state.emit("baseline")

    def redraw(self):
        try:
            asm = build_assembly(self.state.project.baseline, self.state.library)
        except Exception as exc:
            self.check.setText(f"<span style='color:{T.BAD}'>{exc}</span>")
            return
        ax = self.canvas.clear()[0]
        plot_geometry(ax, asm)
        self.canvas.draw()
        b = asm.bbox
        self.canvas.caption.setText(f"Assembly in the ground frame. Overall size {b[1] - b[0]:.1f} x "
                                    f"{b[3] - b[2]:.1f} mm, lowest point {b[2]:.1f} mm above the ground.")
        if asm.envelope_ok:
            self.check.setText(f"<span style='color:{T.OK}'>Geometry is inside the envelope.</span>")
        else:
            self.check.setText(f"<span style='color:{T.BAD}'>{' '.join(m + '.' for m in asm.envelope_msgs)}</span>")

    def run_baseline(self):
        self.win.run_single(self.state.project.baseline, "Baseline")

    def export_geo(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export geometry", f"{self.state.project.name} geometry.dxf",
                                           "DXF drawing (*.dxf);;Point table (*.txt);;CSV (*.csv);;"
                                           "Selig files, one per element (*.dat)")
        if p:
            export_geometry(build_assembly(self.state.project.baseline, self.state.library), p)
            self.win.status(f"Geometry exported to {p}")


# =============================================================== sweep
class SweepPage(QWidget):
    def __init__(self, state, win):
        super().__init__()
        self.state, self.win = state, win
        self.camp = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        hdr = PageHeader("Sweep")
        hdr.add(button("Generate cases", self.generate, "refresh"))
        self.queue_btn = hdr.add(button("Run", self.queue, "play", True))
        self.queue_btn.setEnabled(False)
        v.addWidget(hdr)
        sp = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(12, 4, 6, 10)
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("Sweep name")
        form.addRow("Name", self.name)
        self.mode = QComboBox()
        self.mode.addItems(SWEEP_MODES)
        self.mode.currentIndexChanged.connect(self.update_count)
        form.addRow("Mode", self.mode)
        self.samples = QSpinBox()
        self.samples.setRange(2, 5000)
        self.samples.setValue(60)
        self.samples.valueChanged.connect(self.update_count)
        form.addRow("Samples (random mode)", self.samples)
        lv.addLayout(form)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Parameter", "Baseline", "Values", "Count"])
        self.table.verticalHeader().setVisible(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemChanged.connect(self.update_count)
        lv.addWidget(self.table, 1)
        rb = QGroupBox("Range builder")
        rl = QHBoxLayout(rb)
        self.rb = [NumEdit(-1e6, 1e6, 0, 3, 1), NumEdit(-1e6, 1e6, 10, 3, 1), NumEdit(-1e6, 1e6, 1, 3, 0.5)]
        for lab, w in zip(("From", "To", "Step"), self.rb):
            rl.addWidget(label(lab))
            w.setMaximumWidth(80)
            rl.addWidget(w)
        rl.addWidget(button("Set for selected row", self.apply_range))
        rl.addStretch(1)
        lv.addWidget(rb)
        hint = label("Examples: <b>-4, -2, 0</b> &nbsp; <b>10:20:2.5</b> (step) &nbsp; <b>10:20/5</b> (count) "
                     "&nbsp; <b>±3:1</b> (around the baseline) &nbsp; <b>NACA 6412, s1223</b> (profiles)",
                     "Muted", True)
        hint.setToolTip("In random mode a range sets the minimum and maximum of each parameter.")
        lv.addWidget(hint)
        self.count = label("")
        lv.addWidget(self.count)
        sp.addWidget(left)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(6, 4, 12, 10)
        row = QHBoxLayout()
        self.sel = label("")
        row.addWidget(self.sel, 1)
        row.addWidget(button("Select valid", lambda: self.set_all(True, True)))
        row.addWidget(button("Select all", lambda: self.set_all(True)))
        row.addWidget(button("Clear", lambda: self.set_all(False)))
        rv.addLayout(row)
        self.cases = QTableWidget(0, 0)
        self.cases.verticalHeader().setVisible(False)
        self.cases.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cases.setAlternatingRowColors(True)
        self.cases.currentCellChanged.connect(lambda r, *_: self.preview(r))
        self.cases.itemChanged.connect(self.include_changed)
        rv.addWidget(self.cases, 1)
        self.canvas = Canvas(toolbar=False)
        self.canvas.setMinimumHeight(230)
        rv.addWidget(self.canvas, 1)
        sp.addWidget(right)
        sp.setSizes([600, 760])
        v.addWidget(sp, 1)
        state.on("project", self.build)
        state.on("baseline", lambda: self.build(keep=True))

    def build(self, keep=False):
        if not self.state.project:
            return
        old = {}
        if keep:
            for r in range(self.table.rowCount()):
                old[self.table.item(r, 0).data(Qt.UserRole)] = self.table.item(r, 2).text()
        s = self.state.project.baseline
        keys = all_param_keys(s)
        self.table.blockSignals(True)
        self.table.setRowCount(len(keys))
        for r, k in enumerate(keys):
            a = QTableWidgetItem(param_label(k))
            a.setData(Qt.UserRole, k)
            a.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            val = get_param(s, k)
            b = QTableWidgetItem(f"{val:g}" if isinstance(val, (int, float)) else str(val))
            b.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            b.setForeground(QColor(T.MUTED))
            c = QTableWidgetItem(old.get(k, ""))
            n = QTableWidgetItem("")
            n.setFlags(Qt.ItemIsEnabled)
            n.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            for j, it in enumerate((a, b, c, n)):
                self.table.setItem(r, j, it)
        self.table.blockSignals(False)
        self.update_count()

    def apply_range(self):
        r = self.table.currentRow()
        if r < 0:
            self.win.status("Select a parameter row first")
            return
        if self.table.item(r, 0).data(Qt.UserRole).endswith(".profile"):
            self.win.status("Profile rows take profile names, not ranges")
            return
        a, b, s = (w.value() for w in self.rb)
        self.table.item(r, 2).setText(f"{a:g}:{b:g}:{abs(s):g}")

    def update_count(self, *_):
        if not self.state.project:
            return
        total, counts, err = 1, [], []
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            k = self.table.item(r, 0).data(Qt.UserRole)
            t = self.table.item(r, 2).text().strip()
            cell = self.table.item(r, 3)
            if not t:
                cell.setText("")
                continue
            try:
                if k.endswith(".profile"):
                    vals = [self.resolve_profile(x) for x in parse_sweep(t, None, text=True)]
                else:
                    vals = parse_sweep(t, get_param(self.state.project.baseline, k))
                if k.endswith(".profile"):
                    pass
                elif any(isinstance(x, str) for x in vals):
                    raise ValueError("numbers expected")
                cell.setText(str(len(vals)))
                cell.setForeground(QColor(T.TEXT))
                counts.append(len(vals))
            except ValueError as exc:
                cell.setText("error")
                cell.setForeground(QColor(T.BAD))
                err.append(f"{self.table.item(r, 0).text()}: {exc}")
        self.table.blockSignals(False)
        m = self.mode.currentIndex()
        if m == 0:
            total = int(np.prod(counts)) if counts else 1
        elif m == 1:
            total = 1 + sum(counts)
        else:
            total = self.samples.value()
        self.samples.setEnabled(m == 2)
        if err:
            self.count.setText(f"<span style='color:{T.BAD}'>{'<br>'.join(err)}</span>")
        else:
            self.count.setText(f"<b>{total:,}</b> cases")

    def resolve_profile(self, name):
        """Profile name as stored in the project; database profiles are added to the project."""
        lib = self.state.library
        cands = [name, f"NACA {name}", name.lower(), name.upper()]
        for c in cands:
            if c in lib:
                return c
        for c in cands:
            if c in self.state.db.index:
                return c
        raise ValueError(f'"{name}" is not in the project or the airfoil database. Enter a profile name, '
                         f"for example NACA 6412")

    def sweeps(self):
        out = {}
        for r in range(self.table.rowCount()):
            k = self.table.item(r, 0).data(Qt.UserRole)
            t = self.table.item(r, 2).text().strip()
            if not t:
                continue
            if k.endswith(".profile"):
                names = [self.resolve_profile(x) for x in parse_sweep(t, None, text=True)]
                for n in names:
                    if n not in self.state.library:
                        self.state.project.profiles[n] = self.state.db.get(n)
                        self.state.emit("library")
                t = ", ".join(names)
            out[k] = t
        return out

    def generate(self):
        name = self.name.text().strip() or f"Sweep {time.strftime('%d %b %H:%M')}"
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            sweeps = self.sweeps()
            self.camp = expand_campaign(name, self.state.apply_options(self.state.project.baseline.copy()),
                                        sweeps, self.state.library, self.mode.currentText(),
                                        self.samples.value())
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Sweep", str(exc))
            return
        QApplication.restoreOverrideCursor()
        keys = list(self.camp.sweeps)
        self.cases.blockSignals(True)
        self.cases.clear()
        self.cases.setColumnCount(3 + len(keys))
        self.cases.setHorizontalHeaderLabels(["", "Case"] + [param_label(k) for k in keys] + ["Envelope"])
        self.cases.setRowCount(len(self.camp.cases))
        for r, c in enumerate(self.camp.cases):
            inc = QTableWidgetItem()
            inc.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
            inc.setCheckState(Qt.Checked if c.include else Qt.Unchecked)
            self.cases.setItem(r, 0, inc)
            self.cases.setItem(r, 1, QTableWidgetItem(c.case_id))
            for j, k in enumerate(keys):
                self.cases.setItem(r, 2 + j, NumItem(c.params.get(k, get_param(self.state.project.baseline, k)), None))
            env = QTableWidgetItem("Pass" if c.envelope_ok else "; ".join(c.envelope_msgs))
            env.setForeground(QColor(T.OK if c.envelope_ok else T.BAD))
            self.cases.setItem(r, 2 + len(keys), env)
        self.cases.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.cases.horizontalHeader().setStretchLastSection(True)
        self.cases.blockSignals(False)
        self.queue_btn.setEnabled(True)
        self.update_sel()
        if self.camp.cases:
            self.cases.selectRow(0)
            self.preview(0)

    def include_changed(self, item):
        if self.camp and item.column() == 0:
            self.camp.cases[item.row()].include = item.checkState() == Qt.Checked
            self.update_sel()

    def set_all(self, val, valid=False):
        if not self.camp:
            return
        self.cases.blockSignals(True)
        for r, c in enumerate(self.camp.cases):
            c.include = val and (c.envelope_ok or not valid)
            self.cases.item(r, 0).setCheckState(Qt.Checked if c.include else Qt.Unchecked)
        self.cases.blockSignals(False)
        self.update_sel()

    def update_sel(self):
        n = sum(c.include for c in self.camp.cases)
        out = sum(1 for c in self.camp.cases if c.include and not c.envelope_ok)
        t = f"{n:,} of {len(self.camp.cases):,} cases selected, about {max(1, round(n * 0.08))} s to solve"
        if out:
            t += f". <span style='color:{T.WARN}'>{out} selected cases are outside the envelope.</span>"
        self.sel.setText(t)

    def preview(self, r):
        if not self.camp or r < 0 or r >= len(self.camp.cases):
            return
        from ..core.geometry import WingSpec
        c = self.camp.cases[r]
        try:
            asm = build_assembly(WingSpec.from_dict(c.spec), self.state.library, n_panels=80)
        except Exception as exc:
            self.canvas.message(str(exc))
            return
        ax = self.canvas.clear()[0]
        plot_geometry(ax, asm)
        self.canvas.draw()
        self.canvas.caption.setText(f"Case {c.case_id}. " + ", ".join(f"{param_label(k)} {v:g}" if isinstance(v, float)
                                                                    else f"{param_label(k)} {v}" for k, v in c.params.items()))

    def queue(self):
        if not self.camp:
            return
        self.camp.cases = [c for c in self.camp.cases if c.include]
        if not self.camp.cases:
            QMessageBox.information(self, "Run", "No cases are selected.")
            return
        for i, c in enumerate(self.camp.cases, 1):
            c.case_id = f"C{i:04d}"
        self.win.start_campaign(self.camp)
        self.camp = None
        self.queue_btn.setEnabled(False)
        self.cases.setRowCount(0)
