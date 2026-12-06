"""File menu (backstage view)."""
from __future__ import annotations

import datetime as dt
import json
import os
import platform
import sys
import time
import zipfile

from PySide6.QtCore import Qt, QSize, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QFont
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QListWidget, QListWidgetItem, QStackedWidget,
                               QLabel, QPlainTextEdit, QGridLayout, QFileDialog, QMessageBox, QFormLayout,
                               QComboBox, QCheckBox, QSpinBox, QTextBrowser, QLineEdit, QFrame, QPushButton)

from ..core import license as lic
from ..core.campaign import export_csv, export_geometry
from ..core.geometry import build_assembly
from . import theme as T
from .icons import icon
from .state import EXAMPLES, DEFAULT_OPTIONS, data_dir, documents_dir
from .widgets import label, button, tile, hline, NumEdit

VERSION = "2.2.0"

ACTIONS = ["Save", "Save As", "Open", "Close"]
PAGES = ["Recent", "New", "Export", "License", "Bug Reporting", "Options", "Help", "About"]
ICONS = {"Save": "save", "Save As": "saveas", "Open": "open", "Close": "close", "Recent": "recent",
         "New": "new", "Export": "export", "License": "license", "Bug Reporting": "bug", "Options": "options",
         "Help": "help", "About": "about", "Exit": "exit"}


def page(title):
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(22, 18, 22, 18)
    v.setSpacing(8)
    h = label(title, "H1")
    v.addWidget(h)
    v.addWidget(hline())
    return w, v


