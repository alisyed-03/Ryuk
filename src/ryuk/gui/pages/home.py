"""Home page: paste a link, preview it, choose options and queue the download."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QTime, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from ryuk.core.errors import InvalidDestinationError, InvalidUrlError
from ryuk.core.formatting import human_duration
from ryuk.core.gif import MAX_GIF_DURATION, is_gif_eligible
from ryuk.core.inspector import detect_site, supported_site_count
from ryuk.core.models import (
    QUALITY_BEST,
    QUALITY_PRESETS,
    AudioCodec,
    DownloadRequest,
    MediaInfo,
    MediaKind,
    QualityPreset,
    VideoContainer,
)
from ryuk.core.playlist import PlannedJob, plan_playlist
from ryuk.core.validation import find_url_in_text, normalize_url, validate_destination
from ryuk.gui.services import AppServices
from ryuk.gui.thumbnails import ThumbnailLoader
from ryuk.gui.widgets.common import (
    Card,
    Spinner,
    Thumbnail,
    fade_in,
    icon_button,
    label,
    refresh_icon,
)
from ryuk.gui.workers import InspectWorker

log = logging.getLogger(__name__)

AUDIO_LABELS: dict[AudioCodec, str] = {
    AudioCodec.MP3: "MP3",
    AudioCodec.M4A: "M4A (AAC)",
    AudioCodec.OPUS: "Opus",
    AudioCodec.WAV: "WAV (lossless)",
    AudioCodec.FLAC: "FLAC (lossless)",
    AudioCodec.ORIGINAL: "Original (no conversion)",
}
VIDEO_LABELS: dict[VideoContainer, str] = {
    VideoContainer.MP4: "MP4",
    VideoContainer.MKV: "MKV",
    VideoContainer.WEBM: "WebM",
}
_WIDE = 780  # px: switch between one- and two-column layouts


def _chip(text: str) -> QLabel:
    chip = QLabel(text)
    chip.setObjectName("chip")
    return chip


_GIF_TOOLTIP = (
    "Creates an animated GIF on your computer with FFmpeg once the download finishes.\n"
    f"Videos up to {int(MAX_GIF_DURATION)} seconds are converted whole; for longer videos "
    "you choose which part to use."
)


def _qtime(seconds: float) -> QTime:
    return QTime(0, 0).addSecs(int(seconds))


def _seconds(time: QTime) -> float:
    return float(QTime(0, 0).secsTo(time))


class HomePage(QWidget):
    queued = Signal(int)  # number of jobs added
    show_downloads = Signal()

    def __init__(
        self, services: AppServices, thumbnails: ThumbnailLoader, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.services = services
        self.thumbnails = thumbnails
        self._media: MediaInfo | None = None
        self._gif_length = MAX_GIF_DURATION  # length of the chosen GIF clip
        self._inspect_token = 0
        self._inspecting: dict[int, InspectWorker] = {}
        self._selected_entries: list[int] | None = None
        self._clipboard_url: str | None = None
        self._dismissed_clipboard: set[str] = set()
        self._wide: bool | None = None

        self._build()
        self._load_settings()
        thumbnails.loaded.connect(self._on_thumbnail)
        self._update_controls()

    # ================================================================ build
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        content = QWidget()
        content.setObjectName("scrollContent")
        scroll.setWidget(content)
        center = QHBoxLayout(content)
        center.setContentsMargins(32, 28, 32, 28)
        column_host = QWidget()
        column_host.setMaximumWidth(940)
        column_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        center.addStretch(0)
        center.addWidget(column_host, 1)
        center.addStretch(0)

        col = QVBoxLayout(column_host)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(16)

        col.addWidget(label("Download media", "pageTitle"))
        col.addWidget(
            label(
                "Paste a link from YouTube, Vimeo, SoundCloud, TikTok and "
                f"{supported_site_count() // 100 * 100:,}+ other sites.",
                "pageSubtitle",
                wrap=True,
            )
        )

        # ---- clipboard banner
        self.clip_banner = Card()
        self.clip_banner.setObjectName("banner")
        cb = QHBoxLayout(self.clip_banner)
        cb.setContentsMargins(14, 10, 10, 10)
        self.clip_text = QLabel()
        self.clip_text.setTextFormat(Qt.TextFormat.PlainText)
        self.clip_use = QPushButton("Use link")
        self.clip_use.setProperty("variant", "primary")
        self.clip_use.clicked.connect(self._use_clipboard_url)
        self.clip_close = icon_button("x", "Dismiss")
        self.clip_close.clicked.connect(self._dismiss_clipboard)
        cb.addWidget(self.clip_text, 1)
        cb.addWidget(self.clip_use)
        cb.addWidget(self.clip_close)
        self.clip_banner.hide()
        col.addWidget(self.clip_banner)

        # ---- URL input card
        url_card = Card()
        uc = QVBoxLayout(url_card)
        uc.setContentsMargins(16, 16, 16, 14)
        uc.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.url_edit = QLineEdit()
        self.url_edit.setObjectName("urlInput")
        self.url_edit.setPlaceholderText("https://…")
        self.url_edit.setClearButtonEnabled(True)
        self.url_edit.setAccessibleName("Media link")
        self.url_edit.returnPressed.connect(self.fetch_info)
        self.url_edit.textChanged.connect(self._on_url_changed)
        self.paste_button = icon_button(
            "paste", "Paste link and fetch (Ctrl+Shift+V)", variant="", text=" Paste"
        )
        self.paste_button.setMinimumHeight(44)
        self.paste_button.clicked.connect(self.paste_from_clipboard)
        self.fetch_button = QPushButton("Fetch")
        self.fetch_button.setProperty("variant", "primary")
        self.fetch_button.setMinimumHeight(44)
        self.fetch_button.setMinimumWidth(96)
        self.fetch_button.clicked.connect(self.fetch_info)
        row.addWidget(self.url_edit, 1)
        row.addWidget(self.paste_button)
        row.addWidget(self.fetch_button)
        uc.addLayout(row)
        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.spinner = Spinner(16)
        self.site_label = label("", "faint")
        self.site_label.hide()
        status_row.addWidget(self.spinner)
        status_row.addWidget(self.site_label, 1)
        uc.addLayout(status_row)
        col.addWidget(url_card)

        # ---- error banner
        self.error_banner = Card()
        self.error_banner.setObjectName("errorBanner")
        eb = QHBoxLayout(self.error_banner)
        eb.setContentsMargins(14, 10, 10, 10)
        self.error_text = label("", "errorText", wrap=True)
        close = icon_button("x", "Dismiss")
        close.clicked.connect(self.error_banner.hide)
        eb.addWidget(self.error_text, 1)
        eb.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        self.error_banner.hide()
        col.addWidget(self.error_banner)

        # ---- media preview card
        self.media_card = Card()
        self.media_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.media_card)
        self.media_layout.setContentsMargins(16, 16, 16, 16)
        self.media_layout.setSpacing(18)
        self.thumb = Thumbnail(256, 144)
        self.media_layout.addWidget(self.thumb, 0, Qt.AlignmentFlag.AlignTop)
        info_col = QVBoxLayout()
        info_col.setSpacing(8)
        self.media_title = label("", "mediaTitle", wrap=True)
        self.media_title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.media_sub = label("", "muted", wrap=True)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(6)
        self.chips.addStretch(1)
        self.entries_button = QPushButton("Choose items…")
        self.entries_button.clicked.connect(self.choose_playlist_entries)
        self.entries_button.hide()
        info_col.addWidget(self.media_title)
        info_col.addWidget(self.media_sub)
        info_col.addLayout(self.chips)
        info_col.addWidget(self.entries_button, 0, Qt.AlignmentFlag.AlignLeft)
        info_col.addStretch(1)
        self.media_layout.addLayout(info_col, 1)
        self.media_card.hide()
        col.addWidget(self.media_card)

        # ---- options card
        options = Card()
        oc = QVBoxLayout(options)
        oc.setContentsMargins(16, 16, 16, 16)
        oc.setSpacing(14)
        oc.addWidget(label("Options", "sectionTitle"))

        self.kind_combo = QComboBox()
        self.kind_combo.addItem("Video", MediaKind.VIDEO.value)
        self.kind_combo.addItem("Audio only", MediaKind.AUDIO.value)
        self.kind_combo.currentIndexChanged.connect(self._on_kind_changed)
        self.format_combo = QComboBox()
        self.format_combo.currentIndexChanged.connect(self._on_option_changed)
        self.quality_combo = QComboBox()
        self.quality_combo.currentIndexChanged.connect(self._on_option_changed)
        self.subs_combo = QComboBox()
        self.subs_combo.currentIndexChanged.connect(self._on_option_changed)

        self.option_grid = QGridLayout()
        self.option_grid.setHorizontalSpacing(16)
        self.option_grid.setVerticalSpacing(10)
        self._option_fields = [
            (label("Type", "muted"), self.kind_combo),
            (label("Format", "muted"), self.format_combo),
            (label("Quality", "muted"), self.quality_combo),
            (label("Subtitles", "muted"), self.subs_combo),
        ]
        oc.addLayout(self.option_grid)

        checks = QHBoxLayout()
        checks.setSpacing(20)
        self.gif_check = QCheckBox("Also create a GIF")
        self.gif_check.setToolTip(_GIF_TOOLTIP)
        self.gif_check.toggled.connect(self._on_option_changed)
        self.embed_subs_check = QCheckBox("Embed subtitles in video")
        self.embed_subs_check.toggled.connect(self._on_option_changed)
        checks.addWidget(self.gif_check)
        checks.addWidget(self.embed_subs_check)
        checks.addStretch(1)
        oc.addLayout(checks)

        # Shown for videos longer than the GIF limit: which part becomes the GIF.
        self.gif_clip_row = QWidget()
        clip_row = QHBoxLayout(self.gif_clip_row)
        clip_row.setContentsMargins(0, 0, 0, 0)
        clip_row.setSpacing(8)
        self.gif_start_edit = QTimeEdit()
        self.gif_start_edit.setAccessibleName("GIF start time")
        self.gif_end_edit = QTimeEdit()
        self.gif_end_edit.setAccessibleName("GIF end time")
        for edit in (self.gif_start_edit, self.gif_end_edit):
            edit.setDisplayFormat("mm:ss")
            edit.setCurrentSection(QTimeEdit.Section.SecondSection)
        self.gif_start_edit.timeChanged.connect(self._on_gif_start_changed)
        self.gif_end_edit.timeChanged.connect(self._on_gif_end_changed)
        self.gif_clip_hint = label("", "muted")
        clip_row.addWidget(label("GIF from", "muted"))
        clip_row.addWidget(self.gif_start_edit)
        clip_row.addWidget(label("to", "muted"))
        clip_row.addWidget(self.gif_end_edit)
        clip_row.addWidget(self.gif_clip_hint)
        clip_row.addStretch(1)
        self.gif_clip_row.hide()
        oc.addWidget(self.gif_clip_row)

        oc.addWidget(label("Save to", "muted"))
        dest_row = QHBoxLayout()
        dest_row.setSpacing(8)
        self.dest_edit = QLineEdit()
        self.dest_edit.setAccessibleName("Download folder")
        self.dest_edit.editingFinished.connect(self._on_destination_edited)
        self.browse_button = icon_button("folder", "Choose folder", variant="", text=" Browse")
        self.browse_button.clicked.connect(self.choose_destination)
        self.open_folder_button = icon_button("external", "Open folder")
        self.open_folder_button.clicked.connect(self.open_destination)
        dest_row.addWidget(self.dest_edit, 1)
        dest_row.addWidget(self.browse_button)
        dest_row.addWidget(self.open_folder_button)
        oc.addLayout(dest_row)
        col.addWidget(options)

        # ---- download action
        action_row = QHBoxLayout()
        self.queued_label = QLabel()
        self.queued_label.setObjectName("successText")
        self.queued_label.setTextFormat(Qt.TextFormat.RichText)
        self.queued_label.setWordWrap(True)
        self.queued_label.linkActivated.connect(lambda _l: self.show_downloads.emit())
        self.queued_label.hide()
        self.download_button = icon_button(
            "download", "Download (Ctrl+Enter)", variant="hero", text="  Download"
        )
        self.download_button.setShortcut("Ctrl+Return")
        self.download_button.setMinimumWidth(200)
        self.download_button.clicked.connect(self.start_download)
        action_row.addWidget(self.queued_label, 1)
        action_row.addWidget(self.download_button)
        col.addLayout(action_row)
        col.addStretch(1)

        self._site_timer = QTimer(self)
        self._site_timer.setSingleShot(True)
        self._site_timer.setInterval(300)
        self._site_timer.timeout.connect(self._update_site_label)
        self._queued_timer = QTimer(self)
        self._queued_timer.setSingleShot(True)
        self._queued_timer.setInterval(6000)
        self._queued_timer.timeout.connect(self.queued_label.hide)

        self._relayout(True)

    # ============================================================ responsive
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._relayout(self.width() >= _WIDE)

    def _relayout(self, wide: bool) -> None:
        if wide == self._wide:
            return
        self._wide = wide
        while self.option_grid.count():
            self.option_grid.takeAt(0)
        cols = 2 if wide else 1
        for i, (lbl, field) in enumerate(self._option_fields):
            r, c = divmod(i, cols)
            self.option_grid.addWidget(lbl, r * 2, c)
            self.option_grid.addWidget(field, r * 2 + 1, c)
        for c in range(2):
            self.option_grid.setColumnStretch(c, 1 if c < cols else 0)
        self.media_layout.setDirection(
            QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        )

    # ============================================================== settings
    def _load_settings(self) -> None:
        s = self.services.settings.settings
        self.dest_edit.setText(str(s.resolved_download_dir()))
        self.kind_combo.blockSignals(True)
        self.kind_combo.setCurrentIndex(max(self.kind_combo.findData(s.media_kind), 0))
        self.kind_combo.blockSignals(False)
        self.gif_check.blockSignals(True)
        self.gif_check.setChecked(s.make_gif)
        self.gif_check.blockSignals(False)
        self.embed_subs_check.blockSignals(True)
        self.embed_subs_check.setChecked(s.embed_subtitles)
        self.embed_subs_check.blockSignals(False)
        self._populate_format_combo()
        self._populate_quality_combo()
        self._populate_subs_combo()

    def reload_settings(self) -> None:
        self._load_settings()
        self._update_controls()

    def _save_options(self) -> None:
        changes: dict[str, object] = {
            "media_kind": self.current_kind().value,
            "embed_subtitles": self.embed_subs_check.isChecked(),
        }
        if self.gif_check.isEnabled():
            changes["make_gif"] = self.gif_check.isChecked()
        fmt = self.current_format()
        if isinstance(fmt, VideoContainer):
            changes["video_container"] = fmt.value
        elif isinstance(fmt, AudioCodec):
            changes["audio_codec"] = fmt.value
        quality = self.quality_combo.currentData()
        if isinstance(quality, QualityPreset):
            changes["quality_height"] = quality.max_height or 0
        lang = self.subs_combo.currentData()
        if self.subs_combo.isEnabled() and isinstance(lang, str):
            changes["subtitle_language"] = lang
        self.services.settings.update(**changes)

    # ========================================================== combos/state
    def current_kind(self) -> MediaKind:
        try:
            return MediaKind(self.kind_combo.currentData())
        except ValueError:
            return MediaKind.VIDEO

    def current_format(self) -> VideoContainer | AudioCodec | None:
        enum_type = AudioCodec if self.current_kind() is MediaKind.AUDIO else VideoContainer
        try:
            return enum_type(self.format_combo.currentData())
        except ValueError:
            return None

    def _populate_format_combo(self) -> None:
        s = self.services.settings.settings
        self.format_combo.blockSignals(True)
        self.format_combo.clear()
        if self.current_kind() is MediaKind.AUDIO:
            for codec, text in AUDIO_LABELS.items():
                self.format_combo.addItem(text, codec.value)
            selected = s.audio_codec
        else:
            for container, text in VIDEO_LABELS.items():
                self.format_combo.addItem(text, container.value)
            selected = s.video_container
        self.format_combo.setCurrentIndex(max(self.format_combo.findData(selected), 0))
        self.format_combo.blockSignals(False)

    def _populate_quality_combo(self) -> None:
        presets = self._media.available_presets() if self._media else list(QUALITY_PRESETS)
        wanted = self.services.settings.settings.quality_height or None
        self.quality_combo.blockSignals(True)
        self.quality_combo.clear()
        for preset in presets:
            self.quality_combo.addItem(preset.label, preset)
        index = next((i for i, p in enumerate(presets) if p.max_height == wanted), 0)
        self.quality_combo.setCurrentIndex(index)
        self.quality_combo.blockSignals(False)

    def _populate_subs_combo(self) -> None:
        langs = self._media.subtitle_languages if self._media else ()
        wanted = self.services.settings.settings.subtitle_language
        self.subs_combo.blockSignals(True)
        self.subs_combo.clear()
        self.subs_combo.addItem("None", "")
        for lang in langs:
            self.subs_combo.addItem(lang, lang)
        index = self.subs_combo.findData(wanted) if wanted in langs else 0
        self.subs_combo.setCurrentIndex(max(index, 0))
        self.subs_combo.blockSignals(False)

    def _gif_available(self) -> bool:
        if self.current_kind() is not MediaKind.VIDEO or not self.services.deps.ffmpeg.available:
            return False
        if self._media is None or self._media.is_playlist or self._media.duration is None:
            return True  # unknown length: checked after the download
        return True  # short videos are converted whole; longer ones need a clip

    def gif_needs_clip(self) -> bool:
        """True when the video is longer than a GIF may be, so a part must be chosen."""
        m = self._media
        return bool(
            m is not None
            and not m.is_playlist
            and m.duration is not None
            and not is_gif_eligible(m.duration)
        )

    # -------------------------------------------------------------- GIF clip
    def gif_clip(self) -> tuple[float, float]:
        return (_seconds(self.gif_start_edit.time()), _seconds(self.gif_end_edit.time()))

    def set_gif_clip(self, start: float, end: float) -> None:
        self.gif_start_edit.setTime(_qtime(start))
        self.gif_end_edit.setTime(_qtime(end))

    def _reset_gif_clip(self) -> None:
        duration = int(self._duration()) if self.gif_needs_clip() else 0
        fmt = "H:mm:ss" if duration >= 3600 else "mm:ss"
        for edit in (self.gif_start_edit, self.gif_end_edit):
            edit.blockSignals(True)
            edit.setDisplayFormat(fmt)
            edit.setTimeRange(QTime(0, 0), _qtime(max(duration, 1)))
        self.gif_start_edit.setMaximumTime(_qtime(max(duration - 1, 0)))
        self.gif_end_edit.setMinimumTime(_qtime(1))
        self.gif_start_edit.setTime(QTime(0, 0))
        self.gif_end_edit.setTime(_qtime(min(int(MAX_GIF_DURATION), max(duration, 1))))
        for edit in (self.gif_start_edit, self.gif_end_edit):
            edit.blockSignals(False)
        self._update_gif_hint()

    @Slot()
    def _on_gif_start_changed(self) -> None:
        # Slide the clip: keep its length, stopping at the end of the video.
        start, _end = self.gif_clip()
        self._set_edit(self.gif_end_edit, min(start + self._gif_length, self._duration()))
        self._update_gif_hint()

    @Slot()
    def _on_gif_end_changed(self) -> None:
        start, end = self.gif_clip()
        if end - start > MAX_GIF_DURATION:
            self._set_edit(self.gif_start_edit, end - MAX_GIF_DURATION)
        elif end <= start:
            self._set_edit(self.gif_start_edit, max(end - 1, 0))
        self._update_gif_hint()

    def _duration(self) -> float:
        return float(self._media.duration or 0) if self._media else 0.0

    @staticmethod
    def _set_edit(edit: QTimeEdit, seconds: float) -> None:
        edit.blockSignals(True)
        edit.setTime(_qtime(seconds))
        edit.blockSignals(False)

    def _update_gif_hint(self) -> None:
        start, end = self.gif_clip()
        self._gif_length = end - start
        self.gif_clip_hint.setText(f"{int(end - start)} s GIF (up to {int(MAX_GIF_DURATION)} s)")

    def _update_controls(self) -> None:
        has_url = bool(self.url_edit.text().strip())
        inspecting = bool(self._inspecting)
        self.fetch_button.setEnabled(has_url and not inspecting)
        self.download_button.setEnabled(has_url and not inspecting)
        self.quality_combo.setEnabled(self.current_kind() is MediaKind.VIDEO)
        has_subs = bool(self._media and self._media.subtitle_languages)
        self.subs_combo.setEnabled(has_subs)
        self.subs_combo.setToolTip("" if has_subs else "No subtitles available for this media")
        self.embed_subs_check.setEnabled(
            has_subs
            and self.current_kind() is MediaKind.VIDEO
            and bool(self.subs_combo.currentData())
        )
        gif_ok = self._gif_available()
        self.gif_check.setEnabled(gif_ok)
        if not self.services.deps.ffmpeg.available:
            self.gif_check.setToolTip("Requires FFmpeg (see Settings → Components).")
        elif self.gif_needs_clip():
            self.gif_check.setToolTip(
                f"This video is longer than {int(MAX_GIF_DURATION)} seconds: "
                "choose which part becomes the GIF."
            )
        else:
            self.gif_check.setToolTip(_GIF_TOOLTIP)
        self.gif_clip_row.setVisible(
            gif_ok and self.gif_needs_clip() and self.gif_check.isChecked()
        )
        self.open_folder_button.setEnabled(bool(self.dest_edit.text().strip()))

    # ================================================================= slots
    @Slot()
    def _on_url_changed(self) -> None:
        if self._media and self.url_edit.text().strip() != self._media.url:
            self._set_media(None)
        self.error_banner.hide()
        self._site_timer.start()
        self._update_controls()

    @Slot()
    def _update_site_label(self) -> None:
        if self._inspecting:
            return
        text = self.url_edit.text().strip()
        site = detect_site(text) if text else None
        self._set_site_text(f"Detected: {site}" if site else "")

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
            self.services.settings.update(download_dir=text)
        self._update_controls()

    @Slot()
    def paste_from_clipboard(self) -> None:
        text = QGuiApplication.clipboard().text()
        url = find_url_in_text(text) or text.strip()
        if not url:
            self._show_error("The clipboard doesn't contain a link.")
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
            self.services.settings.update(download_dir=directory)
            self._update_controls()

    @Slot()
    def open_destination(self) -> None:
        path = Path(self.dest_edit.text().strip()).expanduser()
        if path.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # ============================================================ clipboard
    def offer_clipboard_url(self, url: str) -> None:
        """Show a banner offering a URL found on the clipboard (never auto-fetch)."""
        if url in self._dismissed_clipboard or url == self.url_edit.text().strip():
            return
        self._clipboard_url = url
        site = detect_site(url)
        prefix = f"{site} link copied" if site else "Link copied"
        shown = url if len(url) <= 70 else url[:67] + "…"
        self.clip_text.setText(f"{prefix}:  {shown}")
        if not self.clip_banner.isVisible():
            self.clip_banner.show()
            fade_in(self.clip_banner)

    def _use_clipboard_url(self) -> None:
        if self._clipboard_url:
            self.url_edit.setText(self._clipboard_url)
            self._dismiss_clipboard()
            self.fetch_info()

    def _dismiss_clipboard(self) -> None:
        if self._clipboard_url:
            self._dismissed_clipboard.add(self._clipboard_url)
        self.clip_banner.hide()

    # =========================================================== inspection
    @Slot()
    def fetch_info(self) -> None:
        try:
            url = normalize_url(self.url_edit.text())
        except InvalidUrlError as exc:
            self._show_error(exc.user_message)
            return
        if url != self.url_edit.text():
            self.url_edit.blockSignals(True)
            self.url_edit.setText(url)
            self.url_edit.blockSignals(False)
        self._inspect_token += 1
        worker = InspectWorker(self._inspect_token, url)
        worker.signals.succeeded.connect(self._on_inspect_succeeded)
        worker.signals.failed.connect(self._on_inspect_failed)
        self._inspecting[self._inspect_token] = worker
        self._set_media(None)
        self.error_banner.hide()
        self.spinner.start()
        self._set_site_text("Fetching media information…")
        self._update_controls()
        self.services.pool.start(worker)

    @Slot(int, object)
    def _on_inspect_succeeded(self, token: int, info: MediaInfo) -> None:
        self._inspecting.pop(token, None)
        if token != self._inspect_token:
            return
        self.spinner.stop()
        self._set_site_text(f"Source: {info.extractor}")
        self._set_media(info)
        self._update_controls()

    @Slot(int, str)
    def _on_inspect_failed(self, token: int, message: str) -> None:
        self._inspecting.pop(token, None)
        if token != self._inspect_token:
            return
        self.spinner.stop()
        self._set_site_text("")
        self._show_error(message)
        self._update_controls()

    def _set_site_text(self, text: str) -> None:
        self.site_label.setText(text)
        self.site_label.setVisible(bool(text))

    def is_inspecting(self) -> bool:
        return bool(self._inspecting)

    def _show_error(self, message: str) -> None:
        self.error_text.setText(message)
        if not self.error_banner.isVisible():
            self.error_banner.show()
            fade_in(self.error_banner)

    def _set_media(self, info: MediaInfo | None) -> None:
        self._media = info
        self._selected_entries = None
        while self.chips.count() > 1:
            item = self.chips.takeAt(0)
            chip = item.widget() if item is not None else None
            if chip is not None:
                chip.deleteLater()
        if info is None:
            self.media_card.hide()
            self.entries_button.hide()
        else:
            self.media_title.setText(info.title)
            self.media_sub.setText(info.uploader or info.webpage_url)
            chips = [info.extractor]
            if info.is_playlist:
                chips.append(f"Playlist · {len(info.entries)} items")
            else:
                if info.duration:
                    chips.append(human_duration(info.duration))
                if info.max_height:
                    chips.append(f"Up to {info.max_height}p")
                elif not info.has_video:
                    chips.append("Audio only")
                if info.subtitle_languages:
                    chips.append(f"{len(info.subtitle_languages)} subtitle languages")
            for i, text in enumerate(chips):
                self.chips.insertWidget(i, _chip(text))
            self.entries_button.setVisible(info.is_playlist and bool(info.entries))
            self._update_entries_button()
            self.thumb.set_placeholder(
                "list" if info.is_playlist else ("film" if info.has_video else "music")
            )
            self.thumb.clear_image()
            self.thumbnails.request(info.thumbnail)
            if not info.has_video and self.current_kind() is MediaKind.VIDEO:
                self.kind_combo.setCurrentIndex(self.kind_combo.findData(MediaKind.AUDIO.value))
            self.media_card.show()
            fade_in(self.media_card)
        self._reset_gif_clip()
        self._populate_quality_combo()
        self._populate_subs_combo()

    @Slot(str, QPixmap)
    def _on_thumbnail(self, url: str, pixmap: QPixmap) -> None:
        if self._media and self._media.thumbnail == url:
            self.thumb.set_image(pixmap)

    def _update_entries_button(self) -> None:
        if not self._media:
            return
        total = len(self._media.entries)
        chosen = total if self._selected_entries is None else len(self._selected_entries)
        self.entries_button.setText(f"Choose items… ({chosen} of {total} selected)")

    def choose_playlist_entries(self) -> None:
        from ryuk.gui.playlist_dialog import PlaylistDialog

        if not self._media or not self._media.is_playlist:
            return
        dialog = PlaylistDialog(self._media, self._selected_entries, self)
        if dialog.exec():
            self._selected_entries = dialog.selected_indices()
            self._update_entries_button()

    # ============================================================= download
    def build_request(self) -> DownloadRequest:
        url = normalize_url(self.url_edit.text())
        destination = validate_destination(self.dest_edit.text())
        kind = self.current_kind()
        fmt = self.current_format()
        quality = self.quality_combo.currentData()
        s = self.services.settings.settings
        lang = self.subs_combo.currentData() if self.subs_combo.isEnabled() else ""
        make_gif = self.gif_check.isEnabled() and self.gif_check.isChecked()
        return DownloadRequest(
            url=url,
            destination=destination,
            kind=kind,
            quality=quality if isinstance(quality, QualityPreset) else QUALITY_BEST,
            container=fmt if isinstance(fmt, VideoContainer) else VideoContainer(s.video_container),
            audio_codec=fmt if isinstance(fmt, AudioCodec) else AudioCodec(s.audio_codec),
            audio_bitrate_kbps=s.audio_bitrate_kbps,
            is_playlist=bool(self._media and self._media.is_playlist and self._media.url == url),
            subtitles=(lang,) if lang else (),
            embed_subtitles=self.embed_subs_check.isChecked(),
            make_gif=make_gif,
            gif_clip=self.gif_clip() if make_gif and self.gif_needs_clip() else None,
        )

    def plan_jobs(self, request: DownloadRequest) -> list[PlannedJob]:
        media = self._media if self._media and self._media.url == request.url else None
        if media and media.is_playlist:
            return plan_playlist(media, request, self._selected_entries)
        title = media.title if media else request.url
        return [PlannedJob(request=request, title=title)]

    @Slot()
    def start_download(self) -> None:
        if self._inspecting:
            return
        try:
            request = self.build_request()
        except (InvalidUrlError, InvalidDestinationError) as exc:
            self._show_error(exc.user_message)
            return
        self.dest_edit.setText(str(request.destination))
        jobs = self.plan_jobs(request)
        if not jobs:
            self._show_error("Select at least one playlist item to download.")
            return
        media = self._media if self._media and self._media.url == request.url else None
        site = media.extractor if media else detect_site(request.url)
        for planned in jobs:
            thumb = media.thumbnail if media and not media.is_playlist else None
            self.services.queue.add(
                planned.request, title=planned.title, site=site, thumbnail=thumb
            )
        n = len(jobs)
        noun = "download" if n == 1 else "downloads"
        self.queued_label.setText(f'Added {n} {noun} to the queue — <a href="#">View downloads</a>')
        self.queued_label.show()
        self._queued_timer.start()
        self.error_banner.hide()
        self.queued.emit(n)
        log.info("Queued %d job(s) for %s", n, request.url)
        # Take the user to their downloads, so it's clear the click worked.
        self.show_downloads.emit()

    # ================================================================ theme
    def refresh_theme(self) -> None:
        for btn in (
            self.paste_button,
            self.browse_button,
            self.open_folder_button,
            self.download_button,
            self.clip_close,
        ):
            refresh_icon(btn)
        if self.thumb.property("hasImage") is not True:
            self.thumb.clear_image()
