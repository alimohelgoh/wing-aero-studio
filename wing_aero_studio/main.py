"""Wing Aero Studio entry point."""
import multiprocessing
import os
import sys

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    os.environ.setdefault("QT_API", "pyside6")
    if os.name == "nt":
        # keep the program light even when Windows uses dark mode
        os.environ["QT_QPA_PLATFORM"] = "windows:darkmode=0"
    from PySide6.QtWidgets import QApplication
    from wing_aero_studio.ui import theme
    from wing_aero_studio.ui.state import setup_logging
    from wing_aero_studio.ui.icons import app_icon
    from wing_aero_studio.ui.main_window import MainWindow

    setup_logging()
    theme.apply_mpl_style()
    app = QApplication(sys.argv)
    app.setApplicationName("Wing Aero Studio")
    app.setOrganizationName("WingAeroStudio")
    theme.apply(app)
    app.setWindowIcon(app_icon())
    win = MainWindow()
    win.show()
    if len(sys.argv) > 1 and sys.argv[1].lower().endswith(".waproj") and win.state.license:
        win.open_project(sys.argv[1])
    sys.exit(app.exec())


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
