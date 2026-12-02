"""Application entry point."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import traceback
from importlib import resources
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


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="ryuk", description="Ryuk media downloader")
    parser.add_argument("--version", action="version", version=f"{__app_name__} {__version__}")
    parser.add_argument("--debug", action="store_true", help="verbose logging")
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="start up, verify bundled components, print a JSON report and exit",
    )
    parser.add_argument(
        "--self-test-url",
        metavar="URL",
        help="with --self-test: also download URL as MKV (+GIF) and MP3 into a temp folder",
    )
    parser.add_argument(
        "--report",
        metavar="FILE",
        help="with --self-test: also write the JSON report to FILE (windowed builds have no stdout)",
    )
    # Qt may append its own arguments (e.g. -platform); ignore unknown ones.
    args, _unknown = parser.parse_known_args(argv)
    return args


def app_icon_path() -> str:
    return str(resources.files("ryuk") / "assets" / "ryuk.png")


def _self_test_download(url: str) -> dict[str, object]:
    import tempfile
    from pathlib import Path

    from ryuk.core.engine import DownloadEngine
    from ryuk.core.models import (
        AudioCodec,
        DownloadRequest,
        DownloadStatus,
        MediaKind,
        VideoContainer,
    )

    results: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="ryuk-selftest-") as tmp:
        requests = {
            "video": DownloadRequest(
                url=url, destination=Path(tmp), container=VideoContainer.MKV, make_gif=True
            ),
            "audio": DownloadRequest(
                url=url, destination=Path(tmp), kind=MediaKind.AUDIO, audio_codec=AudioCodec.MP3
            ),
        }
        for name, request in requests.items():
            result = DownloadEngine().download(request)
            results[name] = {
                "ok": result.status is DownloadStatus.COMPLETED,
                "files": sorted(p.suffix for p in result.files),
                "error": result.error,
            }
    return results


def self_test(app: object, url: str | None = None, report_path: str | None = None) -> int:
    """Smoke-test a packaged build: imports, extractors, binaries and the UI."""
    import yt_dlp
    from yt_dlp.extractor import gen_extractor_classes

    from ryuk.core.dependencies import detect_dependencies
    from ryuk.gui.main_window import MainWindow
    from ryuk.gui.services import AppServices

    deps = detect_dependencies(probe_versions=True)
    services = AppServices.create(deps=deps)
    services.settings.update(check_updates_on_start=False, clipboard_monitoring=False)
    window = MainWindow(services)
    window.show()
    app.processEvents()  # type: ignore[attr-defined]
    import platform

    report: dict[str, object] = {
        "ryuk": __version__,
        "platform": sys.platform,
        "machine": platform.machine(),
        "frozen": bool(getattr(sys, "frozen", False)),
        "yt_dlp": yt_dlp.version.__version__,
        "extractors": sum(1 for _ in gen_extractor_classes()),
        "ffmpeg": deps.ffmpeg.version,
        "ffprobe": deps.ffprobe.version,
        "deno": deps.deno.version,
        "ffmpeg_path": str(deps.ffmpeg.path) if deps.ffmpeg.path else None,
        "deno_path": str(deps.deno.path) if deps.deno.path else None,
        "window": window.windowTitle(),
    }
    window.close()
    ok = int(str(report["extractors"])) > 1000
    if url:
        downloads = _self_test_download(url)
        report["downloads"] = downloads
        ok = ok and all(d["ok"] for d in downloads.values())  # type: ignore[index]
    report["ok"] = ok
    text = json.dumps(report, indent=2)
    if report_path:
        from pathlib import Path

        Path(report_path).write_text(text, encoding="utf-8")
    if sys.stdout is not None:
        print(text)
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    args = _parse_args(argv[1:])
    log_path = setup_logging(debug=args.debug or None)
    log.info("Starting %s %s (log: %s)", __app_name__, __version__, log_path)
    _install_excepthook()

    # Must happen before anything imports yt_dlp (ryuk.core does).
    from ryuk.bootstrap import activate_overlay

    overlay = activate_overlay()
    if overlay.active_version:
        log.info("yt-dlp %s (updated; bundled %s)", overlay.active_version, overlay.bundled_version)

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from ryuk.gui.main_window import MainWindow
    from ryuk.gui.services import AppServices
    from ryuk.gui.theme import apply_theme

    app = QApplication(argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(__app_name__)
    app.setWindowIcon(QIcon(app_icon_path()))

    if args.self_test:
        return self_test(app, args.self_test_url, args.report)

    services = AppServices.create()
    apply_theme(app, services.settings.settings.theme)
    window = MainWindow(services)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
