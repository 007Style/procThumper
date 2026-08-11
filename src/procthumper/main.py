import multiprocessing
import sys

from PyQt6.QtWidgets import QApplication

from procthumper.ui.main_window import MainWindow
from procthumper.ui.styles import GLOBAL_STYLESHEET


def main():
    # Required for frozen (PyInstaller) executables that use spawn: without
    # this call each worker process would re-execute the frozen entry point
    # and launch another copy of the GUI instead of running the worker target.
    multiprocessing.freeze_support()

    # Required on macOS/Windows with PyQt6 to avoid fork-related crashes.
    # Guarded with try/except in case the start method was already set
    # (e.g. when a subprocess re-imports this module).
    if sys.platform in ("darwin", "win32"):
        try:
            multiprocessing.set_start_method("spawn", force=True)
        except RuntimeError:
            pass  # already set

    app = QApplication(sys.argv)
    app.setApplicationName("procThumper")
    app.setOrganizationName("procThumper")
    app.setStyleSheet(GLOBAL_STYLESHEET)

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
