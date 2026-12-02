"""Drive the real main window with pytest-qt (offscreen)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QThreadPool
from PySide6.QtGui import QGuiApplication

from ryuk.config.settings import SettingsStore
from ryuk.core.dependencies import detect_dependencies
from ryuk.core.models import AudioCodec, MediaKind, VideoContainer
from ryuk.gui.main_window import MainWindow
from tests.integration.conftest import MediaServer, requires_ffmpeg

TIMEOUT_MS = 30_000


@pytest.fixture
def window(qtbot, tmp_path: Path) -> MainWindow:
    store = SettingsStore(tmp_path / "settings.json")
    store.update(download_dir=str(tmp_path / "downloads"))
    pool = QThreadPool()
    win = MainWindow(settings_store=store, dependencies=detect_dependencies(), thread_pool=pool)
    qtbot.addWidget(win)
    yield win
    pool.waitForDone(10_000)


def _fetch(qtbot, win: MainWindow, url: str) -> None:
    win.url_edit.setText(url)
    win.fetch_info()
    qtbot.waitUntil(lambda: not win._inspect_workers, timeout=TIMEOUT_MS)


def _download(qtbot, win: MainWindow) -> None:
    win.start_download()
    assert win._download is not None
    qtbot.waitUntil(lambda: win._download is None, timeout=TIMEOUT_MS)


def test_initial_state(window: MainWindow) -> None:
    assert not window.fetch_button.isEnabled()
    assert not window.download_button.isEnabled()
    assert not window.cancel_button.isEnabled()
    assert window.format_combo.count() == 3  # MP4 / MKV / WebM
    assert window.quality_combo.currentText() == "Best available"


def test_invalid_url_shows_friendly_error(window: MainWindow) -> None:
    window.url_edit.setText("file:///etc/passwd")
    window.fetch_info()
    assert "aren't supported" in window.status_label.text()
    assert not window._inspect_workers


def test_switching_to_audio_changes_formats(window: MainWindow) -> None:
    window.kind_combo.setCurrentIndex(window.kind_combo.findData(MediaKind.AUDIO.value))
    assert window.format_combo.findData(AudioCodec.MP3.value) >= 0
    window.format_combo.setCurrentIndex(window.format_combo.findData(AudioCodec.FLAC.value))
    assert window.current_format() is AudioCodec.FLAC
    assert window.settings_store.settings.audio_codec == "flac"
    assert not window.quality_combo.isEnabled()
    assert not window.gif_check.isEnabled()
    assert window.settings_store.settings.media_kind == "audio"


def test_paste_uses_url_from_clipboard(
    window: MainWindow, qtbot, media_server: MediaServer
) -> None:
    QGuiApplication.clipboard().setText(f"look: {media_server.url('clip.mp4')} !")
    window.paste_from_clipboard()
    assert window.url_edit.text() == media_server.url("clip.mp4")
    qtbot.waitUntil(lambda: not window._inspect_workers, timeout=TIMEOUT_MS)
    assert window.title_label.text() == "clip"


@requires_ffmpeg
def test_full_video_download_with_gif(
    window: MainWindow, qtbot, media_server: MediaServer, tmp_path: Path
) -> None:
    _fetch(qtbot, window, media_server.url("clip.mp4"))
    assert window.title_label.text() == "clip"
    window.format_combo.setCurrentIndex(window.format_combo.findData(VideoContainer.MKV.value))
    assert window.gif_check.isEnabled()
    window.gif_check.setChecked(True)
    _download(qtbot, window)
    files = sorted(p.name for p in (tmp_path / "downloads").iterdir())
    assert files == ["clip [clip].gif", "clip [clip].mkv"]
    assert "GIF created" in window.status_label.text()
    assert window.progress_bar.value() == 1000


@requires_ffmpeg
def test_hls_quality_presets_and_audio(
    window: MainWindow, qtbot, media_server: MediaServer, tmp_path: Path
) -> None:
    _fetch(qtbot, window, media_server.url("hls/master.m3u8"))
    labels = [window.quality_combo.itemText(i) for i in range(window.quality_combo.count())]
    assert labels == ["Best available", "720p", "480p", "360p"]
    window.kind_combo.setCurrentIndex(window.kind_combo.findData(MediaKind.AUDIO.value))
    window.format_combo.setCurrentIndex(window.format_combo.findData(AudioCodec.MP3.value))
    _download(qtbot, window)
    assert [p.suffix for p in (tmp_path / "downloads").iterdir()] == [".mp3"]


@requires_ffmpeg
def test_cancel_from_ui(window: MainWindow, qtbot, slow_media_server: MediaServer) -> None:
    window.url_edit.setText(slow_media_server.url("big.mp4"))
    window.start_download()
    qtbot.waitUntil(lambda: "%" in window.status_label.text(), timeout=TIMEOUT_MS)
    assert window.cancel_button.isEnabled()
    window.cancel_download()
    qtbot.waitUntil(lambda: window._download is None, timeout=TIMEOUT_MS)
    assert "cancelled" in window.status_label.text().lower()
    assert window.download_button.isEnabled()


def test_failed_fetch_message(window: MainWindow, qtbot, media_server: MediaServer) -> None:
    _fetch(qtbot, window, media_server.url("missing.mp4"))
    assert window.status_label.text()
    assert "Traceback" not in window.status_label.text()
    assert window.title_label.text() == "—"
