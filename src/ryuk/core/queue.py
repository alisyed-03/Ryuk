"""Download queue: scheduling, concurrency limit and job lifecycle.

The queue is Qt-free. It decides *when* a job runs and tracks its state;
*how* a job runs is injected as a :data:`JobRunner`. The GUI injects a runner
that executes on a ``QThreadPool``; tests and a future CLI can use
:func:`thread_runner`.

All public methods are thread-safe. Runner callbacks may arrive on any
thread; listener notifications are made outside the internal lock so a
listener may call back into the queue.

Lifecycle::

    QUEUED -> STARTING -> DOWNLOADING <-> PROCESSING -> COMPLETED
       |         |              |                    \\-> FAILED   -> (retry) QUEUED
       \\---------+--------------+----------------------> CANCELLED -> (retry) QUEUED
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Protocol

from ryuk.core.engine import DownloadEngine
from ryuk.core.formatting import human_bytes
from ryuk.core.models import DownloadProgress, DownloadRequest, DownloadResult, DownloadStatus

log = logging.getLogger(__name__)

ProgressFn = Callable[[DownloadProgress], None]
DoneFn = Callable[[DownloadResult], None]
JobRunner = Callable[[DownloadRequest, threading.Event, ProgressFn, DoneFn], None]
"""Start a download asynchronously; must eventually call ``done`` exactly once."""


@dataclass(frozen=True, slots=True)
class DownloadJob:
    """Immutable snapshot of a job; the queue replaces it on every change."""

    id: int
    request: DownloadRequest
    title: str
    site: str | None = None
    thumbnail: str | None = None
    status: DownloadStatus = DownloadStatus.QUEUED
    progress: DownloadProgress | None = None
    result: DownloadResult | None = None
    attempts: int = 0
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    @property
    def is_active(self) -> bool:
        return self.status in (
            DownloadStatus.STARTING,
            DownloadStatus.DOWNLOADING,
            DownloadStatus.PROCESSING,
        )

    @property
    def can_retry(self) -> bool:
        return self.status in (DownloadStatus.FAILED, DownloadStatus.CANCELLED)

    @property
    def can_cancel(self) -> bool:
        return self.status is DownloadStatus.QUEUED or self.is_active


def result_message(result: DownloadResult) -> str:
    """One-line, user-facing summary of a finished job."""
    if result.status is DownloadStatus.COMPLETED:
        parts = ["Completed."]
        sizes = [f.stat().st_size for f in result.files if f.is_file()]
        if sizes:
            count = f"{len(sizes)} files, " if len(sizes) > 1 else ""
            parts = [f"Saved ({count}{human_bytes(sum(sizes))})."]
        if result.error:
            parts.append(result.error)
        parts.extend(str(n) for n in result.extra.get("notes", []))
        return " ".join(parts)
    if result.status is DownloadStatus.CANCELLED:
        return "Cancelled."
    return result.error or "Download failed."


class QueueListener(Protocol):
    def job_added(self, job: DownloadJob) -> None: ...
    def job_updated(self, job: DownloadJob) -> None: ...
    def job_removed(self, job_id: int) -> None: ...


class _NullListener:
    def job_added(self, job: DownloadJob) -> None:
        pass

    def job_updated(self, job: DownloadJob) -> None:
        pass

    def job_removed(self, job_id: int) -> None:
        pass


def thread_runner(engine: DownloadEngine | None = None) -> JobRunner:
    """A runner that executes each job on a daemon ``threading.Thread``."""
    eng = engine or DownloadEngine()

    def run(
        request: DownloadRequest, cancel: threading.Event, progress: ProgressFn, done: DoneFn
    ) -> None:
        def target() -> None:
            done(eng.download(request, on_progress=progress, cancel_event=cancel))

        threading.Thread(target=target, name="ryuk-download", daemon=True).start()

    return run


class DownloadQueue:
    MAX_CONCURRENCY = 10

    def __init__(
        self,
        runner: JobRunner,
        max_concurrent: int = 3,
        listener: QueueListener | None = None,
    ) -> None:
        self._runner = runner
        self._listener: QueueListener = listener or _NullListener()
        self._lock = threading.RLock()
        self._jobs: dict[int, DownloadJob] = {}
        self._cancel_events: dict[int, threading.Event] = {}
        self._ids = itertools.count(1)
        self._max_concurrent = self._clamp(max_concurrent)
        self._idle = threading.Condition(self._lock)

    # ------------------------------------------------------------ queries
    @staticmethod
    def _clamp(n: int) -> int:
        return max(1, min(DownloadQueue.MAX_CONCURRENCY, int(n)))

    @property
    def max_concurrent(self) -> int:
        return self._max_concurrent

    def set_listener(self, listener: QueueListener) -> None:
        self._listener = listener

    def jobs(self) -> list[DownloadJob]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.id)

    def get(self, job_id: int) -> DownloadJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def active_count(self) -> int:
        with self._lock:
            return sum(1 for j in self._jobs.values() if j.is_active)

    def pending_count(self) -> int:
        with self._lock:
            return sum(1 for j in self._jobs.values() if j.status is DownloadStatus.QUEUED)

    # ----------------------------------------------------------- commands
    def add(
        self,
        request: DownloadRequest,
        title: str | None = None,
        site: str | None = None,
        thumbnail: str | None = None,
    ) -> DownloadJob:
        with self._lock:
            job = DownloadJob(
                id=next(self._ids),
                request=request,
                title=title or request.url,
                site=site,
                thumbnail=thumbnail,
            )
            self._jobs[job.id] = job
        self._listener.job_added(job)
        self._pump()
        return job

    def cancel(self, job_id: int) -> bool:
        notify: DownloadJob | None = None
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or not job.can_cancel:
                return False
            if job.status is DownloadStatus.QUEUED:
                notify = self._replace(
                    job,
                    status=DownloadStatus.CANCELLED,
                    finished_at=time.time(),
                    progress=DownloadProgress(DownloadStatus.CANCELLED, message="Cancelled."),
                )
            else:
                self._cancel_events[job_id].set()
        if notify:
            self._listener.job_updated(notify)
            self._notify_idle()
        return True

    def cancel_all(self) -> None:
        for job in self.jobs():
            self.cancel(job.id)

    def retry(self, job_id: int) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or not job.can_retry:
                return False
            updated = self._replace(
                job, status=DownloadStatus.QUEUED, progress=None, result=None, finished_at=None
            )
        self._listener.job_updated(updated)
        self._pump()
        return True

    def remove(self, job_id: int) -> bool:
        """Remove a job that isn't running (cancel it first if it is)."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.is_active:
                return False
            del self._jobs[job_id]
        self._listener.job_removed(job_id)
        return True

    def clear_finished(self) -> int:
        with self._lock:
            finished = [j.id for j in self._jobs.values() if j.status.is_terminal]
            for job_id in finished:
                del self._jobs[job_id]
        for job_id in finished:
            self._listener.job_removed(job_id)
        return len(finished)

    def set_max_concurrent(self, n: int) -> None:
        with self._lock:
            self._max_concurrent = self._clamp(n)
        self._pump()

    def wait_idle(self, timeout: float | None = None) -> bool:
        """Block until no job is queued or active. Mainly for tests and shutdown."""
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._idle:
            while any(
                j.is_active or j.status is DownloadStatus.QUEUED for j in self._jobs.values()
            ):
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    return False
                self._idle.wait(remaining)
            return True

    # ----------------------------------------------------------- internals
    def _replace(self, job: DownloadJob, **changes: object) -> DownloadJob:
        updated = replace(job, **changes)  # type: ignore[arg-type]
        self._jobs[job.id] = updated
        return updated

    def _notify_idle(self) -> None:
        with self._idle:
            self._idle.notify_all()

    def _pump(self) -> None:
        """Start queued jobs while there is free capacity."""
        to_start: list[DownloadJob] = []
        with self._lock:
            free = self._max_concurrent - sum(1 for j in self._jobs.values() if j.is_active)
            for job in sorted(self._jobs.values(), key=lambda j: j.id):
                if free <= 0:
                    break
                if job.status is DownloadStatus.QUEUED:
                    started = self._replace(
                        job,
                        status=DownloadStatus.STARTING,
                        attempts=job.attempts + 1,
                        progress=DownloadProgress(DownloadStatus.STARTING, message="Starting…"),
                    )
                    self._cancel_events[job.id] = threading.Event()
                    to_start.append(started)
                    free -= 1
        for job in to_start:
            self._listener.job_updated(job)
            self._start(job)

    def _start(self, job: DownloadJob) -> None:
        job_id = job.id
        cancel = self._cancel_events[job_id]

        def on_progress(p: DownloadProgress) -> None:
            self._on_progress(job_id, p)

        done_called = threading.Event()

        def on_done(result: DownloadResult) -> None:
            if done_called.is_set():
                log.warning("Runner reported job %s done twice", job_id)
                return
            done_called.set()
            self._on_done(job_id, result)

        try:
            self._runner(job.request, cancel, on_progress, on_done)
        except Exception as exc:
            log.exception("Runner failed to start job %s", job_id)
            on_done(DownloadResult(status=DownloadStatus.FAILED, error=f"Couldn't start: {exc}"))

    def _on_progress(self, job_id: int, p: DownloadProgress) -> None:
        if p.status.is_terminal:
            return  # the result callback is authoritative for terminal state
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or not job.is_active:
                return
            title = job.title
            if p.title and job.request.is_playlist is False and title == job.request.url:
                title = p.title
            updated = self._replace(job, status=p.status, progress=p, title=title)
        self._listener.job_updated(updated)

    def _on_done(self, job_id: int, result: DownloadResult) -> None:
        with self._lock:
            self._cancel_events.pop(job_id, None)
            job = self._jobs.get(job_id)
            updated = None
            if job is not None:
                updated = self._replace(
                    job,
                    status=result.status,
                    result=result,
                    finished_at=time.time(),
                    progress=DownloadProgress(result.status, message=result_message(result)),
                )
        if updated is not None:
            self._listener.job_updated(updated)
        self._pump()
        self._notify_idle()
