"""Phase 1 main window: URL → inspect → choose format/quality/folder → download.

Deliberately simple layout; Phase 2 replaces it with the sidebar/card design
while reusing the same workers and core services.
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QThreadPool, QTimer, QUrl, Slot
from PySide6.QtGui import QCloseEvent, QDesktopServices, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ryuk import __app_name__, __version__
from ryuk.config.settings import SettingsStore
from ryuk.core.dependencies import DependencyReport, detect_dependencies
from ryuk.core.errors import InvalidDestinationError, InvalidUrlError
from ryuk.core.formatting import human_bytes, human_duration, human_speed
from ryuk.core.gif import MAX_GIF_DURATION, is_gif_eligible
from ryuk.core.inspector import detect_site
from ryuk.core.models import (
    QUALITY_BEST,
    QUALITY_PRESETS,
    AudioCodec,
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    DownloadStatus,
    MediaInfo,
    MediaKind,
    QualityPreset,
    VideoContainer,
)
from ryuk.core.validation import find_url_in_text, normalize_url, validate_destination
from ryuk.gui.workers import DownloadWorker, InspectWorker

log = logging.getLogger(__name__)

_AUDIO_LABELS: dict[AudioCodec, str] = {
    AudioCodec.MP3: "MP3",
    AudioCodec.M4A: "M4A (AAC)",
    AudioCodec.OPUS: "Opus",
    AudioCodec.WAV: "WAV (lossless)",
    AudioCodec.FLAC: "FLAC (lossless)",
    AudioCodec.ORIGINAL: "Original (no conversion)",
}
_VIDEO_LABELS: dict[VideoContainer, str] = {
    VideoContainer.MP4: "MP4",
    VideoContainer.MKV: "MKV",
    VideoContainer.WEBM: "WebM",
}


class MainWindow(QMainWindow):
    def __init__(
        self,
        settings_store: SettingsStore | None = None,
        dependencies: DependencyReport | None = None,
        thread_pool: QThreadPool | None = None,
    ) -> None:
        super().__init__()
        self.settings_store = settings_store or SettingsStore()
        self.deps = dependencies or detect_dependencies()
        self.pool = thread_pool or QThreadPool.globalInstance()

        self._media: MediaInfo | None = None
        self._inspect_token = 0
        self._inspect_workers: dict[int, InspectWorker] = {}
        self._download: DownloadWorker | None = None
        self._last_files: tuple[Path, ...] = ()

        self.setWindowTitle(f"{__app_name__} {__version__}")
        self.setMinimumSize(640, 560)
        self._build_ui()
        self._load_settings()
        self._update_controls()
        self._warn_missing_dependencies()

    # ----------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(14)

        # URL row
        url_row = QHBoxLayout()
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("Paste a video, audio or playlist link…")
        self.url_edit.setClearButtonEnabled(True)
        self.url_edit.returnPressed.connect(self.fetch_info)
        self.url_edit.textChanged.connect(self._on_url_changed)
        self.paste_button = QPushButton("Paste")
        self.paste_button.clicked.connect(self.paste_from_clipboard)
        self.fetch_button = QPushButton("Fetch")
        self.fetch_button.setDefault(True)
        self.fetch_button.clicked.connect(self.fetch_info)
        url_row.addWidget(self.url_edit, 1)
        url_row.addWidget(self.paste_button)
        url_row.addWidget(self.fetch_button)
        root.addLayout(url_row)

        self.site_label = QLabel("")
        self.site_label.setObjectName("siteLabel")
        root.addWidget(self.site_label)

        # Media info
        info_box = QGroupBox("Media")
        info_form = QFormLayout(info_box)
        self.title_label = QLabel("—")
        self.title_label.setWordWrap(True)
        self.title_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.source_label = QLabel("—")
        self.duration_label = QLabel("—")
        self.resolutions_label = QLabel("—")
        self.resolutions_label.setWordWrap(True)
        info_form.addRow("Title:", self.title_label)
        info_form.addRow("Source:", self.source_label)
        info_form.addRow("Length:", self.duration_label)
        info_form.addRow("Available:", self.resolutions_label)
        root.addWidget(info_box)

        # Options
        options_box = QGroupBox("Options")
        form = QFormLayout(options_box)
        self.kind_combo = QComboBox()
        # Qt converts str-based enums to plain strings, so combos store
        # ``.value`` and the typed accessors below convert back.
        self.kind_combo.addItem("Video", MediaKind.VIDEO.value)
        self.kind_combo.addItem("Audio only", MediaKind.AUDIO.value)
        self.kind_combo.currentIndexChanged.connect(self._on_kind_changed)
        self.format_combo = QComboBox()
        self.format_combo.currentIndexChanged.connect(self._on_option_changed)
        self.quality_combo = QComboBox()
        self.quality_combo.currentIndexChanged.connect(self._on_option_changed)
        self.gif_check = QCheckBox(
            f"Also create a GIF (videos up to {int(MAX_GIF_DURATION)} seconds)"
        )
        self.gif_check.setToolTip(
            "Makes an animated GIF on your computer with FFmpeg after the download finishes.\n"
            f"Only videos {int(MAX_GIF_DURATION)} seconds or shorter are converted."
        )
        self.gif_check.toggled.connect(self._on_option_changed)

        dest_row = QHBoxLayout()
        self.dest_edit = QLineEdit()
        self.dest_edit.editingFinished.connect(self._on_destination_edited)
        self.browse_button = QPushButton("Browse…")
        self.browse_button.clicked.connect(self.choose_destination)
        self.open_folder_button = QPushButton("Open")
        self.open_folder_button.setToolTip("Open the download folder")
        self.open_folder_button.clicked.connect(self.open_destination)
        dest_row.addWidget(self.dest_edit, 1)
        dest_row.addWidget(self.browse_button)
        dest_row.addWidget(self.open_folder_button)

        form.addRow("Type:", self.kind_combo)
        form.addRow("Format:", self.format_combo)
        form.addRow("Quality:", self.quality_combo)
        form.addRow("", self.gif_check)
        form.addRow("Save to:", dest_row)
        root.addWidget(options_box)

        # Actions
        action_row = QHBoxLayout()
        self.download_button = QPushButton("Download")
        self.download_button.setObjectName("downloadButton")
        self.download_button.setMinimumHeight(40)
        self.download_button.clicked.connect(self.start_download)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setMinimumHeight(40)
        self.cancel_button.clicked.connect(self.cancel_download)
        action_row.addWidget(self.download_button, 1)
        action_row.addWidget(self.cancel_button)
        root.addLayout(action_row)

        # Progress
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.status_label = QLabel("Ready.")
        self.status_label.setWordWrap(True)
        self.status_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        root.addWidget(self.progress_bar)
        root.addWidget(self.status_label)
        root.addStretch(1)

        self.setCentralWidget(central)

        self._site_timer = QTimer(self)
        self._site_timer.setSingleShot(True)
        self._site_timer.setInterval(350)
        self._site_timer.timeout.connect(self._update_site_label)

        QShortcut(QKeySequence.StandardKey.Paste, self, self._paste_shortcut)

    # ----------------------------------------------------------- settings
    def _load_settings(self) -> None:
        s = self.settings_store.settings
        if s.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(s.window_geometry.encode()))
        self.dest_edit.setText(str(s.resolved_download_dir()))
        self.kind_combo.blockSignals(True)
        self.kind_combo.setCurrentIndex(max(self.kind_combo.findData(s.media_kind), 0))
        self.kind_combo.blockSignals(False)
        self._populate_format_combo()
        self._populate_quality_combo()

    def _save_options(self) -> None:
        kind = self.current_kind()
        changes: dict[str, object] = {"media_kind": kind.value}
        fmt = self.current_format()
        if isinstance(fmt, VideoContainer):
            changes["video_container"] = fmt.value
        elif isinstance(fmt, AudioCodec):
            changes["audio_codec"] = fmt.value
        quality = self.quality_combo.currentData()
        if isinstance(quality, QualityPreset):
            changes["quality_height"] = quality.max_height or 0
        self.settings_store.update(**changes)

    # -------------------------------------------------------- combos/state
    def current_kind(self) -> MediaKind:
        try:
            return MediaKind(self.kind_combo.currentData())
        except ValueError:
            return MediaKind.VIDEO

    def current_format(self) -> VideoContainer | AudioCodec | None:
        data = self.format_combo.currentData()
        enum_type = AudioCodec if self.current_kind() is MediaKind.AUDIO else VideoContainer
        try:
            return enum_type(data)
        except ValueError:
            return None

    def _populate_format_combo(self) -> None:
        s = self.settings_store.settings
        self.format_combo.blockSignals(True)
        self.format_combo.clear()
        if self.current_kind() is MediaKind.AUDIO:
            for codec, label in _AUDIO_LABELS.items():
                self.format_combo.addItem(label, codec.value)
            selected = s.audio_codec
        else:
            for container, label in _VIDEO_LABELS.items():
                self.format_combo.addItem(label, container.value)
            selected = s.video_container
        index = self.format_combo.findData(selected)
        self.format_combo.setCurrentIndex(max(index, 0))
        self.format_combo.blockSignals(False)

    def _populate_quality_combo(self) -> None:
        presets = self._media.available_presets() if self._media else list(QUALITY_PRESETS)
        wanted = self.settings_store.settings.quality_height or None
        self.quality_combo.blockSignals(True)
        self.quality_combo.clear()
        for preset in presets:
            self.quality_combo.addItem(preset.label, preset)
        index = next((i for i, p in enumerate(presets) if p.max_height == wanted), 0)
        self.quality_combo.setCurrentIndex(index)
        self.quality_combo.blockSignals(False)

    def _gif_available(self) -> bool:
        """GIF option applies to video downloads with FFmpeg; when the length
        is known it must be within the limit."""
        if self.current_kind() is not MediaKind.VIDEO or not self.deps.ffmpeg.available:
            return False
        if self._media is None or self._media.is_playlist or self._media.duration is None:
            return True  # unknown length: checked after download
        return is_gif_eligible(self._media.duration)

    def _update_controls(self) -> None:
        busy = self._download is not None
        inspecting = bool(self._inspect_workers)
        has_url = bool(self.url_edit.text().strip())
        for widget in (
            self.url_edit,
            self.paste_button,
            self.kind_combo,
            self.format_combo,
            self.dest_edit,
            self.browse_button,
        ):
            widget.setEnabled(not busy)
        self.fetch_button.setEnabled(has_url and not busy and not inspecting)
        self.quality_combo.setEnabled(not busy and self.current_kind() is MediaKind.VIDEO)
        gif_ok = self._gif_available()
        self.gif_check.setEnabled(not busy and gif_ok)
        if not gif_ok and self.gif_check.isChecked():
            self.gif_check.setChecked(False)
        if self._media and self._media.duration and not is_gif_eligible(self._media.duration):
            self.gif_check.setToolTip(f"This video is longer than {int(MAX_GIF_DURATION)} seconds.")
        self.download_button.setEnabled(has_url and not busy and not inspecting)
        self.cancel_button.setEnabled(busy)
        self.open_folder_button.setEnabled(bool(self.dest_edit.text().strip()))

    # -------------------------------------------------------------- slots
    @Slot()
    def _on_url_changed(self) -> None:
        if self._media and self.url_edit.text().strip() != self._media.url:
            self._set_media(None)
        self._site_timer.start()
        self._update_controls()

    @Slot()
    def _update_site_label(self) -> None:
        text = self.url_edit.text().strip()
        if not text:
            self.site_label.setText("")
            return
        site = detect_site(text)
        self.site_label.setText(f"Detected: {site}" if site else "")

    @Slot()
    def _on_kind_changed(self) -> None:
        self._populate_format_combo()
        self._save_options()
        self._update_controls()

    @Slot()
    def _on_option_changed(self) -> None:
        self._save_options()
        self._update_controls()

    @Slot()
    def _on_destination_edited(self) -> None:
        text = self.dest_edit.text().strip()
        if text:
            self.settings_store.update(download_dir=text)
        self._update_controls()

    def _paste_shortcut(self) -> None:
        # Let the line edit handle Ctrl+V itself when it has focus.
        if self.url_edit.hasFocus():
            self.url_edit.paste()
        else:
            self.paste_from_clipboard()

    @Slot()
    def paste_from_clipboard(self) -> None:
        text = QGuiApplication.clipboard().text()
        url = find_url_in_text(text) or text.strip()
        if not url:
            self._set_status("The clipboard doesn't contain a link.")
            return
        self.url_edit.setText(url)
        self.fetch_info()

    @Slot()
    def choose_destination(self) -> None:
        directory = QFileDialog.getExistingDirectory(
            self, "Choose download folder", self.dest_edit.text() or str(Path.home())
        )
        if directory:
            self.dest_edit.setText(directory)
            self.settings_store.update(download_dir=directory)
            self._update_controls()

    @Slot()
    def open_destination(self) -> None:
        path = Path(self.dest_edit.text().strip()).expanduser()
        if path.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # ---------------------------------------------------------- inspection
    @Slot()
    def fetch_info(self) -> None:
        if self._download is not None:
            return
        try:
            url = normalize_url(self.url_edit.text())
        except InvalidUrlError as exc:
            self._set_status(exc.user_message, error=True)
            return
        if url != self.url_edit.text():
            self.url_edit.blockSignals(True)
            self.url_edit.setText(url)
            self.url_edit.blockSignals(False)

        self._inspect_token += 1
        worker = InspectWorker(self._inspect_token, url)
        worker.signals.succeeded.connect(self._on_inspect_succeeded)
        worker.signals.failed.connect(self._on_inspect_failed)
        self._inspect_workers[self._inspect_token] = worker
        self._set_media(None)
        self._set_status("Fetching media information…")
        self.progress_bar.setRange(0, 0)  # busy indicator
        self._update_controls()
        self.pool.start(worker)

    @Slot(int, object)
    def _on_inspect_succeeded(self, token: int, info: MediaInfo) -> None:
        self._inspect_workers.pop(token, None)
        if token != self._inspect_token:
            return
        self._reset_progress()
        self._set_media(info)
        self._set_status("Ready to download.")
        self._update_controls()

    @Slot(int, str)
    def _on_inspect_failed(self, token: int, message: str) -> None:
        self._inspect_workers.pop(token, None)
        if token != self._inspect_token:
            return
        self._reset_progress()
        self._set_status(message, error=True)
        self._update_controls()

    def _set_media(self, info: MediaInfo | None) -> None:
        self._media = info
        if info is None:
            for label in (
                self.title_label,
                self.source_label,
                self.duration_label,
                self.resolutions_label,
            ):
                label.setText("—")
        else:
            self.title_label.setText(info.title)
            source = info.extractor + (f" · {info.uploader}" if info.uploader else "")
            self.source_label.setText(source)
            if info.is_playlist:
                self.duration_label.setText(f"Playlist · {len(info.entries)} items")
                self.resolutions_label.setText("Chosen per item")
            else:
                self.duration_label.setText(human_duration(info.duration))
                if info.heights:
                    self.resolutions_label.setText(", ".join(f"{h}p" for h in info.heights))
                elif not info.has_video:
                    self.resolutions_label.setText("Audio only")
                else:
                    self.resolutions_label.setText("Best available")
            if not info.has_video and self.current_kind() is MediaKind.VIDEO:
                self.kind_combo.setCurrentIndex(self.kind_combo.findData(MediaKind.AUDIO.value))
        self._populate_quality_combo()

    # ------------------------------------------------------------ download
    def build_request(self) -> DownloadRequest:
        url = normalize_url(self.url_edit.text())
        destination = validate_destination(self.dest_edit.text())
        kind = self.current_kind()
        fmt = self.current_format()
        quality = self.quality_combo.currentData()
        s = self.settings_store.settings
        return DownloadRequest(
            url=url,
            destination=destination,
            kind=kind,
            quality=quality if isinstance(quality, QualityPreset) else QUALITY_BEST,
            container=fmt if isinstance(fmt, VideoContainer) else VideoContainer(s.video_container),
            audio_codec=fmt if isinstance(fmt, AudioCodec) else AudioCodec(s.audio_codec),
            audio_bitrate_kbps=s.audio_bitrate_kbps,
            is_playlist=bool(self._media and self._media.is_playlist and self._media.url == url),
            make_gif=self.gif_check.isEnabled() and self.gif_check.isChecked(),
        )

    @Slot()
    def start_download(self) -> None:
        if self._download is not None:
            return
        try:
            request = self.build_request()
        except (InvalidUrlError, InvalidDestinationError) as exc:
            self._set_status(exc.user_message, error=True)
            return
        self.dest_edit.setText(str(request.destination))
        worker = DownloadWorker(request)
        worker.signals.progress.connect(self._on_progress)
        worker.signals.finished.connect(self._on_finished)
        self._download = worker
        self._last_files = ()
        self._reset_progress()
        self._set_status("Starting…")
        self._update_controls()
        log.info("Starting download: %s", request)
        self.pool.start(worker)

    @Slot()
    def cancel_download(self) -> None:
        if self._download is not None:
            self._download.cancel()
            self.cancel_button.setEnabled(False)
            self._set_status("Cancelling…")

    @Slot(object)
    def _on_progress(self, p: DownloadProgress) -> None:
        if p.status is DownloadStatus.DOWNLOADING:
            fraction = p.fraction
            if fraction is None:
                self.progress_bar.setRange(0, 0)
            else:
                self.progress_bar.setRange(0, 1000)
                self.progress_bar.setValue(int(fraction * 1000))
            parts = []
            if p.playlist_index and p.playlist_count:
                parts.append(f"Item {p.playlist_index} of {p.playlist_count}")
            size = human_bytes(p.downloaded_bytes)
            if p.total_bytes:
                size += f" of {human_bytes(p.total_bytes)}"
            parts.append(size)
            if p.speed_bps:
                parts.append(human_speed(p.speed_bps))
            if p.eta_seconds is not None:
                parts.append(f"{human_duration(p.eta_seconds)} left")
            if fraction is not None:
                parts.insert(0, f"{fraction:.0%}")
            self._set_status(" · ".join(parts))
        elif p.status is DownloadStatus.PROCESSING:
            self.progress_bar.setRange(0, 0)
            self._set_status(p.message or "Processing…")
        elif p.status is DownloadStatus.STARTING:
            self._set_status(p.message or "Starting…")

    @Slot(object)
    def _on_finished(self, result: DownloadResult) -> None:
        self._download = None
        self._last_files = result.files
        self.progress_bar.setRange(0, 1000)
        if result.status is DownloadStatus.COMPLETED:
            self.progress_bar.setValue(1000)
            notes = " ".join(result.extra.get("notes", []))
            names = ", ".join(f.name for f in result.files[:3])
            more = f" (+{len(result.files) - 3} more)" if len(result.files) > 3 else ""
            message = f"Saved: {names}{more}" if names else "Download complete."
            if result.error:
                message += f" — {result.error}"
            if notes:
                message += f"\n{notes}"
            self._set_status(message)
        elif result.status is DownloadStatus.CANCELLED:
            self.progress_bar.setValue(0)
            self._set_status("Download cancelled. Start it again to resume.")
        else:
            self.progress_bar.setValue(0)
            self._set_status(result.error or "Download failed.", error=True)
        self._update_controls()

    # ------------------------------------------------------------- helpers
    def _reset_progress(self) -> None:
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)

    def _set_status(self, text: str, error: bool = False) -> None:
        self.status_label.setText(text)
        self.status_label.setProperty("error", error)
        self.status_label.setStyleSheet("color: #e5484d;" if error else "")

    def _warn_missing_dependencies(self) -> None:
        if not self.deps.ffmpeg.available:
            self._set_status(
                "FFmpeg wasn't found. Downloads still work, but quality may be limited "
                "and audio conversion and GIFs are unavailable.",
                error=True,
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._download is not None:
            answer = QMessageBox.question(
                self,
                "Download in progress",
                "A download is still running. Cancel it and quit?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._download.cancel()
            self.pool.waitForDone(5000)
        geometry = bytes(self.saveGeometry().toBase64().data()).decode()
        self.settings_store.update(window_geometry=geometry)
        super().closeEvent(event)
