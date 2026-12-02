"""Progress card for one queued/active/finished download job."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ryuk.core.formatting import human_bytes, human_duration, human_speed
from ryuk.core.models import DownloadStatus, MediaKind
from ryuk.core.queue import DownloadJob
from ryuk.gui.widgets.common import (
    AnimatedProgressBar,
    Card,
    ElidedLabel,
    StatusPill,
    Thumbnail,
    icon_button,
    refresh_icon,
)


def describe_progress(job: DownloadJob) -> str:
    """Secondary text under the title: sizes, speed, ETA or a status message."""
    p = job.progress
    if job.status is DownloadStatus.QUEUED:
        return "Waiting for a free slot…"
    if p is None:
        return ""
    if job.status is DownloadStatus.DOWNLOADING:
        parts: list[str] = []
        if p.playlist_index and p.playlist_count:
            parts.append(f"Item {p.playlist_index}/{p.playlist_count}")
        size = human_bytes(p.downloaded_bytes)
        if p.total_bytes:
            size += f" / {human_bytes(p.total_bytes)}"
        parts.append(size)
        if p.speed_bps:
            parts.append(human_speed(p.speed_bps))
        if p.eta_seconds is not None:
            parts.append(f"{human_duration(p.eta_seconds)} left")
        return "  ·  ".join(parts)
    return p.message or ""


def format_label(job: DownloadJob) -> str:
    req = job.request
    if req.kind is MediaKind.AUDIO:
        return req.audio_codec.value.upper()
    quality = req.quality.label if req.quality.max_height else "Best"
    return f"{req.container.value.upper()} · {quality.replace(' (4K)', '')}"


class DownloadCard(Card):
    cancel_requested = Signal(int)
    retry_requested = Signal(int)
    remove_requested = Signal(int)

    def __init__(self, job: DownloadJob, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.job_id = job.id
        self._files: tuple = ()

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(14)

        self.thumb = Thumbnail(112, 63)
        if job.request.kind is MediaKind.AUDIO:
            self.thumb.set_placeholder("music")
        root.addWidget(self.thumb, 0, Qt.AlignmentFlag.AlignVCenter)

        body = QVBoxLayout()
        body.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.title = ElidedLabel(job.title)
        self.title.setObjectName("sectionTitle")
        self.pill = StatusPill()
        top.addWidget(self.title, 1)
        top.addWidget(self.pill)
        body.addLayout(top)

        self.meta = QLabel()
        self.meta.setObjectName("faint")
        body.addWidget(self.meta)

        self.progress = AnimatedProgressBar()
        body.addWidget(self.progress)

        self.detail = ElidedLabel("")
        self.detail.setObjectName("muted")
        body.addWidget(self.detail)
        root.addLayout(body, 1)

        actions = QHBoxLayout()
        actions.setSpacing(2)
        self.open_button = icon_button("folder", "Show in folder")
        self.retry_button = icon_button("retry", "Retry")
        self.cancel_button = icon_button("x", "Cancel")
        self.remove_button = icon_button("trash", "Remove from list")
        self.open_button.clicked.connect(self.open_folder)
        self.retry_button.clicked.connect(lambda: self.retry_requested.emit(self.job_id))
        self.cancel_button.clicked.connect(lambda: self.cancel_requested.emit(self.job_id))
        self.remove_button.clicked.connect(lambda: self.remove_requested.emit(self.job_id))
        for b in (self.open_button, self.retry_button, self.cancel_button, self.remove_button):
            actions.addWidget(b)
        root.addLayout(actions)

        self.update_job(job)

    def set_thumbnail(self, pixmap: QPixmap) -> None:
        self.thumb.set_image(pixmap)

    def update_job(self, job: DownloadJob) -> None:
        status = job.status
        self.title.setText(job.title)
        site = f"{job.site}  ·  " if job.site else ""
        self.meta.setText(f"{site}{format_label(job)}")
        self.pill.set_status(status.value)
        self.detail.setText(describe_progress(job))
        self.set_state(status.value)
        self.progress.set_state(status.value)

        p = job.progress
        if status is DownloadStatus.DOWNLOADING and p is not None and p.fraction is not None:
            self.progress.animate_to(int(p.fraction * 1000))
        elif status in (DownloadStatus.STARTING, DownloadStatus.PROCESSING) or (
            status is DownloadStatus.DOWNLOADING
        ):
            self.progress.set_busy(True)
        elif status is DownloadStatus.COMPLETED:
            self.progress.set_busy(False)
            self.progress.setValue(1000)
        else:
            self.progress.set_busy(False)
            if status is DownloadStatus.QUEUED:
                self.progress.setValue(0)

        self._files = job.result.files if job.result else ()
        self.detail.setObjectName("errorText" if status is DownloadStatus.FAILED else "muted")
        self.detail.style().unpolish(self.detail)
        self.detail.style().polish(self.detail)

        self.cancel_button.setVisible(job.can_cancel)
        self.retry_button.setVisible(job.can_retry)
        self.remove_button.setVisible(not job.can_cancel)
        self.open_button.setVisible(status is DownloadStatus.COMPLETED and bool(self._files))

    def open_folder(self) -> None:
        if self._files:
            folder = self._files[0].parent
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def refresh_theme(self) -> None:
        for b in (self.open_button, self.retry_button, self.cancel_button, self.remove_button):
            refresh_icon(b)
