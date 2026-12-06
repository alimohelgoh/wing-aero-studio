"""Light theme and publication-style plot settings."""
import matplotlib as mpl

# Microsoft Fluent 2 colour tokens (light theme)
WHITE = "#FFFFFF"
BG = "#FAFAFA"            # neutral background 2
BG3 = "#F5F5F5"           # neutral background 3
BORDER = "#E0E0E0"        # neutral stroke 2
BORDER_DARK = "#D1D1D1"   # neutral stroke 1
TEXT = "#242424"          # neutral foreground 1
MUTED = "#616161"         # neutral foreground 2
ACCENT = "#0F6CBD"        # brand background
ACCENT_HOVER = "#115EA3"
ACCENT_PRESSED = "#0C3B5E"
ACCENT_LIGHT = "#EBF3FC"  # brand background 2
SELECT = "#CFE4FA"
OK = "#107C10"            # success foreground
WARN = "#BC4B09"          # warning foreground
BAD = "#C50F1F"           # danger foreground

QSS = f"""
* {{ font-family: 'Segoe UI', 'Segoe UI Variable Text', Arial; font-size: 9pt; color: {TEXT}; }}
QMainWindow, QWidget#Root, QDialog {{ background: {WHITE}; }}
QWidget {{ selection-background-color: {SELECT}; selection-color: {TEXT}; }}
QWidget#TopBar {{ background: {WHITE}; border-bottom: 1px solid {BORDER}; }}
QToolButton#Quick {{ border: none; padding: 3px; border-radius: 4px; background: transparent; }}
QToolButton#Quick:hover {{ background: {BG3}; }}
QToolButton#FileBtn {{ background: {ACCENT}; color: white; border: none; border-radius: 0; padding: 5px 20px; font-weight: 600; }}
QToolButton#FileBtn:hover {{ background: {ACCENT_HOVER}; }}
QToolButton#FileBtn:checked {{ background: {ACCENT_PRESSED}; }}
QToolButton#Tab {{ border: none; border-bottom: 2px solid transparent; padding: 5px 14px; color: {MUTED}; background: transparent; }}
QToolButton#Tab:hover:enabled {{ color: {TEXT}; }}
QToolButton#Tab:checked {{ color: {ACCENT}; border-bottom: 2px solid {ACCENT}; font-weight: 600; }}
QToolButton#Tab:disabled {{ color: #BDBDBD; }}
QWidget#Backstage {{ background: {WHITE}; }}
QListWidget#BackNav {{ border: none; border-right: 1px solid {BORDER}; background: {BG3}; outline: 0; padding-top: 6px; }}
QListWidget#BackNav::item {{ padding: 7px 14px; border: none; border-left: 3px solid transparent; color: {TEXT}; }}
QListWidget#BackNav::item:hover {{ background: #EBEBEB; }}
QListWidget#BackNav::item:selected {{ background: {WHITE}; border-left: 3px solid {ACCENT}; color: {ACCENT}; font-weight: 600; }}
QListWidget#BackNav::item:disabled {{ color: #BDBDBD; }}
QLabel {{ background: transparent; }}
QLabel#H1 {{ font-size: 14pt; font-weight: 600; }}
QLabel#H2 {{ font-size: 10.5pt; font-weight: 600; }}
QLabel#Muted, QLabel#Caption {{ color: {MUTED}; }}
QLabel#Caption {{ padding: 2px 4px; }}
QLabel#Value {{ font-weight: 600; }}
QStatusBar {{ background: {BG3}; border-top: 1px solid {BORDER}; }}
QStatusBar QLabel {{ color: {MUTED}; padding: 0 6px; }}
QPushButton {{ background: {WHITE}; border: 1px solid {BORDER_DARK}; border-radius: 4px; padding: 4px 12px; min-height: 18px; }}
QPushButton:hover {{ background: {BG3}; border-color: #C7C7C7; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: #BDBDBD; border-color: {BORDER}; background: {BG}; }}
QPushButton#Primary {{ background: {ACCENT}; border-color: {ACCENT}; color: white; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#Primary:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton#Primary:disabled {{ background: #C7DDF2; border-color: #C7DDF2; color: white; }}
QToolButton#Tile {{ background: {WHITE}; border: 1px solid {BORDER}; border-radius: 4px; padding: 8px 4px 6px 4px; }}
QToolButton#Tile:hover {{ background: {ACCENT_LIGHT}; border-color: #B4D6FA; }}
QLineEdit, QComboBox, QPlainTextEdit, QTextEdit, QDateEdit, QTextBrowser {{ background: {WHITE}; color: {TEXT};
    border: 1px solid {BORDER_DARK}; border-bottom: 1px solid #A0A0A0; border-radius: 4px; padding: 3px 5px; }}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QDateEdit:focus {{ border-bottom: 2px solid {ACCENT}; }}
QLineEdit:disabled, QComboBox:disabled {{ background: {BG}; color: #BDBDBD; }}
QTextBrowser {{ border: none; }}
QComboBox {{ padding-right: 22px; }}
QComboBox::drop-down {{ border: none; width: 22px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url(CHEVRON_ICON); width: 12px; height: 12px; }}
QSpinBox {{ min-height: 20px; }}
QComboBox QAbstractItemView {{ background: {WHITE}; color: {TEXT}; border: 1px solid {BORDER_DARK}; selection-background-color: {SELECT}; }}
QTableWidget, QTableView, QListWidget, QTreeWidget {{ background: {WHITE}; color: {TEXT}; alternate-background-color: {BG};
    border: 1px solid {BORDER}; gridline-color: {BORDER}; selection-background-color: {SELECT}; selection-color: {TEXT}; }}
QTableView::item:selected, QListWidget::item:selected {{ background: {SELECT}; color: {TEXT}; }}
QHeaderView {{ background: {BG3}; }}
QHeaderView::section {{ background: {BG3}; color: {TEXT}; border: none; border-bottom: 1px solid {BORDER};
    border-right: 1px solid {BORDER}; padding: 4px 6px; font-weight: 600; }}
QTableCornerButton::section {{ background: {BG3}; border: none; }}
QAbstractScrollArea {{ background: {WHITE}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: {WHITE}; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; top: -1px; background: {WHITE}; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; border: none; border-bottom: 2px solid transparent; padding: 6px 12px; margin-right: 2px; color: {MUTED}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; font-weight: 600; }}
QTabBar::tab:hover {{ color: {TEXT}; background: {BG3}; }}
QGroupBox {{ background: {WHITE}; border: 1px solid {BORDER}; border-radius: 4px; margin-top: 10px; padding: 8px 8px 6px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; padding: 0 3px; font-weight: 600; color: {TEXT}; background: {WHITE}; }}
QCheckBox {{ background: transparent; spacing: 6px; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid #616161; border-radius: 3px; background: {WHITE}; }}
QCheckBox::indicator:hover {{ border-color: {TEXT}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url(CHECK_ICON); }}
QCheckBox::indicator:disabled {{ border-color: #C7C7C7; background: {BG}; }}
QProgressBar {{ background: {BORDER}; border: none; border-radius: 2px; height: 6px; text-align: center; font-size: 8pt; color: {TEXT}; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 2px; }}
QSplitter::handle {{ background: {BG3}; }}
QScrollBar:vertical {{ background: {WHITE}; width: 10px; }}
QScrollBar::handle:vertical {{ background: #C7C7C7; min-height: 24px; border-radius: 4px; margin: 2px; }}
QScrollBar:horizontal {{ background: {WHITE}; height: 10px; }}
QScrollBar::handle:horizontal {{ background: #C7C7C7; min-width: 24px; border-radius: 4px; margin: 2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolBar {{ background: {WHITE}; border: none; border-bottom: 1px solid {BORDER}; spacing: 2px; padding: 2px 6px; }}
QToolBar QToolButton {{ padding: 3px; border-radius: 4px; background: transparent; }}
QToolBar QToolButton:hover {{ background: {BG3}; }}
QToolBar QToolButton:checked {{ background: {SELECT}; }}
QToolBar QLabel {{ color: {MUTED}; }}
QToolTip {{ background: {WHITE}; color: {TEXT}; border: 1px solid {BORDER_DARK}; padding: 4px; }}
QMenu {{ background: {WHITE}; color: {TEXT}; border: 1px solid {BORDER_DARK}; }}
QMenu::item:selected {{ background: {BG3}; }}
QMessageBox, QInputDialog, QFileDialog {{ background: {WHITE}; }}
QFrame#Line {{ background: {BORDER}; max-height: 1px; min-height: 1px; }}
"""

