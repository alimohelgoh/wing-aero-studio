"""Icons: Microsoft Fluent UI System Icons (MIT License), recoloured at run time."""
import os
import re
import sys

from PySide6.QtCore import QByteArray, Qt, QRectF
from PySide6.QtGui import QIcon, QPixmap, QPainter
from PySide6.QtSvg import QSvgRenderer


def _icon_dir():
    base = getattr(sys, "_MEIPASS", None)
    if base:
        p = os.path.join(base, "wing_aero_studio", "ui", "fluent")
        if os.path.isdir(p):
            return p
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "fluent")


_DIR = _icon_dir()
_SVG: dict[str, str] = {}
DEFAULT = "#424242"     # Fluent neutral foreground 2
BRAND = "#0F6CBD"       # Fluent brand blue


def _svg(name):
    if name not in _SVG:
        try:
            with open(os.path.join(_DIR, name + ".svg"), encoding="utf-8") as fh:
                _SVG[name] = fh.read()
        except OSError:
            _SVG[name] = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"></svg>'
    return _SVG[name]


def _render(svg, s):
    r = QSvgRenderer(QByteArray(svg.encode()))
    pm = QPixmap(s, s)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(0, 0, s, s))
    p.end()
    return pm


def icon(name: str, color: str = BRAND, size: int = 20, disabled: str = "#BDBDBD") -> QIcon:
    raw = _svg(name)
    ic = QIcon()
    for col, mode in ((color, QIcon.Normal), (disabled, QIcon.Disabled)):
        svg = re.sub(r"<svg\b", f'<svg fill="{col}"', raw, count=1).replace("currentColor", col)
        for s in (size, size * 2):
            ic.addPixmap(_render(svg, s), mode)
    return ic


def app_icon() -> QIcon:
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
           '<rect width="64" height="64" rx="12" fill="#0F6CBD"/>'
           '<g fill="none" stroke="white" stroke-width="4" stroke-linecap="round">'
           '<path d="M9 27c9 15 24 15 33 8"/><path d="M9 27c11 0 23 2 33 8"/>'
           '<path d="M45 30l9-12M48 40l7-9"/></g></svg>')
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(_render(svg, s))
    return ic


# matplotlib navigation toolbar: replace its icons with Fluent ones
TOOLBAR_MAP = {"Home": "home", "Back": "back", "Forward": "forward", "Pan": "pan", "Zoom": "zoom",
               "Save": "save"}
TOOLBAR_TIPS = {"Home": "Reset view", "Back": "Previous view", "Forward": "Next view",
                "Pan": "Pan with the left button, zoom with the right", "Zoom": "Zoom to a rectangle",
                "Save": "Save the figure as PNG, SVG or PDF"}
