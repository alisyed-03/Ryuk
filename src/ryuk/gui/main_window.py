"""Main window: sidebar navigation + stacked pages."""

from __future__ import annotations

import logging

from PySide6.QtCore import QByteArray, QEasingCurve, QPropertyAnimation, QTimer, Slot
from PySide6.QtGui import QCloseEvent, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QWidget,
)

from ryuk import __app_name__
from ryuk.core.validation import find_url_in_text
from ryuk.gui.pages.components import ComponentsSection
from ryuk.gui.pages.downloads import DownloadsPage
from ryuk.gui.pages.history import HistoryPage
from ryuk.gui.pages.home import HomePage
from ryuk.gui.pages.settings import SettingsPage
from ryuk.gui.services import AppServices
from ryuk.gui.theme import apply_theme
from ryuk.gui.thumbnails import ThumbnailLoader
from ryuk.gui.widgets.sidebar import Sidebar

log = logging.getLogger(__name__)

HOME, DOWNLOADS, HISTORY, SETTINGS = range(4)


class MainWindow(QMainWindow):
    def __init__(self, services: AppServices | None = None) -> None:
        super().__init__()
        self.services = services or AppServices.create()
        self.thumbnails = ThumbnailLoader(self)
        self.setWindowTitle(__app_name__)
        self.setMinimumSize(760, 560)
        self.resize(1080, 760)

        root = QWidget()
        root.setObjectName("appRoot")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.sidebar = Sidebar()
        self.stack = QStackedWidget()
        layout.addWidget(self.sidebar)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.home = HomePage(self.services, self.thumbnails)
        self.downloads = DownloadsPage(self.services, self.thumbnails)
        self.history = HistoryPage(self.services)
        self.settings_page = SettingsPage(self.services)
        for page in (self.home, self.downloads, self.history, self.settings_page):
            self.stack.addWidget(page)
        self.components = ComponentsSection(self.services)
        self.settings_page.add_section(self.components)
        self.components.update_available.connect(self._on_update_available)
        self.components.dependencies_changed.connect(self._on_dependencies_changed)

        self.sidebar.page_selected.connect(self.show_page)
        self.home.show_downloads.connect(lambda: self.show_page(DOWNLOADS))
        self.history.redownload.connect(self._redownload)
        self.settings_page.theme_changed.connect(self.set_theme)
        self.settings_page.settings_changed.connect(self.home.reload_settings)
        self.services.bridge.counts_changed.connect(self._on_counts)
        self.services.bridge.finished.connect(self._on_job_finished)

        clipboard = QGuiApplication.clipboard()
        clipboard.dataChanged.connect(self._check_clipboard)
        QShortcut(QKeySequence("Ctrl+L"), self, self._focus_url)

        s = self.services.settings.settings
        if s.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(s.window_geometry.encode()))
        self._warn_missing_dependencies()
        QTimer.singleShot(0, self._check_clipboard)
        if s.check_updates_on_start:
            QTimer.singleShot(3000, lambda: self.components.check_for_updates(quiet=True))

    # ------------------------------------------------------------ navigation
    @Slot(int)
    def show_page(self, index: int) -> None:
        if self.stack.currentIndex() == index:
            return
        self.sidebar.select(index)
        self.stack.setCurrentIndex(index)
        page = self.stack.currentWidget()
        if page is None:
            return
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", page)
        anim.setDuration(160)
        anim.setStartValue(0.35)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda: page.setGraphicsEffect(None))  # type: ignore[arg-type]
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        if index == HISTORY:
            self.history.refresh()

    def _focus_url(self) -> None:
        self.show_page(HOME)
        self.home.url_edit.setFocus()
        self.home.url_edit.selectAll()

    def _redownload(self, url: str) -> None:
        self.show_page(HOME)
        self.home.url_edit.setText(url)
        self.home.fetch_info()

    # --------------------------------------------------------------- events
    @Slot(int, int)
    def _on_counts(self, active: int, queued: int) -> None:
        self.sidebar.set_downloads_badge(active + queued)
        title = __app_name__
        if active or queued:
            title += f" — {active} downloading" + (f", {queued} queued" if queued else "")
        self.setWindowTitle(title)

    @Slot(object)
    def _on_job_finished(self, _job: object) -> None:
        if not self.isActiveWindow():
            QApplication.alert(self)  # flash the taskbar entry

    @Slot()
    def _check_clipboard(self) -> None:
        if not self.services.settings.settings.clipboard_monitoring:
            return
        url = find_url_in_text(QGuiApplication.clipboard().text()[:4096])
        if url:
            self.home.offer_clipboard_url(url)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == event.Type.ActivationChange and self.isActiveWindow():
            # Some platforms don't signal clipboard changes made while unfocused.
            self._check_clipboard()

    # ---------------------------------------------------------------- theme
    @Slot(str)
    def set_theme(self, name: str) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, name)
        combo = self.settings_page.theme_combo
        if combo.currentData() != name:
            combo.blockSignals(True)
            combo.setCurrentIndex(max(combo.findData(name), 0))
            combo.blockSignals(False)
        self.sidebar.refresh_icons()
        for page in (self.home, self.downloads, self.history):
            page.refresh_theme()

    @Slot(str)
    def _on_update_available(self, version: str) -> None:
        self.sidebar.buttons[SETTINGS].set_badge(1)
        self.sidebar.buttons[SETTINGS].setToolTip(f"Settings — yt-dlp {version} is available")

    @Slot()
    def _on_dependencies_changed(self) -> None:
        self.home.error_banner.hide()
        self.home.reload_settings()

    def _warn_missing_dependencies(self) -> None:
        if not self.services.deps.ffmpeg.available:
            self.home._show_error(
                "FFmpeg wasn't found. Downloads still work, but quality may be limited and "
                "audio conversion and GIFs are unavailable. Install it from Settings → Components."
            )

    # ---------------------------------------------------------------- close
    def closeEvent(self, event: QCloseEvent) -> None:
        busy = self.services.queue.active_count() + self.services.queue.pending_count()
        if busy:
            answer = QMessageBox.question(
                self,
                "Downloads in progress",
                f"{busy} download(s) are still running or queued.\n"
                "Quit anyway? Partially downloaded files are kept and can be resumed later.",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        geometry = bytes(self.saveGeometry().toBase64().data()).decode()
        self.services.settings.update(window_geometry=geometry)
        self.services.shutdown()
        super().closeEvent(event)