def light_palette():
    """Fixed light palette so Windows dark mode never leaks into the program."""
    from PySide6.QtGui import QPalette, QColor
    p = QPalette()
    c = QColor
    for group in (QPalette.Active, QPalette.Inactive):
        p.setColor(group, QPalette.Window, c(WHITE))
        p.setColor(group, QPalette.WindowText, c(TEXT))
        p.setColor(group, QPalette.Base, c(WHITE))
        p.setColor(group, QPalette.AlternateBase, c(BG))
        p.setColor(group, QPalette.Text, c(TEXT))
        p.setColor(group, QPalette.Button, c(WHITE))
        p.setColor(group, QPalette.ButtonText, c(TEXT))
        p.setColor(group, QPalette.BrightText, c(WHITE))
        p.setColor(group, QPalette.Highlight, c(SELECT))
        p.setColor(group, QPalette.HighlightedText, c(TEXT))
        p.setColor(group, QPalette.ToolTipBase, c(WHITE))
        p.setColor(group, QPalette.ToolTipText, c(TEXT))
        p.setColor(group, QPalette.PlaceholderText, c("#707070"))
        p.setColor(group, QPalette.Link, c(ACCENT))
        p.setColor(group, QPalette.Light, c(WHITE))
        p.setColor(group, QPalette.Midlight, c(BG3))
        p.setColor(group, QPalette.Mid, c(BORDER_DARK))
        p.setColor(group, QPalette.Dark, c("#A0A0A0"))
        p.setColor(group, QPalette.Shadow, c("#808080"))
    for role, col in ((QPalette.WindowText, "#BDBDBD"), (QPalette.Text, "#BDBDBD"), (QPalette.ButtonText, "#BDBDBD"),
                      (QPalette.Base, BG), (QPalette.Window, WHITE), (QPalette.Button, BG)):
        p.setColor(QPalette.Disabled, role, c(col))
    return p


