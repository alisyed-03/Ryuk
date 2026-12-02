"""Queue + playlist planning + engine against the local server."""

from __future__ import annotations

from pathlib import Path

import pytest

from ryuk.core.engine import DownloadEngine
from ryuk.core.inspector import MediaInspector
from ryuk.core.models import DownloadRequest, DownloadStatus
from ryuk.core.playlist import plan_playlist
from ryuk.core.queue import DownloadQueue, thread_runner

from .conftest import MediaServer, requires_ffmpeg

pytestmark = [pytest.mark.integration, requires_ffmpeg]


def test_multi_video_page_is_a_playlist(media_server: MediaServer) -> None:
    info = MediaInspector().inspect(media_server.url("multi.html"))
    assert info.is_playlist
    assert len(info.entries) == 2
    assert all(e.url and e.url.startswith("http") for e in info.entries)


def test_playlist_jobs_download_concurrently(media_server: MediaServer, tmp_path: Path) -> None:
    info = MediaInspector().inspect(media_server.url("multi.html"))
    jobs = plan_playlist(info, DownloadRequest(url=info.url, destination=tmp_path))
    queue = DownloadQueue(thread_runner(DownloadEngine()), max_concurrent=2)
    for planned in jobs:
        queue.add(planned.request, title=planned.title)
    assert queue.wait_idle(timeout=60)
    assert [j.status for j in queue.jobs()] == [DownloadStatus.COMPLETED] * 2
    folder = tmp_path / "Two Clips"
    names = sorted(p.name for p in folder.iterdir())
    assert len(names) == 2
    assert names[0].startswith("001 - ") and names[1].startswith("002 - ")


def test_playlist_items_single_job(media_server: MediaServer, tmp_path: Path) -> None:
    result = DownloadEngine().download(
        DownloadRequest(
            url=media_server.url("multi.html"),
            destination=tmp_path,
            is_playlist=True,
            playlist_items="2",
        )
    )
    assert result.status is DownloadStatus.COMPLETED, result.error
    assert len(result.files) == 1
