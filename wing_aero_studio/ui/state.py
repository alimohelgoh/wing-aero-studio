"""Application state: project, settings, undo history, database and license."""
from __future__ import annotations

import copy
import json
import logging
import os

from PySide6.QtCore import QSettings

from ..core.campaign import Project
from ..core.database import AirfoilDatabase
from ..core.geometry import WingSpec, ElementSpec, default_front_wing
from ..core import license as lic

DEFAULT_OPTIONS = {
    "panels_per_element": 140,
    "vi_iterations": 14,
    "separated_fraction": 0.20,
    "colormap": "viridis",
    "field_resolution": 320,
    "autosave_minutes": 5,
    "streamlines": True,
    "isolines": True,
}


def data_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    d = os.path.join(base, "WingAeroStudio")
    os.makedirs(d, exist_ok=True)
    return d


def documents_dir():
    d = os.path.join(os.path.expanduser("~"), "Documents", "Wing Aero Studio")
    os.makedirs(d, exist_ok=True)
    return d


def setup_logging():
    os.makedirs(os.path.join(data_dir(), "logs"), exist_ok=True)
    path = os.path.join(data_dir(), "logs", "wing_aero_studio.log")
    logging.basicConfig(filename=path, level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return path


EXAMPLES = {
    "Front wing, 3 elements": lambda: default_front_wing(),
    "Front wing, 4 elements": lambda: WingSpec(name="Front wing, 4 elements", ground_clearance=70, elements=[
        ElementSpec("NACA 6412", 330, -3), ElementSpec("NACA 6412", 130, 8, 12, 8),
        ElementSpec("NACA 6409", 100, 22, 10, 6), ElementSpec("NACA 6409", 75, 38, 8, 5)]),
    "Rear wing, 2 elements": lambda: WingSpec(name="Rear wing, 2 elements", position="rear",
                                              ground_clearance=900, ref_chord=400, envelope_w=700,
                                              envelope_h=500, envelope_y0=-50, elements=[
        ElementSpec("NACA 6412", 400, 4), ElementSpec("NACA 6412", 180, 30, 14, 10)]),
}


class AppState:
    def __init__(self):
        self.settings = QSettings("WingAeroStudio", "WingAeroStudio")
        self.options = dict(DEFAULT_OPTIONS)
        try:
            self.options.update(json.loads(self.settings.value("options", "{}")))
        except Exception:
            pass
        self.project: Project | None = None
        self.dirty = False
        self.db = AirfoilDatabase(os.path.join(data_dir(), "airfoil_database"))
        self.license, self.license_msg = lic.current_license()
        self._undo, self._redo = [], []
        self.listeners: dict[str, list] = {}

    # ------------------------------------------------------------ events
    def on(self, evt, fn):
        self.listeners.setdefault(evt, []).append(fn)

    def emit(self, evt, *a):
        for fn in self.listeners.get(evt, []):
            fn(*a)

    # ------------------------------------------------------------ options
    def save_options(self):
        self.settings.setValue("options", json.dumps(self.options))

    def recent(self) -> list[str]:
        r = self.settings.value("recent", [])
        if isinstance(r, str):
            r = [r]
        return [p for p in (r or []) if os.path.exists(p)]

    def add_recent(self, path):
        r = [p for p in self.recent() if os.path.normcase(p) != os.path.normcase(path)]
        self.settings.setValue("recent", [path] + r[:11])

    # ------------------------------------------------------------ project
    @property
    def library(self):
        return self.project.library() if self.project else {}

    def apply_options(self, spec: WingSpec):
        spec.vi_iterations = int(self.options["vi_iterations"])
        return spec

    def set_project(self, p: Project | None):
        self.project = p
        self.dirty = False
        self._undo.clear()
        self._redo.clear()
        self.emit("project")

    def mark_dirty(self):
        self.dirty = True
        self.emit("dirty")

    # ------------------------------------------------------------ undo
    def snapshot(self):
        """Call before changing the baseline."""
        if self.project:
            self._undo.append(copy.deepcopy(self.project.baseline))
            self._undo = self._undo[-100:]
            self._redo.clear()

    def undo(self):
        if self.project and self._undo:
            self._redo.append(copy.deepcopy(self.project.baseline))
            self.project.baseline = self._undo.pop()
            self.mark_dirty()
            self.emit("baseline")

    def redo(self):
        if self.project and self._redo:
            self._undo.append(copy.deepcopy(self.project.baseline))
            self.project.baseline = self._redo.pop()
            self.mark_dirty()
            self.emit("baseline")
