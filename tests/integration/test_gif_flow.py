"""GIF creation with real FFmpeg, both standalone and through the engine."""

from __future__ import annotations

import shutil
import threading
from pathlib import Path

import pytest

from ryuk.core.engine import DownloadEngine
from ryuk.core.errors import CancelledError
from ryuk.core.gif import GifClipError, GifOptions, GifTooLongError, create_gif, probe_duration
from ryuk.core.models import DownloadProgress, DownloadRequest, DownloadStatus, MediaKind

from .conftest import MediaServer, requires_ffmpeg

pytestmark = [pytest.mark.integration, requires_ffmpeg]

FFMPEG = Path(shutil.which("ffmpeg") or "ffmpeg")
FFPROBE = Path(shutil.which("ffprobe") or "ffprobe")


def _is_gif(path: Path) -> bool:
    return path.read_bytes()[:6] in (b"GIF89a", b"GIF87a")


def test_create_gif_from_short_clip(media_root: Path, tmp_path: Path) -> None:
    src = tmp_path / "clip.mp4"
    shutil.copy(media_root / "clip.mp4", src)
    assert probe_duration(FFPROBE, src) == pytest.approx(3.0, abs=0.2)
    gif = create_gif(src, ffmpeg=FFMPEG, ffprobe=FFPROBE, options=GifOptions(fps=10, max_width=200))
    assert gif == tmp_path / "clip.gif"
    assert _is_gif(gif)
    assert probe_duration(FFPROBE, gif) == pytest.approx(3.0, abs=0.3)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["clip.gif", "clip.mp4"]


def test_long_clip_rejected(media_root: Path, tmp_path: Path) -> None:
    src = tmp_path / "long.mp4"
    shutil.copy(media_root / "long.mp4", src)
    with pytest.raises(GifTooLongError):
        create_gif(src, ffmpeg=FFMPEG, ffprobe=FFPROBE)
    assert not list(tmp_path.glob("*.gif"))


def test_clip_of_long_video(media_root: Path, tmp_path: Path) -> None:
    src = tmp_path / "long.mp4"
    shutil.copy(media_root / "long.mp4", src)
    gif = create_gif(src, ffmpeg=FFMPEG, ffprobe=FFPROBE, clip=(3.0, 7.0))
    assert _is_gif(gif)
    assert probe_duration(FFPROBE, gif) == pytest.approx(4.0, abs=0.3)


def test_clip_is_trimmed_to_video_end(media_root: Path, tmp_path: Path) -> None:
    src = tmp_path / "long.mp4"
    shutil.copy(media_root / "long.mp4", src)
    gif = create_gif(src, ffmpeg=FFMPEG, ffprobe=FFPROBE, clip=(9.0, 19.0))
    assert probe_duration(FFPROBE, gif) == pytest.approx(3.0, abs=0.3)


def test_clip_starting_after_the_end_is_rejected(media_root: Path, tmp_path: Path) -> None:
    src = tmp_path / "long.mp4"
    shutil.copy(media_root / "long.mp4", src)
    with pytest.raises(GifClipError):
        create_gif(src, ffmpeg=FFMPEG, ffprobe=FFPROBE, clip=(30.0, 35.0))
    assert not list(tmp_path.glob("*.gif"))


def test_cancel_leaves_no_partial_gif(media_root: Path, tmp_path: Path) -> None:
    src = tmp_path / "clip.mp4"
    shutil.copy(media_root / "clip.mp4", src)
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(CancelledError):
        create_gif(src, ffmpeg=FFMPEG, ffprobe=FFPROBE, cancel_event=cancel)
    assert [p.name for p in tmp_path.iterdir()] == ["clip.mp4"]


def test_engine_makes_gif_for_short_video(media_server: MediaServer, tmp_path: Path) -> None:
    events: list[DownloadProgress] = []
    result = DownloadEngine().download(
        DownloadRequest(url=media_server.url("clip.mp4"), destination=tmp_path, make_gif=True),
        on_progress=events.append,
    )
    assert result.status is DownloadStatus.COMPLETED, result.error
    video, gif = result.files
    assert video.suffix == ".mp4" and gif.suffix == ".gif" and _is_gif(gif)
    assert any(e.message == "Creating GIF…" for e in events)
    assert "GIF created" in (events[-1].message or "")


def test_engine_skips_gif_for_long_video(media_server: MediaServer, tmp_path: Path) -> None:
    events: list[DownloadProgress] = []
    result = DownloadEngine().download(
        DownloadRequest(url=media_server.url("long.mp4"), destination=tmp_path, make_gif=True),
        on_progress=events.append,
    )
    assert result.status is DownloadStatus.COMPLETED
    assert [f.suffix for f in result.files] == [".mp4"]
    assert "No GIF made" in (events[-1].message or "")


def test_engine_makes_gif_from_clip_of_long_video(
    media_server: MediaServer, tmp_path: Path
) -> None:
    result = DownloadEngine().download(
        DownloadRequest(
            url=media_server.url("long.mp4"),
            destination=tmp_path,
            make_gif=True,
            gif_clip=(2.0, 8.0),
        )
    )
    assert result.status is DownloadStatus.COMPLETED, result.error
    video, gif = result.files
    assert video.suffix == ".mp4" and _is_gif(gif)
    assert probe_duration(FFPROBE, gif) == pytest.approx(6.0, abs=0.3)


def test_engine_ignores_gif_for_audio(media_server: MediaServer, tmp_path: Path) -> None:
    result = DownloadEngine().download(
        DownloadRequest(
            url=media_server.url("clip.mp4"),
            destination=tmp_path,
            kind=MediaKind.AUDIO,
            make_gif=True,
        )
    )
    assert result.status is DownloadStatus.COMPLETED
    assert not list(tmp_path.glob("*.gif"))
