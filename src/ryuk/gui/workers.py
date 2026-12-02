"""Qt bridge: run core operations on a QThreadPool and report back via signals.

Workers hold no widgets. Signals emitted from a pool thread are delivered to
slots on the GUI thread through Qt's queued connections, which makes them the
only cross-thread channel the UI needs.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, Signal

from ryuk.core.engine import DownloadEngine
from ryuk.core.errors import RyukError, translate_exception
from ryuk.core.inspector import MediaInspector
from ryuk.core.models import DownloadProgress, DownloadRequest, DownloadResult, DownloadStatus

log = logging.getLogger(__name__)


class InspectSignals(QObject):
    succeeded = Signal(int, object)  # token, MediaInfo
    failed = Signal(int, str)  # token, user message


class InspectWorker(QRunnable):
    """Fetch metadata for a URL. ``token`` lets the UI ignore stale results
    when the user starts a new lookup before the previous one returns."""

    def __init__(self, token: int, url: str, inspector: MediaInspector | None = None) -> None:
        super().__init__()
        self.token = token
        self.url = url
        self.inspector = inspector or MediaInspector()
        self.signals = InspectSignals()

    def run(self) -> None:
        try:
            info = self.inspector.inspect(self.url)
        except RyukError as exc:
            self.signals.failed.emit(self.token, exc.user_message)
        except Exception as exc:  # last-resort guard: never kill the pool thread
            log.exception("Unexpected inspection error")
            self.signals.failed.emit(self.token, translate_exception(exc).user_message)
        else:
            self.signals.succeeded.emit(self.token, info)


class DownloadSignals(QObject):
    progress = Signal(object)  # DownloadProgress
    finished = Signal(object)  # DownloadResult


class DownloadWorker(QRunnable):
    """Run one download. Results are delivered via Qt signals and, optionally,
    plain callbacks invoked on the worker thread (used by the queue)."""

    def __init__(
        self,
        request: DownloadRequest,
        engine: DownloadEngine | None = None,
        cancel_event: threading.Event | None = None,
        on_progress: Callable[[DownloadProgress], None] | None = None,
        on_done: Callable[[DownloadResult], None] | None = None,
    ) -> None:
        super().__init__()
        self.request = request
        self.engine = engine or DownloadEngine()
        self.signals = DownloadSignals()
        self._cancel = cancel_event or threading.Event()
        self._on_progress = on_progress
        self._on_done = on_done

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def _progress(self, p: DownloadProgress) -> None:
        if self._on_progress is not None:
            self._on_progress(p)
        self.signals.progress.emit(p)

    def run(self) -> None:
        try:
            result = self.engine.download(
                self.request, on_progress=self._progress, cancel_event=self._cancel
            )
        except Exception as exc:  # engine.download shouldn't raise, but be defensive
            log.exception("Unexpected download error")
            result = DownloadResult(
                status=DownloadStatus.FAILED, error=translate_exception(exc).user_message
            )
        if self._on_done is not None:
            try:
                self._on_done(result)
            except Exception:
                log.exception("on_done callback failed")
        self.signals.finished.emit(result)


__all__ = [
    "DownloadProgress",
    "DownloadSignals",
    "DownloadWorker",
    "InspectSignals",
    "InspectWorker",
]


class TaskSignals(QObject):
    progress = Signal(int, object)  # done, total (int | None)
    succeeded = Signal(object)
    failed = Signal(str)


class TaskWorker(QRunnable):
    """Run ``fn(progress, cancel)`` on the pool; for updates and installs."""

    def __init__(
        self, fn: Callable[[Callable[[int, int | None], None], threading.Event], object]
    ) -> None:
        super().__init__()
        self.fn = fn
        self.signals = TaskSignals()
        self.cancel_event = threading.Event()

    def run(self) -> None:
        try:
            result = self.fn(self.signals.progress.emit, self.cancel_event)
        except RyukError as exc:
            log.warning("Task failed: %s", exc.detail)
            self.signals.failed.emit(exc.user_message)
        except Exception as exc:
            log.exception("Task failed")
            self.signals.failed.emit(translate_exception(exc).user_message)
        else:
            self.signals.succeeded.emit(result)