class Backstage(QWidget):
    def __init__(self, state, win):
        super().__init__()
        self.state, self.win = state, win
        self.setObjectName("Backstage")
        self.setAttribute(Qt.WA_StyledBackground, True)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.nav = QListWidget()
        self.nav.setObjectName("BackNav")
        self.nav.setFixedWidth(170)
        self.nav.setIconSize(QSize(16, 16))
        for name in ACTIONS + ["", ] + PAGES + ["Exit"]:
            it = QListWidgetItem(name)
            if not name:
                it.setFlags(Qt.NoItemFlags)
                it.setSizeHint(QSize(10, 8))
            else:
                it.setIcon(icon(ICONS[name], "#0F6CBD", 16))
                it.setSizeHint(QSize(160, 34))
            self.nav.addItem(it)
        self.nav.itemClicked.connect(self.clicked)
        h.addWidget(self.nav)
        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)
        self.pages = {}
        for name, fn in (("Recent", self.p_recent), ("New", self.p_new), ("Export", self.p_export),
                         ("License", self.p_license), ("Bug Reporting", self.p_bug), ("Options", self.p_options),
                         ("Help", self.p_help), ("About", self.p_about)):
            w = fn()
            self.pages[name] = w
            self.stack.addWidget(w)
        state.on("project", self.update_enabled)
        self.update_enabled()

    # ------------------------------------------------------------ nav
    def item(self, name):
        for i in range(self.nav.count()):
            if self.nav.item(i).text() == name:
                return self.nav.item(i)

    def update_enabled(self):
        has, ok = self.state.project is not None, self.state.license is not None
        for n in ("Save", "Save As", "Close", "Export"):
            it = self.item(n)
            it.setFlags((Qt.ItemIsEnabled | Qt.ItemIsSelectable) if (has and ok) else Qt.NoItemFlags)
        for n in ("Open", "Recent", "New", "Bug Reporting", "Options"):
            it = self.item(n)
            it.setFlags((Qt.ItemIsEnabled | Qt.ItemIsSelectable) if ok else Qt.NoItemFlags)
        self.refresh_recent()

    def show_page(self, name):
        self.nav.setCurrentItem(self.item(name))
        self.stack.setCurrentWidget(self.pages[name])
        if name == "License":
            self.refresh_license()
        if name == "Recent":
            self.refresh_recent()

    def clicked(self, it):
        n = it.text()
        if not n or not (it.flags() & Qt.ItemIsEnabled):
            return
        if n == "Save":
            self.win.save()
        elif n == "Save As":
            self.win.save_as()
        elif n == "Open":
            self.win.open_dialog()
        elif n == "Close":
            self.win.close_project()
        elif n == "Exit":
            self.win.close()
        else:
            self.show_page(n)

    # ------------------------------------------------------------ recent
    def p_recent(self):
        w, v = page("Recent Projects")
        self.recent = QListWidget()
        self.recent.setStyleSheet("QListWidget { border: none; } QListWidget::item { padding: 6px 4px; "
                                  "border-bottom: 1px solid #edf0f4; }")
        self.recent.setIconSize(QSize(24, 24))
        self.recent.itemActivated.connect(lambda it: self.win.open_project(it.data(Qt.UserRole)))
        self.recent.itemClicked.connect(lambda it: self.win.open_project(it.data(Qt.UserRole)))
        v.addWidget(self.recent, 1)
        return w

    def refresh_recent(self):
        if not hasattr(self, "recent"):
            return
        self.recent.clear()
        for p in self.state.recent():
            it = QListWidgetItem(icon("wing", "#0F6CBD", 24), f"{os.path.splitext(os.path.basename(p))[0]}\n{p}")
            it.setData(Qt.UserRole, p)
            self.recent.addItem(it)
        if not self.recent.count():
            it = QListWidgetItem("No recent projects")
            it.setFlags(Qt.NoItemFlags)
            self.recent.addItem(it)

    # ------------------------------------------------------------ new
    def p_new(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(22, 18, 22, 18)
        g = QGridLayout()
        g.setSpacing(10)
        g.addWidget(tile("New Project", "new", lambda: self.win.new_project()), 0, 0, Qt.AlignLeft)
        v.addLayout(g)
        v.addSpacing(12)
        v.addWidget(label("Examples", "H2"))
        g2 = QGridLayout()
        g2.setSpacing(10)
        for i, name in enumerate(EXAMPLES):
            t = tile(name.replace(", ", ",\n"), "wing", lambda _=False, n=name: self.win.new_project(n))
            g2.addWidget(t, 0, i)
        g2.setColumnStretch(len(EXAMPLES), 1)
        v.addLayout(g2)
        v.addStretch(1)
        return w

    # ------------------------------------------------------------ export
    def p_export(self):
        w, v = page("Export")
        rows = [("Results table", "All solved cases of a campaign as CSV, for Excel or MATLAB.", "export",
                 self.ex_csv),
                ("Campaign report", "PDF with the ranked results, the best case and the downforce and drag chart.",
                 "report", self.ex_report),
                ("Baseline geometry", "DXF drawing, point table or one Selig file per element for CAD and CFD.",
                 "wing", self.ex_geo),
                ("Project copy", "A copy of the whole project file, for sharing or archiving.", "copy",
                 self.ex_copy)]
        for title, desc, ic, fn in rows:
            h = QHBoxLayout()
            b = QPushButton(title)
            b.setIcon(icon(ic, "#0F6CBD", 20))
            b.setIconSize(QSize(20, 20))
            b.setMinimumWidth(190)
            b.setStyleSheet("text-align: left; padding: 8px 10px;")
            b.clicked.connect(fn)
            h.addWidget(b)
            h.addWidget(label(desc, "Muted", True), 1)
            v.addLayout(h)
        v.addStretch(1)
        return w

    def _camp(self):
        cs = [c for c in self.state.project.campaigns.values() if c.n_done]
        if not cs:
            QMessageBox.information(self, "Export", "There are no solved campaigns in this project.")
            return None
        cur = self.win.pages["results"].camp
        return cur if cur in cs else sorted(cs, key=lambda c: c.created)[-1]

    def ex_csv(self):
        c = self._camp()
        if c:
            p, _ = QFileDialog.getSaveFileName(self, "Export results", f"{c.name}.csv", "CSV (*.csv)")
            if p:
                export_csv(c, p)
                self.win.status(f"Exported {p}")

    def ex_report(self):
        if self._camp():
            self.win.pages["results"].camp = self._camp()
            self.win.pages["results"].export_report()

    def ex_geo(self):
        self.win.pages["geometry"].export_geo()

    def ex_copy(self):
        p, _ = QFileDialog.getSaveFileName(self, "Save a copy", f"{self.state.project.name} copy.waproj",
                                           "Wing Aero Studio project (*.waproj)")
        if p:
            path, name = self.state.project.path, self.state.project.name
            self.state.project.save(p)
            self.state.project.path, self.state.project.name = path, name
            self.win.status(f"Copy saved to {p}")

    # ------------------------------------------------------------ license
    def p_license(self):
        w, v = page("License")
        self.lic_title = label("", "H2")
        v.addWidget(self.lic_title)
        f = QFormLayout()
        f.setHorizontalSpacing(24)
        f.addRow("Product", label("Wing Aero Studio"))
        f.addRow("Version", label(VERSION))
        pid = QHBoxLayout()
        self.pid = QLineEdit(lic.product_id())
        self.pid.setReadOnly(True)
        self.pid.setFixedWidth(200)
        self.pid.setFont(QFont("Consolas", 10))
        pid.addWidget(self.pid)
        pid.addWidget(button("Copy", lambda: (QGuiApplication.clipboard().setText(self.pid.text()),
                                              self.win.status("Product ID copied")), "copy"))
        pid.addStretch(1)
        f.addRow("Product ID", pid)
        v.addLayout(f)
        v.addSpacing(6)
        v.addWidget(label("License key", "H2"))
        self.key = QPlainTextEdit()
        self.key.setFont(QFont("Consolas", 9))
        self.key.setPlaceholderText("Paste the license key here, or load the .lic file you received.")
        self.key.setMaximumHeight(110)
        v.addWidget(self.key)
        row = QHBoxLayout()
        row.addWidget(button("Activate", self.activate, "check", True))
        row.addWidget(button("Load key file", self.load_key, "open"))
        self.deact = button("Deactivate", self.deactivate, "close")
        row.addWidget(self.deact)
        row.addStretch(1)
        v.addLayout(row)
        v.addSpacing(10)
        v.addWidget(label("Information", "H2"))
        self.lic_info = label("", None, True)
        self.lic_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.lic_info)
        v.addStretch(1)
        return w

    def refresh_license(self):
        L = self.state.license
        if L:
            self.lic_title.setText("Product activated")
            self.lic_title.setStyleSheet(f"color:{T.OK}")
            exp = "Perpetual" if L.perpetual else f"{L.expires} ({L.days_left()} days left)"
            self.lic_info.setText(f"Licensed to: {L.licensee}<br>Organisation: {L.organisation or '-'}<br>"
                                  f"Edition: {L.edition}<br>Issued: {L.issued}<br>Valid until: {exp}<br>"
                                  f"Serial number: {L.serial}")
            self.deact.setEnabled(True)
        else:
            self.lic_title.setText("Product not activated")
            self.lic_title.setStyleSheet(f"color:{T.BAD}")
            self.lic_info.setText(f"{self.state.license_msg}<br><br>To activate, send the Product ID above to "
                                  "your license administrator. You will receive a license key for this "
                                  "computer.")
            self.deact.setEnabled(False)

    def activate(self):
        key = self.key.toPlainText().strip()
        try:
            L = lic.verify(key)
        except ValueError as exc:
            QMessageBox.warning(self, "Activation", str(exc))
            return
        lic.save_key(key)
        self.state.license, self.state.license_msg = lic.current_license()
        self.key.clear()
        self.refresh_license()
        self.win.license_changed()
        QMessageBox.information(self, "Activation", f"Wing Aero Studio is activated for {L.licensee}.")

    def load_key(self):
        p, _ = QFileDialog.getOpenFileName(self, "Load license key", "", "License key (*.lic *.txt *.key)")
        if p:
            with open(p) as fh:
                self.key.setPlainText(fh.read().strip())

    def deactivate(self):
        if QMessageBox.question(self, "Deactivate", "Remove the license from this computer? The program "
                                "will stop working until a key is entered again.") == QMessageBox.Yes:
            lic.remove_key()
            self.state.license, self.state.license_msg = None, "The license was removed from this computer."
            self.refresh_license()
            self.win.license_changed()

    # ------------------------------------------------------------ bug report
    def p_bug(self):
        w, v = page("Bug Reporting")
        v.addWidget(label("Describe what happened and how to repeat it. The report is saved as a zip file "
                          "with the log file, system details and, if you choose, the open project.", "Muted", True))
        f = QFormLayout()
        self.bug_title = QLineEdit()
        f.addRow("Summary", self.bug_title)
        self.bug_text = QPlainTextEdit()
        self.bug_text.setPlaceholderText("Steps to reproduce, what you expected and what you saw")
        f.addRow("Details", self.bug_text)
        self.bug_proj = QCheckBox("Include the open project")
        self.bug_proj.setChecked(True)
        f.addRow("", self.bug_proj)
        v.addLayout(f, 1)
        row = QHBoxLayout()
        row.addWidget(button("Save report", self.save_bug, "save", True))
        row.addWidget(button("Open log folder", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(os.path.join(data_dir(), "logs"))), "folder"))
        row.addStretch(1)
        v.addLayout(row)
        return w

    def save_bug(self):
        if not self.bug_text.toPlainText().strip():
            QMessageBox.information(self, "Bug report", "Please describe the problem first.")
            return
        p, _ = QFileDialog.getSaveFileName(self, "Save bug report",
                                           os.path.join(documents_dir(), f"Bug report {time.strftime('%d %b %Y %H%M')}.zip"),
                                           "Zip (*.zip)")
        if not p:
            return
        info = {"summary": self.bug_title.text(), "details": self.bug_text.toPlainText(), "version": VERSION,
                "os": platform.platform(), "python": sys.version, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                "product_id": lic.product_id(), "options": self.state.options}
        with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("report.json", json.dumps(info, indent=2))
            log = os.path.join(data_dir(), "logs", "wing_aero_studio.log")
            if os.path.exists(log):
                z.write(log, "wing_aero_studio.log")
            if self.bug_proj.isChecked() and self.state.project:
                z.writestr("project.waproj", json.dumps(self.state.project.to_dict(),
                                                        default=lambda o: float(o) if hasattr(o, "__float__") else str(o)))
        self.bug_title.clear()
        self.bug_text.clear()
        QMessageBox.information(self, "Bug report", f"The report was saved to\n{p}\n\nSend this file to support.")

    # ------------------------------------------------------------ options
    def p_options(self):
        w, v = page("Options")
        f = QFormLayout()
        f.setHorizontalSpacing(24)
        o = self.state.options
        self.o_pan = QSpinBox()
        self.o_pan.setRange(40, 500)
        self.o_pan.setValue(int(o["panels_per_element"]))
        f.addRow("Panels per element for new projects", self.o_pan)
        self.o_vi = QSpinBox()
        self.o_vi.setRange(1, 50)
        self.o_vi.setValue(int(o["vi_iterations"]))
        f.addRow("Viscous coupling, maximum iterations", self.o_vi)
        self.o_sep = NumEdit(1, 100, o["separated_fraction"] * 100, 0, 1)
        self.o_sep.setMaximumWidth(80)
        f.addRow("Mark a case as separated above (% of a surface)", self.o_sep)
        self.o_cmap = QComboBox()
        self.o_cmap.addItems(["viridis", "cividis", "magma", "turbo", "RdBu_r", "Greys"])
        self.o_cmap.setCurrentText(o["colormap"])
        f.addRow("Colour map for flow fields", self.o_cmap)
        self.o_res = QSpinBox()
        self.o_res.setRange(120, 800)
        self.o_res.setSingleStep(20)
        self.o_res.setValue(int(o["field_resolution"]))
        f.addRow("Flow field resolution (points along x)", self.o_res)
        self.o_auto = QSpinBox()
        self.o_auto.setRange(0, 60)
        self.o_auto.setSpecialValueText("Off")
        self.o_auto.setValue(int(o["autosave_minutes"]))
        f.addRow("Autosave interval (min)", self.o_auto)
        v.addLayout(f)
        row = QHBoxLayout()
        row.addWidget(button("Apply", self.apply_options, "check", True))
        row.addWidget(button("Restore defaults", self.default_options))
        row.addStretch(1)
        v.addLayout(row)
        v.addStretch(1)
        return w

    def apply_options(self):
        o = self.state.options
        o.update(panels_per_element=self.o_pan.value(), vi_iterations=self.o_vi.value(),
                 separated_fraction=self.o_sep.value() / 100, colormap=self.o_cmap.currentText(),
                 field_resolution=self.o_res.value(), autosave_minutes=self.o_auto.value())
        self.state.save_options()
        if self.state.project:
            self.state.project.baseline.sep_fraction = o["separated_fraction"]
            self.state.project.baseline.vi_iterations = o["vi_iterations"]
        self.win.options_changed()
        self.win.status("Options saved")

    def default_options(self):
        self.state.options = dict(DEFAULT_OPTIONS)
        self.state.save_options()
        o = self.state.options
        self.o_pan.setValue(o["panels_per_element"])
        self.o_vi.setValue(o["vi_iterations"])
        self.o_sep.setValue(o["separated_fraction"] * 100)
        self.o_cmap.setCurrentText(o["colormap"])
        self.o_res.setValue(o["field_resolution"])
        self.o_auto.setValue(o["autosave_minutes"])

    # ------------------------------------------------------------ help
    def p_help(self):
        w, v = page("Help")
        tb = QTextBrowser()
        tb.setOpenExternalLinks(True)
        tb.setStyleSheet("QTextBrowser { border: none; }")
        tb.setHtml(HELP_HTML)
        v.addWidget(tb, 1)
        return w

    def p_about(self):
        w, v = page("About")
        h = QHBoxLayout()
        ic = QLabel()
        from .icons import app_icon
        ic.setPixmap(app_icon().pixmap(64, 64))
        h.addWidget(ic, 0, Qt.AlignTop)
        txt = label(f"<b style='font-size:12pt'>Wing Aero Studio</b><br>Version {VERSION}<br><br>"
                    "Design and screening of multi-element wings in ground effect.<br><br>"
                    "Airfoil coordinates: UIUC Airfoil Coordinates Database, Department of Aerospace "
                    "Engineering, University of Illinois at Urbana-Champaign.<br><br>"
                    "Built with Python, Qt for Python, NumPy, SciPy and Matplotlib. Icons: Fluent UI "
                    "System Icons by Microsoft (MIT License).<br><br>"
                    f"&copy; {dt.date.today().year} Ali Mohamed Elgohary. All rights reserved.", None, True)
        txt.setTextFormat(Qt.RichText)
        h.addWidget(txt, 1)
        v.addLayout(h)
        v.addStretch(1)
        return w


