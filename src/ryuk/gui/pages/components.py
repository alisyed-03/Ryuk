"""Settings → Components: yt-dlp updates and FFmpeg / Deno installation."""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QProcess, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ryuk.core import tools
from ryuk.core.formatting import human_bytes
from ryuk.core.updater import UpdateCheck, YtDlpUpdater, current_version
from ryuk.gui.services import AppServices
from ryuk.gui.widgets.common import Card, label
from ryuk.gui.workers import TaskWorker

log = logging.getLogger(__name__)


class ComponentRow(QWidget):
    def __init__(self, name: str, description: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setHorizontalSpacing(12)
        layout.setColumnStretch(0, 1)
        title = label(name, "sectionTitle")
        self.status = label("", "muted", wrap=True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(title, 0, 0)
        layout.addWidget(label(description, "faint", wrap=True), 1, 0)
        layout.addWidget(self.status, 2, 0)
        self.button = QPushButton()
        layout.addWidget(self.button, 0, 1, 3, 1, Qt.AlignmentFlag.AlignVCenter)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        layout.addWidget(self.progress, 3, 0, 1, 2)

    def set_busy(self, busy: bool, text: str = "") -> None:
        self.button.setEnabled(not busy)
        self.progress.setVisible(busy)
        self.progress.setRange(0, 0)
        if text:
            self.status.setText(text)

    def show_progress(self, done: int, total: int | None) -> None:
        if total:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(done / total * 1000))
            self.status.setText(f"Downloading… {human_bytes(done)} of {human_bytes(total)}")
        else:
            self.status.setText(f"Downloading… {human_bytes(done)}")


class ComponentsSection(Card):
    update_available = Signal(str)  # latest yt-dlp version
    dependencies_changed = Signal()

    def __init__(
        self,
        services: AppServices,
        updater: YtDlpUpdater | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.services = services
        self.updater = updater or YtDlpUpdater()
        self._check: UpdateCheck | None = None
        self._workers: set[TaskWorker] = set()
        self._restart_needed = False

        body = QVBoxLayout(self)
        body.setContentsMargins(18, 16, 18, 16)
        body.setSpacing(12)
        body.addWidget(label("Components", "sectionTitle"))
        body.addWidget(
            label(
                "Ryuk keeps these up to date for you. Downloads are verified with SHA-256 "
                "checksums before they are installed.",
                "muted",
                wrap=True,
            )
        )
        self.ytdlp = ComponentRow(
            "yt-dlp", "Extracts media from websites. Update it when a site stops working."
        )
        self.ffmpeg = ComponentRow(
            "FFmpeg", "Merges video and audio, converts audio and makes GIFs."
        )
        self.deno = ComponentRow(
            "Deno", "JavaScript runtime some sites (e.g. YouTube) need for full quality."
        )
        for row in (self.ytdlp, self.ffmpeg, self.deno):
            body.addWidget(row)

        self.restart_row = QHBoxLayout()
        self.restart_label = label("Restart Ryuk to finish updating.", "successText")
        self.restart_button = QPushButton("Restart now")
        self.restart_button.setProperty("variant", "primary")
        self.restart_button.clicked.connect(self.restart_app)
        self.restart_row.addWidget(self.restart_label, 1)
        self.restart_row.addWidget(self.restart_button)
        self.restart_label.hide()
        self.restart_button.hide()
        body.addLayout(self.restart_row)

        self.ytdlp.button.clicked.connect(self._on_ytdlp_clicked)
        self.ffmpeg.button.clicked.connect(lambda: self.install_tool("ffmpeg", self.ffmpeg))
        self.deno.button.clicked.connect(lambda: self.install_tool("deno", self.deno))
        self.refresh()

    # ------------------------------------------------------------ status
    def refresh(self) -> None:
        version = current_version() or "unknown"
        if self._check and self._check.available:
            self.ytdlp.status.setText(
                f"Installed: {version}  ·  Update available: {self._check.latest}"
            )
            self.ytdlp.button.setText(f"Update to {self._check.latest}")
        elif self._check:
            self.ytdlp.status.setText(f"Installed: {version}  ·  Up to date")
            self.ytdlp.button.setText("Check again")
        else:
            self.ytdlp.status.setText(f"Installed: {version}")
            self.ytdlp.button.setText("Check for updates")

        deps = self.services.deps
        for row, dep, name in (
            (self.ffmpeg, deps.ffmpeg, "ffmpeg"),
            (self.deno, deps.deno, "deno"),
        ):
            if dep.available:
                row.status.setText(f"Found: {dep.path}")
                row.button.setText("Reinstall")
            else:
                row.status.setText("Not installed")
                row.button.setText("Install")
            supported = True
            if name == "ffmpeg":
                try:
                    tools.ffmpeg_asset_name()
                except tools.UnsupportedPlatformError as exc:
                    supported = False
                    if not dep.available:
                        row.status.setText(exc.user_message)
            row.button.setVisible(supported)

    def _start(self, worker: TaskWorker) -> None:
        self._workers.add(worker)
        worker.signals.succeeded.connect(lambda _r, w=worker: self._workers.discard(w))
        worker.signals.failed.connect(lambda _m, w=worker: self._workers.discard(w))
        self.services.pool.start(worker)

    def is_busy(self) -> bool:
        return bool(self._workers)

    # ------------------------------------------------------------ yt-dlp
    def check_for_updates(self, quiet: bool = False) -> None:
        if not quiet:
            self.ytdlp.set_busy(True, "Checking for updates…")
        worker = TaskWorker(lambda _p, _c: self.updater.check())
        worker.signals.succeeded.connect(lambda check: self._on_checked(check, quiet))
        worker.signals.failed.connect(lambda msg: self._on_check_failed(msg, quiet))
        self._start(worker)

    def _on_checked(self, check: UpdateCheck, quiet: bool) -> None:
        self._check = check
        self.ytdlp.set_busy(False)
        self.refresh()
        if check.available:
            self.update_available.emit(check.latest)

    def _on_check_failed(self, message: str, quiet: bool) -> None:
        self.ytdlp.set_busy(False)
        self.refresh()
        if not quiet:
            self.ytdlp.status.setText(f"Couldn't check for updates: {message}")

    def _on_ytdlp_clicked(self) -> None:
        if self._check and self._check.available:
            self.install_update()
        else:
            self.check_for_updates()

    def install_update(self) -> None:
        check = self._check
        self.ytdlp.set_busy(True, "Downloading update…")
        worker = TaskWorker(lambda progress, cancel: self.updater.install(check, progress, cancel))
        worker.signals.progress.connect(self.ytdlp.show_progress)
        worker.signals.succeeded.connect(self._on_update_installed)
        worker.signals.failed.connect(self._on_update_failed)
        self._start(worker)

    def _on_update_installed(self, version: str) -> None:
        self.ytdlp.set_busy(False)
        self._check = None
        self.refresh()
        self.ytdlp.status.setText(f"yt-dlp {version} installed. Restart Ryuk to start using it.")
        self.ytdlp.button.setText("Check again")
        self._show_restart()

    def _on_update_failed(self, message: str) -> None:
        self.ytdlp.set_busy(False)
        self.refresh()
        self.ytdlp.status.setText(f"Update failed: {message}")

    # ------------------------------------------------------------- tools
    def install_tool(self, name: str, row: ComponentRow) -> None:
        row.set_busy(True, "Preparing download…")
        worker = TaskWorker(lambda progress, cancel: tools.install_tool(name, progress, cancel))
        worker.signals.progress.connect(row.show_progress)
        worker.signals.succeeded.connect(lambda _paths: self._on_tool_installed(row))
        worker.signals.failed.connect(lambda msg: self._on_tool_failed(row, msg))
        self._start(worker)

    def _on_tool_installed(self, row: ComponentRow) -> None:
        row.set_busy(False)
        self.services.refresh_dependencies()
        self.refresh()
        self.dependencies_changed.emit()

    def _on_tool_failed(self, row: ComponentRow, message: str) -> None:
        row.set_busy(False)
        self.refresh()
        row.status.setText(f"Installation failed: {message}")

    # ----------------------------------------------------------- restart
    def _show_restart(self) -> None:
        self._restart_needed = True
        self.restart_label.show()
        self.restart_button.show()

    def restart_app(self) -> None:
        busy = self.services.queue.active_count() + self.services.queue.pending_count()
        if (
            busy
            and QMessageBox.question(
                self,
                "Restart Ryuk",
                f"{busy} download(s) will be stopped and can be resumed later. Restart now?",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        args = sys.argv[1:] if getattr(sys, "frozen", False) else ["-m", "ryuk", *sys.argv[1:]]
        if QProcess.startDetached(sys.executable, args)[0]:
            window = self.window()
            if window is not None:
                window.close()
            QApplication.quit()
        else:
            QMessageBox.warning(
                self, "Restart Ryuk", "Please close and reopen Ryuk to finish updating."
            )
