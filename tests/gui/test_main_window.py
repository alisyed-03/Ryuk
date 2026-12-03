"""Drive the real main window with pytest-qt (offscreen)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from PySide6.QtCore import QThreadPool, QTime
from PySide6.QtGui import QGuiApplication

from ryuk.config.settings import SettingsStore
from ryuk.core.dependencies import detect_dependencies
from ryuk.core.history import HistoryStore
from ryuk.core.models import AudioCodec, DownloadStatus, MediaKind, VideoContainer
from ryuk.gui.main_window import DOWNLOADS, HISTORY, HOME, MainWindow
from ryuk.gui.services import AppServices
from ryuk.gui.theme import apply_theme
from tests.integration.conftest import MediaServer, requires_ffmpeg

TIMEOUT_MS = 30_000


@pytest.fixture
def window(qtbot, qapp, tmp_path: Path) -> MainWindow:
    store = SettingsStore(tmp_path / "settings.json")
    store.update(
        download_dir=str(tmp_path / "downloads"),
        clipboard_monitoring=False,
        check_updates_on_start=False,
    )
    services = AppServices.create(
        settings=store,
        history=HistoryStore(tmp_path / "history.db"),
        deps=detect_dependencies(),
        pool=QThreadPool(),
    )
    apply_theme(qapp, "dark")
    win = MainWindow(services)
    qtbot.addWidget(win)
    win.show()
    yield win
    services.queue.cancel_all()
    services.pool.waitForDone(10_000)


def _fetch(qtbot, win: MainWindow, url: str) -> None:
    win.home.url_edit.setText(url)
    win.home.fetch_info()
    qtbot.waitUntil(lambda: not win.home.is_inspecting(), timeout=TIMEOUT_MS)


def _wait_jobs_done(qtbot, win: MainWindow) -> None:
    q = win.services.queue
    qtbot.waitUntil(
        lambda: q.jobs() and all(j.status.is_terminal for j in q.jobs()), timeout=TIMEOUT_MS
    )
    qtbot.wait(50)  # let queued signals reach the GUI thread


def _files(tmp_path: Path) -> list[str]:
    root = tmp_path / "downloads"
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def test_initial_state(window: MainWindow) -> None:
    assert window.stack.currentIndex() == HOME
    assert len(window.sidebar.buttons) == 4
    assert not window.home.fetch_button.isEnabled()
    assert not window.home.download_button.isEnabled()
    assert window.home.format_combo.count() == 3
    assert window.downloads.empty.isVisible() is False or not window.downloads.cards


def test_navigation(window: MainWindow) -> None:
    window.sidebar.buttons[HISTORY].click()
    assert window.stack.currentIndex() == HISTORY
    window.show_page(DOWNLOADS)
    assert window.sidebar.buttons[DOWNLOADS].isChecked()


def test_invalid_url_shows_error_banner(window: MainWindow) -> None:
    window.home.url_edit.setText("file:///etc/passwd")
    window.home.fetch_info()
    assert window.home.error_banner.isVisible()
    assert "aren't supported" in window.home.error_text.text()


def test_audio_mode_options(window: MainWindow) -> None:
    home = window.home
    home.kind_combo.setCurrentIndex(home.kind_combo.findData(MediaKind.AUDIO.value))
    home.format_combo.setCurrentIndex(home.format_combo.findData(AudioCodec.FLAC.value))
    assert home.current_format() is AudioCodec.FLAC
    assert not home.quality_combo.isEnabled()
    assert not home.gif_check.isEnabled()
    assert window.services.settings.settings.audio_codec == "flac"


@requires_ffmpeg
def test_full_download_with_gif_and_history(
    window: MainWindow, qtbot, media_server: MediaServer, tmp_path: Path
) -> None:
    home = window.home
    _fetch(qtbot, window, media_server.url("clip.mp4"))
    assert home.media_card.isVisible()
    assert home.media_title.text() == "clip"
    home.format_combo.setCurrentIndex(home.format_combo.findData(VideoContainer.MKV.value))
    assert home.gif_check.isEnabled()
    home.gif_check.setChecked(True)
    home.start_download()
    assert home.queued_label.isVisibleTo(home)
    assert window.stack.currentIndex() == DOWNLOADS  # the click visibly did something
    _wait_jobs_done(qtbot, window)

    assert _files(tmp_path) == ["clip [clip].gif", "clip [clip].mkv"]
    (job,) = window.services.queue.jobs()
    assert job.status is DownloadStatus.COMPLETED
    card = window.downloads.cards[job.id]
    assert card.pill.text() == "Completed"
    assert "GIF created" in card.detail.full_text()
    assert card.open_button.isVisibleTo(card)

    entries = window.services.history.list()
    assert len(entries) == 1 and entries[0].title == "clip"
    window.show_page(HISTORY)
    assert len(window.history.rows) == 1


@requires_ffmpeg
def test_gif_clip_for_long_video(
    window: MainWindow, qtbot, media_server: MediaServer, tmp_path: Path
) -> None:
    home = window.home
    _fetch(qtbot, window, media_server.url("long.mp4"))
    # Direct files report no length; sites like YouTube do. Give it the real one.
    assert home._media is not None
    home._set_media(dataclasses.replace(home._media, duration=12.0))
    home._update_controls()
    assert home.gif_needs_clip()  # 12 s video, over the 10 s limit
    assert home.gif_check.isEnabled()
    home.gif_check.setChecked(False)
    assert not home.gif_clip_row.isVisibleTo(home)
    home.gif_check.setChecked(True)
    assert home.gif_clip_row.isVisibleTo(home)
    assert home.gif_clip() == (0.0, 10.0)

    home.gif_start_edit.setTime(QTime(0, 0, 5))  # end follows, capped at the video's end
    assert home.gif_clip() == (5.0, 12.0)
    home.gif_end_edit.setTime(QTime(0, 0, 3))  # end before start: start moves back
    assert home.gif_clip() == (2.0, 3.0)
    home.set_gif_clip(1, 11)
    assert "10 s GIF" in home.gif_clip_hint.text()

    home.gif_check.setChecked(False)
    assert home.build_request().gif_clip is None
    home.gif_check.setChecked(True)
    request = home.build_request()
    assert request.make_gif and request.gif_clip == (1.0, 11.0)

    home.start_download()
    _wait_jobs_done(qtbot, window)
    (job,) = window.services.queue.jobs()
    assert job.status is DownloadStatus.COMPLETED
    assert _files(tmp_path) == ["long [long].gif", "long [long].mp4"]


@requires_ffmpeg
def test_playlist_selection_creates_jobs(
    window: MainWindow, qtbot, media_server: MediaServer, tmp_path: Path
) -> None:
    home = window.home
    _fetch(qtbot, window, media_server.url("multi.html"))
    assert home.entries_button.isVisibleTo(home)
    assert "2 of 2" in home.entries_button.text()
    home._selected_entries = [2]
    home._update_entries_button()
    home.start_download()
    _wait_jobs_done(qtbot, window)
    (job,) = window.services.queue.jobs()
    assert job.status is DownloadStatus.COMPLETED
    files = _files(tmp_path)
    assert len(files) == 1 and files[0].startswith("Two Clips/002 - ")


@requires_ffmpeg
def test_concurrent_downloads_and_badge(
    window: MainWindow, qtbot, slow_media_server: MediaServer
) -> None:
    window.services.queue.set_max_concurrent(2)
    home = window.home
    for _ in range(3):
        home.url_edit.setText(slow_media_server.url("big.mp4"))
        home.start_download()
    qtbot.waitUntil(lambda: window.services.queue.active_count() == 2, timeout=TIMEOUT_MS)
    assert window.services.queue.pending_count() == 1
    qtbot.waitUntil(
        lambda: window.sidebar.buttons[DOWNLOADS].badge.text() == "3", timeout=TIMEOUT_MS
    )
    assert "downloading" in window.windowTitle()
    window.services.queue.cancel_all()
    _wait_jobs_done(qtbot, window)
    assert all(j.status is DownloadStatus.CANCELLED for j in window.services.queue.jobs())


@requires_ffmpeg
def test_cancel_and_retry_from_card(
    window: MainWindow, qtbot, slow_media_server: MediaServer, tmp_path: Path
) -> None:
    home = window.home
    home.url_edit.setText(slow_media_server.url("big.mp4"))
    home.start_download()
    (job,) = window.services.queue.jobs()
    card = window.downloads.cards[job.id]
    q = window.services.queue
    qtbot.waitUntil(lambda: q.get(job.id).status is DownloadStatus.DOWNLOADING, timeout=TIMEOUT_MS)
    card.cancel_button.click()
    _wait_jobs_done(qtbot, window)
    assert q.get(job.id).status is DownloadStatus.CANCELLED
    assert card.retry_button.isVisibleTo(card)
    assert window.services.history.count() == 0  # cancellations aren't recorded

    card.retry_button.click()
    qtbot.waitUntil(lambda: q.get(job.id).status is DownloadStatus.COMPLETED, timeout=60_000)
    assert q.get(job.id).attempts == 2
    # History is written on the GUI thread once the finished signal arrives.
    qtbot.waitUntil(lambda: window.services.history.count() == 1, timeout=TIMEOUT_MS)


def test_failed_fetch_message(window: MainWindow, qtbot, media_server: MediaServer) -> None:
    _fetch(qtbot, window, media_server.url("missing.mp4"))
    assert window.home.error_banner.isVisible()
    assert "Traceback" not in window.home.error_text.text()
    assert not window.home.media_card.isVisible()


def test_clipboard_banner(window: MainWindow, qtbot) -> None:
    window.services.settings.update(clipboard_monitoring=True)
    QGuiApplication.clipboard().setText("watch this https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    qtbot.waitUntil(lambda: window.home.clip_banner.isVisible(), timeout=5000)
    assert "YouTube" in window.home.clip_text.text()
    window.home.clip_close.click()
    assert not window.home.clip_banner.isVisible()
    window._check_clipboard()  # dismissed links aren't offered again
    assert not window.home.clip_banner.isVisible()


def test_theme_switch(window: MainWindow, qapp) -> None:
    window.show_page(3)
    page = window.settings_page
    page.theme_combo.setCurrentIndex(page.theme_combo.findData("light"))
    assert qapp.property("ryukTheme") == "light"
    assert window.services.settings.settings.theme == "light"
    assert "#f5f6fa" in qapp.styleSheet()


def test_settings_concurrency_updates_queue(window: MainWindow) -> None:
    window.settings_page.concurrency.setValue(5)
    assert window.services.queue.max_concurrent == 5
    assert window.services.settings.settings.max_concurrent_downloads == 5


def test_invalid_proxy_rejected(window: MainWindow) -> None:
    page = window.settings_page
    page.proxy_edit.setText("nonsense")
    page._on_proxy()
    assert page.proxy_error.isVisibleTo(page)
    assert window.services.settings.settings.proxy == ""


def test_responsive_layout(window: MainWindow, qtbot) -> None:
    window.resize(1200, 800)
    qtbot.wait(20)
    assert window.home._wide is True
    window.resize(780, 700)
    qtbot.wait(20)
    window.home.resize(600, 700)
    assert window.home._wide is False


class FakeUpdater:
    def __init__(self) -> None:
        self.installed = None

    def check(self):
        from ryuk.core.pypi import WheelFile
        from ryuk.core.updater import UpdateCheck

        wheel = WheelFile("yt-dlp", "2099.1.1", "f.whl", "https://x/f.whl", "0" * 64, 10)
        return UpdateCheck(current="2026.1.1", latest="2099.1.1", wheel=wheel)

    def install(self, check, progress=None, cancel=None):
        progress(5, 10)
        self.installed = check.latest
        return check.latest


def test_components_update_flow(window: MainWindow, qtbot) -> None:
    comp = window.components
    comp.updater = FakeUpdater()
    comp.check_for_updates()
    qtbot.waitUntil(lambda: not comp.is_busy(), timeout=5000)
    assert comp.ytdlp.button.text() == "Update to 2099.1.1"
    assert window.sidebar.buttons[3].badge.isVisibleTo(window.sidebar.buttons[3])
    comp.ytdlp.button.click()
    qtbot.waitUntil(lambda: not comp.is_busy(), timeout=5000)
    assert comp.updater.installed == "2099.1.1"
    assert comp.restart_button.isVisibleTo(comp)
    assert "Restart" in comp.ytdlp.status.text()


def test_components_tool_install(window: MainWindow, qtbot, monkeypatch, tmp_path: Path) -> None:
    from ryuk.core import tools

    calls = []

    def fake_install(name, progress, cancel):
        calls.append(name)
        progress(1, 2)
        return [tmp_path / name]

    monkeypatch.setattr(tools, "install_tool", fake_install)
    comp = window.components
    comp.deno.button.click()
    qtbot.waitUntil(lambda: not comp.is_busy(), timeout=5000)
    assert calls == ["deno"]
    assert comp.deno.button.isEnabled()


def test_components_failure_message(window: MainWindow, qtbot, monkeypatch) -> None:
    from ryuk.core import tools
    from ryuk.core.errors import NetworkError

    def boom(name, progress, cancel):
        raise NetworkError()

    monkeypatch.setattr(tools, "install_tool", boom)
    comp = window.components
    comp.deno.button.click()
    qtbot.waitUntil(lambda: not comp.is_busy(), timeout=5000)
    assert "Installation failed" in comp.deno.status.text()
    assert "internet" in comp.deno.status.text()


def test_keyboard_shortcuts(window: MainWindow, qtbot, media_server: MediaServer) -> None:
    from PySide6.QtCore import Qt

    from ryuk.gui.main_window import SETTINGS

    qtbot.keyClick(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    assert window.stack.currentIndex() == HISTORY
    qtbot.keyClick(window, Qt.Key.Key_Comma, Qt.KeyboardModifier.ControlModifier)
    assert window.stack.currentIndex() == SETTINGS

    QGuiApplication.clipboard().setText(f"look: {media_server.url('clip.mp4')} !")
    qtbot.keyClick(
        window,
        Qt.Key.Key_V,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    assert window.stack.currentIndex() == HOME
    assert window.home.url_edit.text() == media_server.url("clip.mp4")
    qtbot.waitUntil(lambda: not window.home.is_inspecting(), timeout=TIMEOUT_MS)


def test_shortcuts_dialog_lists_entries(window: MainWindow, qtbot, monkeypatch) -> None:
    from ryuk.gui.main_window import SHORTCUTS, ShortcutsDialog

    shown: list[int] = []
    monkeypatch.setattr(ShortcutsDialog, "exec", lambda self: shown.append(1) or 0)
    window.settings_page.shortcuts_requested.emit()
    assert shown == [1]
    dialog = ShortcutsDialog(window)
    qtbot.addWidget(dialog)
    texts = {lbl.text() for lbl in dialog.findChildren(type(window.home.site_label))}
    assert all(keys in texts for keys, _ in SHORTCUTS)


def test_drop_link_fetches(window: MainWindow, qtbot, media_server: MediaServer) -> None:
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDropEvent

    mime = QMimeData()
    mime.setUrls([QUrl(media_server.url("clip.mp4"))])
    event = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window.dropEvent(event)
    assert window.home.url_edit.text() == media_server.url("clip.mp4")
    qtbot.waitUntil(lambda: not window.home.is_inspecting(), timeout=TIMEOUT_MS)
    assert window.home.media_card.isVisible()

    text_only = QMimeData()
    text_only.setText("not a link")
    rejected = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        text_only,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    assert window._dropped_url(rejected) is None