HELP_HTML = """
<style>h3{margin-top:14px;} p,li{line-height:135%;} code{background:#f1f4f8;}</style>
<h3>Getting started</h3>
<ol>
<li>File, New: start an empty project or one of the examples.</li>
<li>Profiles: import .dat files (Selig or Lednicer), add NACA 4-digit sections or pick airfoils from the online database.</li>
<li>Geometry: set the operating point, envelope and elements. The drawing updates as you type.</li>
<li>Sweep: enter values for any parameter, generate the cases, untick the ones you do not want and run.</li>
<li>Results: sort the table, then study the selected case and the trends of the whole sweep.</li>
<li>Compare: put up to four cases side by side.</li>
</ol>
<h3>Geometry conventions</h3>
<p>x points downstream and y up, the ground is at y = 0 and lengths are in millimetres. Profiles are entered
as ordinary airfoils and turned upside down automatically. Element angles are measured from the ground; a
positive angle raises the trailing edge and increases downforce. A flap leading edge is placed at the trailing
edge of the element in front, moved back by the overlap and up by the gap. Ground clearance is the lowest
point of the main element.</p>
<h3>Sweep values</h3>
<table cellpadding="4">
<tr><td><code>-4, -2, 0</code></td><td>list of values</td></tr>
<tr><td><code>10:20:2.5</code></td><td>from 10 to 20 in steps of 2.5</td></tr>
<tr><td><code>10:20/5</code></td><td>five values from 10 to 20</td></tr>
<tr><td><code>±3:1</code> or <code>+-3:1</code></td><td>baseline minus 3 to baseline plus 3, step 1</td></tr>
<tr><td><code>±3/7</code></td><td>seven values around the baseline</td></tr>
<tr><td><code>s1223, NACA 6412</code></td><td>profile names from the project or the airfoil database</td></tr>
</table>
<p><b>Full factorial</b> runs every combination. <b>One at a time</b> changes one parameter while the others
stay at the baseline. <b>Random</b> spreads the chosen number of samples evenly over the ranges (Latin
hypercube), which covers many parameters with few cases.</p>
<h3>Optimizer</h3>
<h3>Airfoil database and online search</h3>
<p>Profiles, Airfoil database keeps airfoils on this computer: the complete NACA 4-digit family (2,214
sections, 4 to 30 % thick, every camber and camber position), the NACA 5-digit family with standard and
reflexed mean lines (1,350 sections), the UIUC Airfoil Coordinates Database (about 1,650 airfoils, Eppler,
Wortmann, Selig, Liebeck, NASA and many more), local folders and single files from any web address.
Profiles, Search online looks up the UIUC catalogue by name and description and the NACA generators by
designation; results can be previewed and added to the database or the project.</p>
<p>The optimizer uses the airfoil database (Profiles, Airfoil database). It tries every airfoil that
meets the thickness and camber limits on each selected element, at the current angle and at plus and minus
the angle window, keeps the best, and then refines the angle, gap and overlap of all flaps for the best
designs. Designs outside the envelope, with touching elements or, unless allowed, with separated flow are
rejected.</p>
<h3>Solver</h3>
<p>Each case is solved with a 2D panel method (constant source panels and one vortex strength
per element with a Kutta condition on each element). The moving ground is represented by an image system.
An integral boundary layer (Thwaites laminar, Michel transition, Head turbulent) gives skin friction and
profile drag (Squire and Young) and is coupled to the panel solution through the displacement thickness.</p>
<p>The status column reads <b>Attached</b>, <b>Partly separated</b> (separation over a small part of a surface)
or <b>Separated</b> (above the limit set in Options). Separation is detected but not modelled, so separated
cases overestimate downforce. Results are 2D; use them to rank and narrow designs, then confirm
the chosen ones with CFD and testing.</p>
<h3>Keyboard</h3>
<p>Ctrl+N new, Ctrl+O open, Ctrl+S save, Ctrl+Z undo, Ctrl+Y redo, F5 run baseline, F1 help.</p>
"""
