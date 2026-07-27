"""Application entry point."""

from __future__ import annotations

import ctypes
import multiprocessing as mp
import sys

from PySide6.QtWidgets import QApplication

from . import APP_NAME, APP_ORG, __version__, theme
from .mainwindow import MainWindow
from .widgets.icons import app_icon


def _set_app_user_model_id() -> None:
    """Give Windows an explicit identity so the taskbar shows our own icon
    instead of the generic Python one."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            f"{APP_ORG}.{APP_NAME}.{__version__}")
    except Exception:  # noqa: BLE001 — cosmetic only
        pass


def main() -> int:
    # Must come first: PyInstaller re-executes the frozen binary for every
    # child process, and without this each stress worker would relaunch the
    # whole GUI instead of running its target.
    mp.freeze_support()
    mp.set_start_method("spawn", force=True)

    # Diagnostic mode: no GUI, writes a capability report to a file. Handled
    # after freeze_support so it works in the packaged build too.
    if "--selftest" in sys.argv[1:]:
        from .selftest import run
        return run()

    _set_app_user_model_id()

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ORG)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(app_icon())
    app.setStyleSheet(theme.STYLESHEET)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
