"""Application entry point."""

from __future__ import annotations

import logging
import sys
import traceback
from types import TracebackType

from ryuk import __app_name__, __version__
from ryuk.utils.logging_setup import setup_logging

log = logging.getLogger(__name__)


def _install_excepthook() -> None:
    """Log uncaught exceptions and show a dialog instead of silently dying."""

    def hook(exc_type: type[BaseException], exc: BaseException, tb: TracebackType | None) -> None:
        log.critical("Uncaught exception", exc_info=(exc_type, exc, tb))
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance() is not None:
                QMessageBox.critical(
                    None,
                    f"{__app_name__} error",
                    "An unexpected error occurred. Details were written to the log file.\n\n"
                    + "".join(traceback.format_exception_only(exc_type, exc)).strip(),
                )
        except Exception:
            pass

    sys.excepthook = hook


def main(argv: list[str] | None = None) -> int:
    log_path = setup_logging()
    log.info("Starting %s %s (log: %s)", __app_name__, __version__, log_path)
    _install_excepthook()

    from PySide6.QtWidgets import QApplication

    from ryuk.gui.main_window import MainWindow

    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(__app_name__)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
