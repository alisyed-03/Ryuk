"""Queue scheduling tests using a fake, fully controllable runner."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from ryuk.core.models import DownloadProgress, DownloadRequest, DownloadResult, DownloadStatus
from ryuk.core.queue import DownloadJob, DownloadQueue, result_message


@dataclass
class FakeRun:
    request: DownloadRequest
    cancel: threading.Event
    progress: object
    done: object


@dataclass
class FakeRunner:
    runs: list[FakeRun] = field(default_factory=list)

    def __call__(self, request, cancel, progress, done) -> None:
        self.runs.append(FakeRun(request, cancel, progress, done))

    def finish(self, i: int, status: DownloadStatus = DownloadStatus.COMPLETED, **kw) -> None:
        self.runs[i].done(DownloadResult(status=status, **kw))


@dataclass
class Recorder:
    events: list[tuple[str, object]] = field(default_factory=list)

    def job_added(self, job: DownloadJob) -> None:
        self.events.append(("added", job.id))

    def job_updated(self, job: DownloadJob) -> None:
        self.events.append(("updated", (job.id, job.status)))

    def job_removed(self, job_id: int) -> None:
        self.events.append(("removed", job_id))


def _req(n: int = 0) -> DownloadRequest:
    return DownloadRequest(url=f"https://example.com/{n}", destination=Path("/tmp"))


@pytest.fixture
def runner() -> FakeRunner:
    return FakeRunner()


def test_concurrency_limit(runner: FakeRunner) -> None:
    q = DownloadQueue(runner, max_concurrent=2)
    jobs = [q.add(_req(i)) for i in range(5)]
    assert len(runner.runs) == 2
    assert q.active_count() == 2 and q.pending_count() == 3
    assert [q.get(j.id).status for j in jobs[:3]] == [
        DownloadStatus.STARTING,
        DownloadStatus.STARTING,
        DownloadStatus.QUEUED,
    ]
    runner.finish(0)
    assert len(runner.runs) == 3
    assert runner.runs[2].request.url.endswith("/2")  # FIFO order
    assert q.get(jobs[0].id).status is DownloadStatus.COMPLETED


def test_raise_concurrency_starts_more(runner: FakeRunner) -> None:
    q = DownloadQueue(runner, max_concurrent=1)
    for i in range(4):
        q.add(_req(i))
    assert len(runner.runs) == 1
    q.set_max_concurrent(3)
    assert len(runner.runs) == 3
    q.set_max_concurrent(0)
    assert q.max_concurrent == 1


def test_progress_updates_job(runner: FakeRunner) -> None:
    q = DownloadQueue(runner)
    job = q.add(_req(), title=None)
    runner.runs[0].progress(
        DownloadProgress(DownloadStatus.DOWNLOADING, 10, 100, title="Real title")
    )
    updated = q.get(job.id)
    assert updated.status is DownloadStatus.DOWNLOADING
    assert updated.progress.downloaded_bytes == 10
    assert updated.title == "Real title"


def test_terminal_progress_is_ignored_until_done(runner: FakeRunner) -> None:
    q = DownloadQueue(runner)
    job = q.add(_req())
    runner.runs[0].progress(DownloadProgress(DownloadStatus.COMPLETED))
    assert q.get(job.id).is_active


def test_cancel_queued_job_never_starts(runner: FakeRunner) -> None:
    q = DownloadQueue(runner, max_concurrent=1)
    q.add(_req(0))
    queued = q.add(_req(1))
    assert q.cancel(queued.id)
    assert q.get(queued.id).status is DownloadStatus.CANCELLED
    runner.finish(0)
    assert len(runner.runs) == 1


def test_cancel_active_job_sets_event(runner: FakeRunner) -> None:
    q = DownloadQueue(runner)
    job = q.add(_req())
    assert q.cancel(job.id)
    assert runner.runs[0].cancel.is_set()
    runner.finish(0, DownloadStatus.CANCELLED)
    assert q.get(job.id).status is DownloadStatus.CANCELLED
    assert not q.cancel(job.id)


def test_retry_failed(runner: FakeRunner) -> None:
    q = DownloadQueue(runner)
    job = q.add(_req())
    runner.finish(0, DownloadStatus.FAILED, error="boom")
    failed = q.get(job.id)
    assert failed.can_retry and failed.progress.message == "boom"
    assert q.retry(job.id)
    assert len(runner.runs) == 2
    assert q.get(job.id).attempts == 2
    assert not q.retry(job.id)  # running jobs can't be retried


def test_remove_and_clear(runner: FakeRunner) -> None:
    rec = Recorder()
    q = DownloadQueue(runner, max_concurrent=1, listener=rec)
    a = q.add(_req(0))
    b = q.add(_req(1))
    assert not q.remove(a.id)  # active
    assert q.remove(b.id)  # queued
    runner.finish(0)
    assert q.clear_finished() == 1
    assert q.jobs() == []
    assert ("removed", a.id) in rec.events and ("removed", b.id) in rec.events


def test_listener_sequence(runner: FakeRunner) -> None:
    rec = Recorder()
    q = DownloadQueue(runner, listener=rec)
    job = q.add(_req())
    runner.finish(0)
    assert rec.events == [
        ("added", job.id),
        ("updated", (job.id, DownloadStatus.STARTING)),
        ("updated", (job.id, DownloadStatus.COMPLETED)),
    ]


def test_runner_exception_marks_failed() -> None:
    def broken(*_args) -> None:
        raise RuntimeError("no threads left")

    q = DownloadQueue(broken)
    job = q.add(_req())
    assert q.get(job.id).status is DownloadStatus.FAILED


def test_done_twice_is_ignored(runner: FakeRunner) -> None:
    q = DownloadQueue(runner)
    job = q.add(_req())
    runner.finish(0)
    runner.finish(0, DownloadStatus.FAILED)
    assert q.get(job.id).status is DownloadStatus.COMPLETED


def test_wait_idle(runner: FakeRunner) -> None:
    q = DownloadQueue(runner)
    q.add(_req())
    assert not q.wait_idle(timeout=0.05)
    threading.Timer(0.05, runner.finish, args=(0,)).start()
    assert q.wait_idle(timeout=5)


def test_thread_safety_many_jobs() -> None:
    """Jobs completing concurrently from many threads never exceed the limit."""
    lock = threading.Lock()
    active = 0
    peak = 0

    def runner(request, cancel, progress, done) -> None:
        def work() -> None:
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            for i in range(5):
                progress(DownloadProgress(DownloadStatus.DOWNLOADING, i, 5))
            with lock:
                active -= 1
            done(DownloadResult(status=DownloadStatus.COMPLETED))

        threading.Thread(target=work).start()

    q = DownloadQueue(runner, max_concurrent=3)
    for i in range(40):
        q.add(_req(i))
    assert q.wait_idle(timeout=10)
    assert peak <= 3
    assert all(j.status is DownloadStatus.COMPLETED for j in q.jobs())


def test_result_message() -> None:
    assert (
        result_message(DownloadResult(DownloadStatus.COMPLETED, extra={"notes": ["GIF created."]}))
        == "Completed. GIF created."
    )
    assert result_message(DownloadResult(DownloadStatus.FAILED, error="Nope")) == "Nope"


def test_result_message_reports_saved_size(tmp_path: Path) -> None:
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x" * 2048)
    gif = tmp_path / "a.gif"
    gif.write_bytes(b"x" * 1024)
    one = DownloadResult(DownloadStatus.COMPLETED, files=(video,))
    assert result_message(one) == "Saved (2.0 KB)."
    both = DownloadResult(
        DownloadStatus.COMPLETED, files=(video, gif), extra={"notes": ["GIF created."]}
    )
    assert result_message(both) == "Saved (2 files, 3.0 KB). GIF created."
    assert result_message(DownloadResult(DownloadStatus.CANCELLED)) == "Cancelled."
