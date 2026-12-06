"""Main window."""
from __future__ import annotations

import logging
import os
import time
import uuid

from PySide6.QtCore import Qt, QTimer, QSize
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QToolButton, QStackedWidget,
                               QLabel, QFileDialog, QMessageBox, QButtonGroup, QStatusBar)

from ..core.campaign import Project, Campaign, CaseDef, PROJECT_EXT
from ..core.geometry import WingSpec
from .backstage import Backstage, VERSION
from .icons import icon, app_icon
from .pages_input import ProfilesPage, GeometryPage, SweepPage
from .pages_opt import OptimizerPage
from .pages_results import RunWorker, RunPage, ResultsPage, ComparePage
from .state import AppState, EXAMPLES, documents_dir, data_dir

log = logging.getLogger("wing_aero_studio")

TABS = [("profiles", "Profiles"), ("geometry", "Geometry"), ("sweep", "Sweep"), ("optimizer", "Optimizer"),
        ("run", "Run"), ("results", "Results"), ("compare", "Compare")]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.state = AppState()
        self.worker = RunWorker(self.state)
        self.setWindowIcon(app_icon())
        self.resize(1440, 900)
        self.setMinimumSize(1100, 700)
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._topbar())
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        self.backstage = Backstage(self.state, self)
        self.stack.addWidget(self.backstage)
        self.pages = {}
        for key, cls in (("profiles", ProfilesPage), ("geometry", GeometryPage), ("sweep", SweepPage),
                         ("optimizer", OptimizerPage), ("run", RunPage), ("results", ResultsPage),
                         ("compare", ComparePage)):
            p = cls(self.state, self)
            self.pages[key] = p
            self.stack.addWidget(p)
        sb = QStatusBar()
        self.setStatusBar(sb)
        self.msg = QLabel("Ready")
        self.msg.setPixmap(icon("about", "#616161", 14).pixmap(14, 14))
        ic = QLabel()
        ic.setPixmap(icon("about", "#0F6CBD", 14).pixmap(14, 14))
        sb.addWidget(ic)
        self.msg = QLabel("Ready")
        sb.addWidget(self.msg, 1)
        self.lic_lbl = QLabel("")
        sb.addPermanentWidget(self.lic_lbl)
        self._shortcuts()
        self.state.on("dirty", self.update_title)
        self.state.on("project", self.on_project)
        self.autosave = QTimer(self)
        self.autosave.timeout.connect(self.do_autosave)
        self.options_changed()
        self.license_changed()

    # ------------------------------------------------------------ chrome
    def _topbar(self):
        bar = QWidget()
        bar.setObjectName("TopBar")
        bar.setAttribute(Qt.WA_StyledBackground, True)
        h = QHBoxLayout(bar)
        h.setContentsMargins(6, 3, 8, 0)
        h.setSpacing(2)
        self.quick = {}
        for name, tip, fn in (("save", "Save (Ctrl+S)", self.save), ("undo", "Undo (Ctrl+Z)", self.state_undo),
                              ("redo", "Redo (Ctrl+Y)", self.state_redo)):
            b = QToolButton()
            b.setObjectName("Quick")
            b.setIcon(icon(name, "#424242", 16))
            b.setIconSize(QSize(16, 16))
            b.setToolTip(tip)
            b.clicked.connect(fn)
            h.addWidget(b)
            self.quick[name] = b
        h.addSpacing(10)
        self.file_btn = QToolButton()
        self.file_btn.setObjectName("FileBtn")
        self.file_btn.setText("File")
        self.file_btn.setCheckable(True)
        self.file_btn.clicked.connect(lambda: self.go("file"))
        h.addWidget(self.file_btn, 0, Qt.AlignBottom)
        h.addSpacing(6)
        self.grp = QButtonGroup(self)
        self.grp.setExclusive(True)
        self.grp.addButton(self.file_btn)
        self.tab_btns = {}
        for key, text in TABS:
            b = QToolButton()
            b.setObjectName("Tab")
            b.setText(text)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.go(k))
            self.grp.addButton(b)
            self.tab_btns[key] = b
            h.addWidget(b, 0, Qt.AlignBottom)
        h.addStretch(1)
        hb = QToolButton()
        hb.setObjectName("Quick")
        hb.setIcon(icon("help", "#0F6CBD", 18))
        hb.setToolTip("Help (F1)")
        hb.clicked.connect(lambda: self.go("file", "Help"))
        h.addWidget(hb)
        return bar

    def _shortcuts(self):
        for seq, fn in ((QKeySequence.New, lambda: self.go("file", "New")), (QKeySequence.Open, self.open_dialog),
                        (QKeySequence.Save, self.save), (QKeySequence.Undo, self.state_undo),
                        (QKeySequence("Ctrl+Y"), self.state_redo), (QKeySequence("F1"), lambda: self.go("file", "Help")),
                        (QKeySequence("F5"), lambda: self.pages["geometry"].run_baseline() if self.ready() else None)):
            QShortcut(seq, self, activated=fn)

    def ready(self):
        return self.state.project is not None and self.state.license is not None

    def go(self, key, sub=None):
        if key == "file":
            self.file_btn.setChecked(True)
            self.stack.setCurrentWidget(self.backstage)
            if sub:
                self.backstage.show_page(sub)
            elif not self.state.license:
                self.backstage.show_page("License")
            elif not self.state.project:
                self.backstage.show_page("New")
            return
        if not self.ready():
            self.go("file")
            return
        self.tab_btns[key].setChecked(True)
        self.stack.setCurrentWidget(self.pages[key])

    def status(self, text):
        self.msg.setText(text)
        log.info(text)

    def update_title(self):
        p = self.state.project
        t = "Wing Aero Studio"
        if p:
            t = f"{p.name}{' *' if self.state.dirty else ''} - {t}"
        self.setWindowTitle(t)

    def update_enabled(self):
        ok = self.ready()
        for b in self.tab_btns.values():
            b.setEnabled(ok)
        for k in ("save", "undo", "redo"):
            self.quick[k].setEnabled(ok)

    # ------------------------------------------------------------ license
    def license_changed(self):
        L = self.state.license
        if L:
            exp = "perpetual license" if L.perpetual else f"valid until {L.expires}"
            self.lic_lbl.setText(f"{L.edition} edition, licensed to {L.licensee}, {exp}")
        else:
            self.lic_lbl.setText("Not activated")
            if self.state.project:
                self.state.set_project(None)
        self.backstage.update_enabled()
        self.update_enabled()
        self.update_title()
        self.go("file", "License" if not L else ("New" if not self.state.project else None))
        if L and self.state.project is None:
            self.backstage.show_page("Recent" if self.state.recent() else "New")

    def options_changed(self):
        m = int(self.state.options.get("autosave_minutes", 0))
        if m:
            self.autosave.start(m * 60000)
        else:
            self.autosave.stop()

    # ------------------------------------------------------------ project
    def on_project(self):
        self.update_title()
        self.update_enabled()
        self.backstage.update_enabled()

    def confirm_discard(self):
        if not self.state.project or not self.state.dirty:
            return True
        r = QMessageBox.question(self, "Wing Aero Studio", f"Save changes to {self.state.project.name}?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def new_project(self, example=None):
        if not self.state.license or not self.confirm_discard():
            return
        spec = EXAMPLES[example]() if example else EXAMPLES["Front wing, 3 elements"]()
        spec.panels_per_element = int(self.state.options["panels_per_element"])
        spec.sep_fraction = self.state.options["separated_fraction"]
        spec.vi_iterations = int(self.state.options["vi_iterations"])
        p = Project(name=example or "Untitled", baseline=spec)
        self.worker.stop()
        self.state.set_project(p)
        self.state.dirty = True
        self.update_title()
        self.go("geometry")
        self.status("New project")

    def open_dialog(self):
        if not self.state.license:
            return
        p, _ = QFileDialog.getOpenFileName(self, "Open project", documents_dir(),
                                           f"Wing Aero Studio project (*{PROJECT_EXT})")
        if p:
            self.open_project(p)

    def open_project(self, path):
        if not path or not self.confirm_discard():
            return
        try:
            p = Project.load(path)
        except Exception as exc:
            QMessageBox.warning(self, "Open", f"The project could not be opened.\n\n{exc}")
            return
        self.worker.stop()
        self.state.set_project(p)
        self.state.add_recent(path)
        self.update_title()
        self.go("geometry")
        self.status(f"Opened {path}")

    def save(self):
        if not self.ready():
            return False
        if not self.state.project.path:
            return self.save_as()
        try:
            self.state.project.save()
        except Exception as exc:
            QMessageBox.warning(self, "Save", str(exc))
            return False
        self.state.dirty = False
        self.state.add_recent(self.state.project.path)
        self.update_title()
        self.status(f"Saved {self.state.project.path}")
        return True

    def save_as(self):
        if not self.ready():
            return False
        p, _ = QFileDialog.getSaveFileName(self, "Save project as",
                                           os.path.join(documents_dir(), self.state.project.name + PROJECT_EXT),
                                           f"Wing Aero Studio project (*{PROJECT_EXT})")
        if not p:
            return False
        self.state.project.path = p
        return self.save()

    def close_project(self):
        if self.confirm_discard():
            self.worker.stop()
            self.state.set_project(None)
            self.update_title()
            self.go("file", "Recent" if self.state.recent() else "New")

    def do_autosave(self):
        p = self.state.project
        if not p or not self.state.dirty:
            return
        try:
            d = os.path.join(data_dir(), "autosave")
            os.makedirs(d, exist_ok=True)
            path, name = p.path, p.name
            p.save(os.path.join(d, f"{name}.autosave"))
            p.path, p.name = path, name
        except Exception as exc:
            log.warning("autosave failed: %s", exc)

    def state_undo(self):
        if self.ready():
            self.state.undo()

    def state_redo(self):
        if self.ready():
            self.state.redo()

    # ------------------------------------------------------------ running
    def start_campaign(self, camp: Campaign):
        self.state.project.campaigns[camp.campaign_id] = camp
        self.state.mark_dirty()
        self.state.emit("campaigns")
        self.pages["run"].track(camp.campaign_id)
        self.worker.enqueue(camp.campaign_id, [c.case_id for c in camp.cases])
        self.go("run")

    def run_single(self, spec: WingSpec, name):
        s = self.state.apply_options(spec.copy())
        camp = Campaign(uuid.uuid4().hex[:8], f"{name} {time.strftime('%d %b %H:%M')}",
                        time.strftime("%Y-%m-%d %H:%M"), s.to_dict(), {}, "Single case", kind="baseline")
        camp.cases.append(CaseDef("C0001", {}, s.to_dict()))
        self.state.project.campaigns[camp.campaign_id] = camp
        self.pages["run"].track(camp.campaign_id)
        self.worker.enqueue(camp.campaign_id, ["C0001"])
        self._pending_open = camp.campaign_id
        self.worker.idle.connect(self._open_pending)

    def _open_pending(self):
        try:
            self.worker.idle.disconnect(self._open_pending)
        except Exception:
            pass
        cid = getattr(self, "_pending_open", None)
        self._pending_open = None
        if cid:
            self.show_results(cid)

    def show_results(self, cid=None):
        self.state.emit("campaigns")
        self.go("results")
        if cid:
            self.pages["results"].open(cid)

    def closeEvent(self, e):
        if not self.confirm_discard():
            e.ignore()
            return
        self.worker.stop()
        self.worker.wait(2000)
        opt = self.pages["optimizer"].worker
        if opt and opt.isRunning():
            opt.cancel = True
            opt.wait(3000)
        e.accept()
