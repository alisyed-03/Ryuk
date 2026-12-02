from __future__ import annotations

from ryuk.core.models import DownloadProgress, DownloadStatus


def test_fraction() -> None:
    assert DownloadProgress(DownloadStatus.DOWNLOADING, 50, 200).fraction == 0.25
    assert DownloadProgress(DownloadStatus.DOWNLOADING, 50, None).fraction is None
    assert DownloadProgress(DownloadStatus.DOWNLOADING, 500, 200).fraction == 1.0


def test_terminal_status() -> None:
    assert DownloadStatus.COMPLETED.is_terminal
    assert DownloadStatus.FAILED.is_terminal
    assert DownloadStatus.CANCELLED.is_terminal
    assert not DownloadStatus.DOWNLOADING.is_terminal
