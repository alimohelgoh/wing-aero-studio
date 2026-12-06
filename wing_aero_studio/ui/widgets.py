"""Small shared widgets."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtWidgets import (QLabel, QLineEdit, QPushButton, QTableWidgetItem, QFrame, QWidget,
                               QHBoxLayout, QVBoxLayout, QToolButton, QSizePolicy)

from .icons import icon


def fmt(v, d=3):
    try:
        if v is None or (isinstance(v, float) and not np.isfinite(v)):
            return ""
        if d is None:
            if abs(v) < 1e-3 and v != 0:
                return f"{v:.3g}"
            s = f"{v:,.3f}".rstrip("0").rstrip(".")
            return "0" if s in ("-0", "") else s
        return f"{v:,.{d}f}"
    except Exception:
        return str(v)


def label(text, name=None, wrap=False):
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def button(text, slot=None, ic=None, primary=False, tip=None):
    b = QPushButton(text)
    if ic:
        b.setIcon(icon(ic, "white" if primary else "#0F6CBD", 16))
        b.setIconSize(QSize(16, 16))
    if primary:
        b.setObjectName("Primary")
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    return b


def tool(text, slot=None, ic=None, tip=None):
    b = QToolButton()
    b.setText(text)
    if ic:
        b.setIcon(icon(ic, "#0F6CBD", 18))
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    return b


def hline():
    f = QFrame()
    f.setObjectName("Line")
    return f


def tile(text, ic, slot):
    b = QToolButton()
    b.setObjectName("Tile")
    b.setText(text)
    b.setIcon(icon(ic, "#0F6CBD", 32))
    b.setIconSize(QSize(32, 32))
    b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
    b.setFixedSize(124, 104)
    b.clicked.connect(slot)
    return b


class NumEdit(QLineEdit):
    """Numeric field with value()/setValue()/valueChanged, arrow keys and wheel step."""
    valueChanged = Signal(float)

    def __init__(self, lo, hi, val, dec=1, step=1.0, suffix=""):
        super().__init__()
        self.lo, self.hi, self.dec, self.step, self.suffix = lo, hi, dec, step, suffix
        self._v = None
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.editingFinished.connect(self._commit)
        self.setValue(val)

    def _fmt(self, v):
        if self.dec < 0:
            return f"{v:.4g}"
        return f"{v:.{self.dec}f}"

    def value(self):
        return self._v

    def setValue(self, v, emit=False):
        v = float(min(max(v, self.lo), self.hi))
        changed = v != self._v
        self._v = v
        self.setText(self._fmt(v))
        if emit and changed:
            self.valueChanged.emit(v)

    def _commit(self):
        try:
            self.setValue(float(self.text().replace(",", ".").strip()), emit=True)
        except ValueError:
            self.setText(self._fmt(self._v))

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Up, Qt.Key_Down):
            self._commit()
            self.setValue(self._v + (self.step if e.key() == Qt.Key_Up else -self.step), emit=True)
            return
        super().keyPressEvent(e)

    def wheelEvent(self, e):
        if self.hasFocus():
            self.setValue(self._v + (self.step if e.angleDelta().y() > 0 else -self.step), emit=True)
            e.accept()
        else:
            e.ignore()


class NumItem(QTableWidgetItem):
    def __init__(self, value, d=3):
        is_num = isinstance(value, (int, float, np.floating, np.integer)) and not isinstance(value, bool)
        super().__init__(fmt(value, d) if is_num else ("" if value is None else str(value)))
        self._v = value
        if is_num:
            self.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

    def __lt__(self, other):
        try:
            return float(self._v) < float(other._v)
        except Exception:
            return str(self._v) < str(getattr(other, "_v", other.text()))


class PageHeader(QWidget):
    """Toolbar row at the top of a page."""

    def __init__(self, title):
        super().__init__()
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(12, 8, 12, 6)
        t = label(title, "H1")
        self.lay.addWidget(t)
        self.lay.addSpacing(16)
        self.right = QHBoxLayout()
        self.right.setSpacing(6)
        self.lay.addLayout(self.right)
        self.lay.addStretch(1)

    def add(self, w):
        self.right.addWidget(w)
        return w
