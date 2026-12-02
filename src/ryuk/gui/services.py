"""Application services shared by the pages, wired once at startup.

``QueueBridge`` adapts the Qt-free :class:`DownloadQueue` to Qt: it runs jobs
on a ``QThreadPool`` and re-emits queue notifications as signals (delivered
on the GUI thread). It also records finished jobs in the history store.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QThreadPool, Signal

from ryuk.config.paths import data_dir
from ryuk.config.settings import SettingsStore, engine_options
from ryuk.core.dependencies import DependencyReport, detect_dependencies
from ryuk.core.engine import DownloadEngine
from ryuk.core.history import HistoryStore
from ryuk.core.models import DownloadRequest, DownloadStatus, MediaKind
from ryuk.core.queue import DoneFn, DownloadJob, DownloadQueue, ProgressFn
from ryuk.gui.workers import DownloadWorker

log = logging.getLogger(__name__)


class QueueBridge(QObject):
    """Implements :class:`QueueListener` and re-emits as Qt signals."""

    added = Signal(object)  # DownloadJob
    updated = Signal(object)  # DownloadJob
    removed = Signal(int)
    finished = Signal(object)  # DownloadJob that reached a terminal state
    counts_changed = Signal(int, int)  # active, queued

    def __init__(
        self,
        pool: QThreadPool,
        settings: SettingsStore,
        history: HistoryStore,
        deps: DependencyReport,
    ) -> None:
        super().__init__()
        self._pool = pool
        self._settings = settings
        self._history = history
        self._deps = deps
        self._history_ids: dict[int, int] = {}
        self.queue = DownloadQueue(
            self._run, max_concurrent=settings.settings.max_concurrent_downloads, listener=self
        )
        # Slots on this QObject run on the GUI thread (queued connection).
        self.finished.connect(self._record_history)

    def set_dependencies(self, deps: DependencyReport) -> None:
        self._deps = deps

    # -- runner: executes each job on the QThreadPool -----------------------
    def _run(
        self, request: DownloadRequest, cancel: threading.Event, progress: ProgressFn, done: DoneFn
    ) -> None:
        engine = DownloadEngine(
            dependencies=self._deps, options=engine_options(self._settings.settings)
        )
        # The worker calls the queue's thread-safe callbacks directly from the
        # pool thread; the queue then notifies us and we emit signals.
        self._pool.start(
            DownloadWorker(request, engine, cancel_event=cancel, on_progress=progress, on_done=done)
        )

    # -- QueueListener (called from any thread) -----------------------------
    def job_added(self, job: DownloadJob) -> None:
        self.added.emit(job)
        self._emit_counts()

    def job_updated(self, job: DownloadJob) -> None:
        self.updated.emit(job)
        if job.status.is_terminal:
            self.finished.emit(job)
        self._emit_counts()

    def job_removed(self, job_id: int) -> None:
        self.removed.emit(job_id)
        self._emit_counts()

    def _emit_counts(self) -> None:
        self.counts_changed.emit(self.queue.active_count(), self.queue.pending_count())

    # -- history (GUI thread) -----------------------------------------------
    def _record_history(self, job: DownloadJob) -> None:
        if job.status is DownloadStatus.CANCELLED or self._history.closed:
            return
        req = job.request
        fmt = req.audio_codec.value if req.kind is MediaKind.AUDIO else req.container.value
        previous = self._history_ids.pop(job.id, None)
        if previous is not None:
            self._history.delete(previous)  # a successful retry replaces the failure
        result = job.result
        files: tuple[Path, ...] = result.files if result else ()
        self._history_ids[job.id] = self._history.add(
            url=req.url,
            title=job.title,
            site=job.site,
            kind=req.kind.value,
            format=fmt,
            status=job.status,
            files=files,
            error=result.error if result and job.status is DownloadStatus.FAILED else None,
            thumbnail=job.thumbnail,
            created_at=job.created_at,
            finished_at=job.finished_at,
        )


@dataclass
class AppServices:
    settings: SettingsStore
    history: HistoryStore
    deps: DependencyReport
    pool: QThreadPool
    bridge: QueueBridge

    @property
    def queue(self) -> DownloadQueue:
        return self.bridge.queue

    @classmethod
    def create(
        cls,
        settings: SettingsStore | None = None,
        history: HistoryStore | None = None,
        deps: DependencyReport | None = None,
        pool: QThreadPool | None = None,
    ) -> AppServices:
        settings = settings or SettingsStore()
        history = history or HistoryStore(data_dir() / "history.db")
        deps = deps or detect_dependencies()
        pool = pool or QThreadPool.globalInstance()
        # Room for every download slot plus metadata lookups.
        pool.setMaxThreadCount(max(pool.maxThreadCount(), DownloadQueue.MAX_CONCURRENCY + 4))
        bridge = QueueBridge(pool, settings, history, deps)
        return cls(settings=settings, history=history, deps=deps, pool=pool, bridge=bridge)

    def refresh_dependencies(self) -> DependencyReport:
        """Re-scan for FFmpeg/Deno (e.g. after installing them)."""
        detect_dependencies.cache_clear()
        self.deps = detect_dependencies()
        self.bridge.set_dependencies(self.deps)
        return self.deps

    def shutdown(self, timeout_ms: int = 5000) -> None:
        self.queue.cancel_all()
        self.pool.waitForDone(timeout_ms)
        self.history.close()
