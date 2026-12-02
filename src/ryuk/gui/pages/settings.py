"""Settings page. Every control writes straight to the SettingsStore."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ryuk import __app_name__, __version__
from ryuk.config.paths import log_dir
from ryuk.core.options import COOKIE_BROWSERS
from ryuk.core.validation import validate_proxy
from ryuk.gui.services import AppServices
from ryuk.gui.widgets.common import Card, label

BITRATES = (128, 160, 192, 256, 320)
REPO_URL = "https://github.com/alisyed-03/Ryuk"


class Section(Card):
    def __init__(self, title: str, subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 16, 18, 16)
        self.body.setSpacing(12)
        self.body.addWidget(label(title, "sectionTitle"))
        if subtitle:
            self.body.addWidget(label(subtitle, "muted", wrap=True))
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(12)
        self.grid.setColumnStretch(1, 1)
        self.body.addLayout(self.grid)

    def add_row(self, text: str, widget: QWidget, hint: str = "") -> None:
        row = self.grid.rowCount()
        lbl = label(text)
        lbl.setMinimumWidth(170)
        self.grid.addWidget(lbl, row, 0, Qt.AlignmentFlag.AlignVCenter)
        self.grid.addWidget(widget, row, 1)
        if hint:
            self.grid.addWidget(label(hint, "faint", wrap=True), row + 1, 1)


class SettingsPage(QWidget):
    theme_changed = Signal(str)
    settings_changed = Signal()
    shortcuts_requested = Signal()

    def __init__(self, services: AppServices, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.services = services
        s = services.settings.settings

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        content = QWidget()
        content.setObjectName("scrollContent")
        scroll.setWidget(content)
        center = QHBoxLayout(content)
        center.setContentsMargins(32, 28, 32, 28)
        host = QWidget()
        host.setMaximumWidth(860)
        host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        center.addWidget(host, 1)
        self.column = QVBoxLayout(host)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(16)
        self.column.addWidget(label("Settings", "pageTitle"))

        # ---------------------------------------------------- appearance
        appearance = Section("Appearance")
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Dark", "dark")
        self.theme_combo.addItem("Light", "light")
        self.theme_combo.setCurrentIndex(max(self.theme_combo.findData(s.theme), 0))
        self.theme_combo.currentIndexChanged.connect(self._on_theme)
        appearance.add_row("Theme", self.theme_combo)
        self.column.addWidget(appearance)

        # ----------------------------------------------------- downloads
        downloads = Section("Downloads")
        folder_row = QWidget()
        fr = QHBoxLayout(folder_row)
        fr.setContentsMargins(0, 0, 0, 0)
        self.folder_edit = QLineEdit(str(s.resolved_download_dir()))
        self.folder_edit.editingFinished.connect(
            lambda: self._save(download_dir=self.folder_edit.text().strip())
        )
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        fr.addWidget(self.folder_edit, 1)
        fr.addWidget(browse)
        downloads.add_row("Default folder", folder_row)

        self.concurrency = QSpinBox()
        self.concurrency.setRange(1, 10)
        self.concurrency.setValue(s.max_concurrent_downloads)
        self.concurrency.valueChanged.connect(self._on_concurrency)
        downloads.add_row("Simultaneous downloads", self.concurrency)

        self.bitrate = QComboBox()
        for kbps in BITRATES:
            self.bitrate.addItem(f"{kbps} kbps", kbps)
        self.bitrate.setCurrentIndex(max(self.bitrate.findData(s.audio_bitrate_kbps), 0))
        self.bitrate.currentIndexChanged.connect(
            lambda: self._save(audio_bitrate_kbps=int(self.bitrate.currentData()))
        )
        downloads.add_row("Audio quality (MP3/M4A/Opus)", self.bitrate)

        self.clipboard_check = QCheckBox("Offer links copied to the clipboard")
        self.clipboard_check.setChecked(s.clipboard_monitoring)
        self.clipboard_check.toggled.connect(lambda v: self._save(clipboard_monitoring=v))
        downloads.add_row("Clipboard", self.clipboard_check)

        self.metadata_check = QCheckBox("Embed title, artist and chapters")
        self.metadata_check.setChecked(s.embed_metadata)
        self.metadata_check.toggled.connect(lambda v: self._save(embed_metadata=v))
        downloads.add_row("Metadata", self.metadata_check)

        self.thumbnail_check = QCheckBox("Embed thumbnail as cover art")
        self.thumbnail_check.setChecked(s.embed_thumbnail)
        self.thumbnail_check.toggled.connect(lambda v: self._save(embed_thumbnail=v))
        downloads.add_row("Cover art", self.thumbnail_check)

        self.updates_check = QCheckBox("Check for yt-dlp updates when Ryuk starts")
        self.updates_check.setChecked(s.check_updates_on_start)
        self.updates_check.toggled.connect(lambda v: self._save(check_updates_on_start=v))
        downloads.add_row("Updates", self.updates_check)
        self.column.addWidget(downloads)

        # ------------------------------------------------------ advanced
        advanced = Section(
            "Network & privacy",
            "Only change these if you know you need them.",
        )
        self.rate_limit = QSpinBox()
        self.rate_limit.setRange(0, 1_000_000)
        self.rate_limit.setSingleStep(256)
        self.rate_limit.setSuffix(" KB/s")
        self.rate_limit.setSpecialValueText("Unlimited")
        self.rate_limit.setValue(s.rate_limit_kbps)
        self.rate_limit.valueChanged.connect(lambda v: self._save(rate_limit_kbps=int(v)))
        advanced.add_row("Speed limit (per download)", self.rate_limit)

        self.proxy_edit = QLineEdit(s.proxy)
        self.proxy_edit.setPlaceholderText("e.g. socks5://127.0.0.1:1080 (leave empty for none)")
        self.proxy_edit.editingFinished.connect(self._on_proxy)
        self.proxy_error = label("", "errorText")
        self.proxy_error.hide()
        proxy_box = QWidget()
        pb = QVBoxLayout(proxy_box)
        pb.setContentsMargins(0, 0, 0, 0)
        pb.setSpacing(4)
        pb.addWidget(self.proxy_edit)
        pb.addWidget(self.proxy_error)
        advanced.add_row("Proxy", proxy_box)

        self.cookies_combo = QComboBox()
        self.cookies_combo.addItem("Don't use", "")
        for browser in COOKIE_BROWSERS:
            self.cookies_combo.addItem(browser.capitalize(), browser)
        self.cookies_combo.setCurrentIndex(
            max(self.cookies_combo.findData(s.cookies_from_browser), 0)
        )
        self.cookies_combo.currentIndexChanged.connect(
            lambda: self._save(cookies_from_browser=str(self.cookies_combo.currentData()))
        )
        advanced.add_row(
            "Use sign-in from browser",
            self.cookies_combo,
            "Lets Ryuk download media you can already watch while signed in (e.g. members-only). "
            "Cookies are read from your browser when needed and never stored by Ryuk.",
        )
        self.column.addWidget(advanced)

        # ---------------------------------------------- components (Phase 4)
        self.components_slot = QVBoxLayout()
        self.column.addLayout(self.components_slot)

        # ---------------------------------------------------------- about
        about = Section("About")
        about.body.addWidget(
            label(
                f"{__app_name__} {__version__} — a free, open-source media downloader powered by "
                "yt-dlp and FFmpeg. Only download media you have the right to download. "
                "DRM-protected content is not supported.",
                "muted",
                wrap=True,
            )
        )
        links = QHBoxLayout()
        for text, target in (
            ("Project page", QUrl(REPO_URL)),
            (
                "Supported sites",
                QUrl("https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md"),
            ),
            ("Open log folder", QUrl.fromLocalFile(str(log_dir()))),
        ):
            btn = QPushButton(text)
            btn.clicked.connect(lambda _c=False, t=target: QDesktopServices.openUrl(t))
            links.addWidget(btn)
        shortcuts = QPushButton("Keyboard shortcuts")
        shortcuts.clicked.connect(self.shortcuts_requested)
        links.addWidget(shortcuts)
        links.addStretch(1)
        about.body.addLayout(links)
        self.column.addWidget(about)
        self.column.addStretch(1)

    def add_section(self, widget: QWidget) -> None:
        self.components_slot.addWidget(widget)

    # ------------------------------------------------------------- slots
    def _save(self, **changes: object) -> None:
        self.services.settings.update(**changes)
        self.settings_changed.emit()

    def _on_theme(self) -> None:
        theme = str(self.theme_combo.currentData())
        self._save(theme=theme)
        self.theme_changed.emit(theme)

    def _on_concurrency(self, value: int) -> None:
        self._save(max_concurrent_downloads=int(value))
        self.services.queue.set_max_concurrent(int(value))

    def _on_proxy(self) -> None:
        text = self.proxy_edit.text().strip()
        try:
            validate_proxy(text)
        except ValueError as exc:
            self.proxy_error.setText(str(exc))
            self.proxy_error.show()
            return
        self.proxy_error.hide()
        self._save(proxy=text)

    def _browse(self) -> None:
        directory = QFileDialog.getExistingDirectory(
            self, "Choose default download folder", self.folder_edit.text() or str(Path.home())
        )
        if directory:
            self.folder_edit.setText(directory)
            self._save(download_dir=directory)
