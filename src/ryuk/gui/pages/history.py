"""History page: searchable list of past downloads."""

from __future__ import annotations

import datetime as dt

from PySide6.QtCore import Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ryuk.core.history import HistoryEntry
from ryuk.core.models import DownloadStatus
from ryuk.gui.services import AppServices
from ryuk.gui.widgets.common import Card, ElidedLabel, StatusPill, icon_button, label, refresh_icon

PAGE_LIMIT = 200


def _when(ts: float | None) -> str:
    if not ts:
        return ""
    moment = dt.datetime.fromtimestamp(ts)
    today = dt.date.today()
    if moment.date() == today:
        return f"Today {moment:%H:%M}"
    if moment.date() == today - dt.timedelta(days=1):
        return f"Yesterday {moment:%H:%M}"
    return f"{moment:%b %d, %Y}"


class HistoryRow(Card):
    redownload = Signal(str)
    delete_requested = Signal(int)

    def __init__(self, entry: HistoryEntry, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.entry = entry
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 10, 10)
        layout.setSpacing(12)

        body = QVBoxLayout()
        body.setSpacing(3)
        top = QHBoxLayout()
        self.title = ElidedLabel(entry.title)
        self.title.setObjectName("sectionTitle")
        pill = StatusPill()
        pill.set_status(entry.status.value)
        top.addWidget(self.title, 1)
        top.addWidget(pill)
        body.addLayout(top)
        meta = [entry.site or "", entry.format.upper(), _when(entry.finished_at)]
        if entry.status is DownloadStatus.COMPLETED and entry.files and not entry.existing_files:
            meta.append("file moved or deleted")
        body.addWidget(label("  ·  ".join(m for m in meta if m), "faint"))
        if entry.error:
            err = ElidedLabel(entry.error)
            err.setObjectName("errorText")
            body.addWidget(err)
        layout.addLayout(body, 1)

        files = entry.existing_files
        self.open_button = icon_button("play", "Open file")
        self.open_button.setVisible(bool(files))
        self.open_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(files[0])))
        )
        self.folder_button = icon_button("folder", "Show in folder")
        self.folder_button.setVisible(bool(files))
        self.folder_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(files[0].parent)))
        )
        self.copy_button = icon_button("link", "Copy link")
        self.copy_button.clicked.connect(lambda: QGuiApplication.clipboard().setText(entry.url))
        self.again_button = icon_button("retry", "Download again")
        self.again_button.clicked.connect(lambda: self.redownload.emit(entry.url))
        self.delete_button = icon_button("trash", "Remove from history")
        self.delete_button.clicked.connect(lambda: self.delete_requested.emit(entry.id))
        for b in (
            self.open_button,
            self.folder_button,
            self.copy_button,
            self.again_button,
            self.delete_button,
        ):
            layout.addWidget(b)

    def refresh_theme(self) -> None:
        for b in (
            self.open_button,
            self.folder_button,
            self.copy_button,
            self.again_button,
            self.delete_button,
        ):
            refresh_icon(b)


class HistoryPage(QWidget):
    redownload = Signal(str)

    def __init__(self, services: AppServices, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.services = services
        self.rows: list[HistoryRow] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 16)
        root.setSpacing(14)
        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(label("History", "pageTitle"))
        self.summary = label("", "pageSubtitle")
        titles.addWidget(self.summary)
        header.addLayout(titles, 1)
        self.clear_button = QPushButton("Clear history")
        self.clear_button.setProperty("variant", "danger")
        self.clear_button.clicked.connect(self._confirm_clear)
        header.addWidget(self.clear_button, 0, Qt.AlignmentFlag.AlignBottom)
        root.addLayout(header)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by title, site or link…")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Search history")
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(200)
        self._search_timer.timeout.connect(self.refresh)
        self.search.textChanged.connect(lambda _t: self._search_timer.start())
        root.addWidget(self.search)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("scrollContent")
        self.list_layout = QVBoxLayout(content)
        self.list_layout.setContentsMargins(0, 0, 6, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch(1)
        self.scroll_area.setWidget(content)
        root.addWidget(self.scroll_area, 1)

        self.empty = QLabel()
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty, 1)

        services.bridge.finished.connect(lambda _job: QTimer.singleShot(0, self.refresh))
        self.refresh()

    @Slot()
    def refresh(self) -> None:
        if self.services.history.closed:  # late signal while the app shuts down
            return
        for row in self.rows:
            self.list_layout.removeWidget(row)
            row.deleteLater()
        self.rows.clear()
        term = self.search.text()
        entries = self.services.history.list(term, limit=PAGE_LIMIT)
        for entry in entries:
            row = HistoryRow(entry)
            row.redownload.connect(self.redownload.emit)
            row.delete_requested.connect(self._delete)
            self.list_layout.insertWidget(self.list_layout.count() - 1, row)
            self.rows.append(row)
        total = self.services.history.count()
        self.summary.setText(
            f"{total} item{'s' if total != 1 else ''}" if total else "Nothing here yet"
        )
        self.scroll_area.setVisible(bool(entries))
        self.empty.setVisible(not entries)
        self.empty.setText(
            "No matches." if term.strip() and total else "Finished downloads will appear here."
        )
        self.clear_button.setEnabled(total > 0)

    def _delete(self, entry_id: int) -> None:
        self.services.history.delete(entry_id)
        self.refresh()

    def _confirm_clear(self) -> None:
        answer = QMessageBox.question(
            self,
            "Clear history",
            "Remove all entries from your download history?\nDownloaded files are not deleted.",
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.services.history.clear()
            self.refresh()

    def refresh_theme(self) -> None:
        for row in self.rows:
            row.refresh_theme()