def qss():
    """Style sheet with the check-mark image path filled in."""
    import os
    from .icons import _DIR
    path = os.path.join(_DIR, "check_white.svg").replace("\\", "/")
    chev = os.path.join(_DIR, "chevron_down.svg").replace("\\", "/")
    return QSS.replace("CHECK_ICON", path).replace("CHEVRON_ICON", chev)


def apply(app):
    """Light theme for the whole application, independent of the Windows colour mode."""
    try:
        from PySide6.QtCore import Qt
        hints = app.styleHints()
        if hasattr(hints, "setColorScheme"):
            hints.setColorScheme(Qt.ColorScheme.Light)
    except Exception:
        pass
    app.setStyle("Fusion")
    app.setPalette(light_palette())
    app.setStyleSheet(qss())


# Publication style: white, black lines heavier than the axes, outward ticks, offset axes,
# no grid, direct labels, axis labels parallel to the axis with units in parentheses.
LINE_STYLES = ["-", "--", ":", "-."]
GRAYS = ["#000000", "#000000", "#000000", "#000000", "#555555", "#555555", "#555555"]
MARKERS = ["o", "o", "s", "s", "^", "^", "D"]
MARKER_FILLED = [True, False, True, False, True, False, True]


def apply_mpl_style():
    mpl.rcParams.update({
        "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white",
        "font.family": "sans-serif", "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "font.size": 9, "axes.labelsize": 9, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5,
        "axes.edgecolor": "black", "axes.linewidth": 0.8, "axes.labelcolor": "black",
        "axes.grid": False, "axes.spines.top": False, "axes.spines.right": False,
        "axes.titlesize": 9, "axes.titleweight": "normal", "axes.titlelocation": "left",
        "xtick.direction": "out", "ytick.direction": "out", "xtick.major.size": 4,
        "ytick.major.size": 4, "xtick.major.width": 0.8, "ytick.major.width": 0.8,
        "xtick.color": "black", "ytick.color": "black", "lines.linewidth": 1.6,
        "lines.markersize": 5, "legend.frameon": False, "legend.fontsize": 8.5,
        "savefig.dpi": 300, "savefig.bbox": "tight", "axes.unicode_minus": True,
        "image.cmap": "viridis", "mathtext.default": "regular",
    })
