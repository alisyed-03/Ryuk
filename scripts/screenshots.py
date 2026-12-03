"""Render README screenshots of the real UI into docs/images/.

Runs offscreen: it serves FFmpeg-generated media from a local HTTP server and
drives the real main window (real downloads, queue and history). The media
preview uses a made-up title and thumbnail so no third-party content appears
in the images.

    python scripts/screenshots.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from PySide6.QtCore import QEventLoop, QThreadPool, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from tests.integration.conftest import _make_media, _serve  # noqa: E402

OUT = ROOT / "docs" / "images"


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def until(cond, timeout_ms: int = 30_000) -> None:  # type: ignore[no-untyped-def]
    end = time.monotonic() + timeout_ms / 1000
    while not cond() and time.monotonic() < end:
        wait(50)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="ryuk-shots-"))
    os.environ["RYUK_HOME"] = str(tmp / "home")
    media = tmp / "media"
    media.mkdir()
    _make_media(media)

    app = QApplication(sys.argv)
    thumb = QPixmap(640, 360)
    painter = QPainter(thumb)
    grad = QLinearGradient(0, 0, 640, 360)
    for stop, color in ((0, "#3a1c71"), (0.5, "#d76d77"), (1, "#ffaf7b")):
        grad.setColorAt(stop, QColor(color))
    painter.fillRect(0, 0, 640, 360, grad)
    painter.end()
    thumb.save(str(media / "thumb.jpg"))

    # Keep the generators referenced: closing them stops the servers.
    servers = [_serve(media, None), _serve(media, 150_000)]
    server, slow = (next(gen) for gen in servers)

    from ryuk.config.settings import SettingsStore
    from ryuk.core.history import HistoryStore
    from ryuk.core.models import MediaInfo
    from ryuk.gui.main_window import DOWNLOADS, HISTORY, HOME, SETTINGS, MainWindow
    from ryuk.gui.services import AppServices
    from ryuk.gui.theme import apply_theme

    store = SettingsStore(tmp / "settings.json")
    store.update(
        download_dir=str(tmp / "Downloads"),
        clipboard_monitoring=False,
        check_updates_on_start=False,
    )
    services = AppServices.create(
        settings=store, history=HistoryStore(tmp / "history.db"), pool=QThreadPool()
    )
    apply_theme(app, "dark")
    win = MainWindow(services)
    win.resize(1180, 800)
    win.show()

    # Real downloads populate history (one success, one friendly failure).
    for name in ("clip.mp4", "missing.mp4"):
        win.home.url_edit.setText(server.url(name))
        win.home.start_download()
    until(lambda: all(j.status.is_terminal for j in services.queue.jobs()))
    # Throttled downloads stay active for the Downloads page.
    for _ in range(3):
        win.home.url_edit.setText(slow.url("big.mp4"))
        win.home.start_download()

    win.home.url_edit.setText("https://videos.example.com/watch/desktop-apps")
    info = MediaInfo(
        url=win.home.url_edit.text(),
        title="Building a Desktop App with Python & Qt — Full Walkthrough",
        extractor="Example",
        webpage_url=win.home.url_edit.text(),
        uploader="Example Channel",
        duration=1394.0,
        thumbnail=server.url("thumb.jpg"),
        heights=(2160, 1440, 1080, 720, 480, 360),
        subtitle_languages=("en", "es", "fr"),
    )
    win.home._set_media(info)
    win.home.gif_check.setChecked(True)  # show the GIF clip picker
    win.home.set_gif_clip(192, 200)
    win.home._update_controls()
    wait(1500)
    shots = [
        ("home-dark.png", HOME, "dark", (1180, 800)),
        ("downloads-dark.png", DOWNLOADS, "dark", (1180, 800)),
        ("history-dark.png", HISTORY, "dark", (1180, 800)),
        ("home-light.png", HOME, "light", (1180, 800)),
        ("settings-light.png", SETTINGS, "light", (1180, 800)),
    ]
    for filename, page, theme, size in shots:
        win.set_theme(theme)
        win.resize(*size)
        win.show_page(page)
        wait(500)
        win.grab().save(str(OUT / filename))
        print("wrote", OUT / filename)

    services.queue.cancel_all()
    services.pool.waitForDone(5000)
    sys.stdout.flush()
    os._exit(0)  # skip interpreter teardown of the throwaway HTTP servers


if __name__ == "__main__":
    main()
