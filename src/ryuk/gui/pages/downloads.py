"""Downloads page: one progress card per job in the queue."""

from __future__ import annotations

from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ryuk.core.queue import DownloadJob
from ryuk.gui.services import AppServices
from ryuk.gui.thumbnails import ThumbnailLoader
from ryuk.gui.widgets.common import fade_in, label
from ryuk.gui.widgets.download_card import DownloadCard


class DownloadsPage(QWidget):
    def __init__(
        self, services: AppServices, thumbnails: ThumbnailLoader, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.services = services
        self.thumbnails = thumbnails
        self.cards: dict[int, DownloadCard] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 16)
        root.setSpacing(14)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(label("Downloads", "pageTitle"))
        self.summary = label("", "pageSubtitle")
        titles.addWidget(self.summary)
        header.addLayout(titles, 1)
        self.cancel_all_button = QPushButton("Cancel all")
        self.cancel_all_button.clicked.connect(self.services.queue.cancel_all)
        self.clear_button = QPushButton("Clear finished")
        self.clear_button.clicked.connect(self.services.queue.clear_finished)
        header.addWidget(self.cancel_all_button, 0, Qt.AlignmentFlag.AlignBottom)
        header.addWidget(self.clear_button, 0, Qt.AlignmentFlag.AlignBottom)
        root.addLayout(header)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("scrollContent")
        self.list_layout = QVBoxLayout(content)
        self.list_layout.setContentsMargins(0, 0, 6, 0)
        self.list_layout.setSpacing(10)
        self.list_layout.addStretch(1)
        self.scroll_area.setWidget(content)
        root.addWidget(self.scroll_area, 1)

        self.empty = QLabel("No downloads yet.\nPaste a link on the Home page to get started.")
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty, 1)

        bridge = services.bridge
        bridge.added.connect(self.on_job_added)
        bridge.updated.connect(self.on_job_updated)
        bridge.removed.connect(self.on_job_removed)
        thumbnails.loaded.connect(self._on_thumbnail)
        for job in services.queue.jobs():
            self.on_job_added(job)
        self._refresh_summary()

    @Slot(object)
    def on_job_added(self, job: DownloadJob) -> None:
        if job.id in self.cards:
            return
        card = DownloadCard(job)
        card.cancel_requested.connect(self.services.queue.cancel)
        card.retry_requested.connect(self.services.queue.retry)
        card.remove_requested.connect(self.services.queue.remove)
        self.cards[job.id] = card
        # Newest first.
        self.list_layout.insertWidget(0, card)
        fade_in(card)
        self.thumbnails.request(job.thumbnail)
        self._refresh_summary()

    @Slot(object)
    def on_job_updated(self, job: DownloadJob) -> None:
        card = self.cards.get(job.id)
        if card is None:
            self.on_job_added(job)
            card = self.cards[job.id]
        card.update_job(job)
        self._refresh_summary()

    @Slot(int)
    def on_job_removed(self, job_id: int) -> None:
        card = self.cards.pop(job_id, None)
        if card is not None:
            self.list_layout.removeWidget(card)
            card.deleteLater()
        self._refresh_summary()

    @Slot(str, QPixmap)
    def _on_thumbnail(self, url: str, pixmap: QPixmap) -> None:
        for job in self.services.queue.jobs():
            if job.thumbnail == url and job.id in self.cards:
                self.cards[job.id].set_thumbnail(pixmap)

    def _refresh_summary(self) -> None:
        jobs = self.services.queue.jobs()
        active = sum(1 for j in jobs if j.is_active)
        queued = self.services.queue.pending_count()
        finished = sum(1 for j in jobs if j.status.is_terminal)
        parts = []
        if active:
            parts.append(f"{active} downloading")
        if queued:
            parts.append(f"{queued} queued")
        if finished:
            parts.append(f"{finished} finished")
        self.summary.setText("  ·  ".join(parts) or "Nothing in the queue")
        has_jobs = bool(jobs)
        self.scroll_area.setVisible(has_jobs)
        self.empty.setVisible(not has_jobs)
        self.cancel_all_button.setEnabled(active + queued > 0)
        self.clear_button.setEnabled(finished > 0)

    def refresh_theme(self) -> None:
        for card in self.cards.values():
            card.refresh_theme()
