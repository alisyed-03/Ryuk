"""End-to-end tests: real yt-dlp + FFmpeg against a local HTTP server."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from ryuk.core import dependencies
from ryuk.core.dependencies import Dependency, DependencyReport
from ryuk.core.engine import DownloadEngine
from ryuk.core.errors import MediaUnavailableError, UnsupportedSiteError
from ryuk.core.inspector import MediaInspector
from ryuk.core.models import (
    AudioCodec,
    DownloadProgress,
    DownloadRequest,
    DownloadStatus,
    MediaKind,
    QualityPreset,
    VideoContainer,
)

from .conftest import MediaServer, requires_ffmpeg

pytestmark = [pytest.mark.integration, requires_ffmpeg]


def _probe(path: Path) -> dict:
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        pytest.skip("ffprobe not installed")
    out = subprocess.run(
        [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(out.stdout)


def _run(request: DownloadRequest) -> tuple[object, list[DownloadProgress]]:
    events: list[DownloadProgress] = []
    result = DownloadEngine().download(request, on_progress=events.append)
    return result, events


def test_inspect_direct_file(media_server: MediaServer) -> None:
    info = MediaInspector().inspect(media_server.url("clip.mp4"))
    assert info.title == "clip"
    assert not info.is_playlist
    assert info.extractor == "Web page"


def test_inspect_html5_page(media_server: MediaServer) -> None:
    info = MediaInspector().inspect(media_server.url("page.html"))
    assert info.title.startswith("Test Page Video")


def test_inspect_hls_reports_heights(media_server: MediaServer) -> None:
    info = MediaInspector().inspect(media_server.url("hls/master.m3u8"))
    assert info.heights == (720, 360)
    labels = [p.label for p in info.available_presets()]
    assert "720p" in labels and "1080p" not in labels


def test_inspect_missing_page_is_friendly(media_server: MediaServer) -> None:
    with pytest.raises((MediaUnavailableError, UnsupportedSiteError)) as exc_info:
        MediaInspector().inspect(media_server.url("does-not-exist.mp4"))
    assert "Traceback" not in exc_info.value.user_message


def test_inspect_page_without_media_is_unsupported(
    media_server: MediaServer, media_root: Path
) -> None:
    (media_root / "empty.html").write_text("<html><title>Nothing</title><p>hi</p></html>")
    with pytest.raises(UnsupportedSiteError):
        MediaInspector().inspect(media_server.url("empty.html"))


@pytest.mark.parametrize("container", list(VideoContainer))
def test_video_download_container(
    media_server: MediaServer, tmp_path: Path, container: VideoContainer
) -> None:
    result, events = _run(
        DownloadRequest(url=media_server.url("clip.mp4"), destination=tmp_path, container=container)
    )
    assert result.status is DownloadStatus.COMPLETED, result.error
    (file,) = result.files
    assert file.exists()
    # WebM can't hold H.264, so yt-dlp keeps a compatible container instead of failing.
    expected = {"webm": {".webm", ".mp4", ".mkv"}}.get(container.value, {f".{container.value}"})
    assert file.suffix in expected
    statuses = [e.status for e in events]
    assert statuses[0] is DownloadStatus.STARTING
    assert DownloadStatus.DOWNLOADING in statuses
    assert statuses[-1] is DownloadStatus.COMPLETED


def test_progress_reports_bytes(media_server: MediaServer, tmp_path: Path) -> None:
    _, events = _run(DownloadRequest(url=media_server.url("big.mp4"), destination=tmp_path))
    downloading = [e for e in events if e.status is DownloadStatus.DOWNLOADING]
    assert downloading
    last = downloading[-1]
    assert last.total_bytes and last.downloaded_bytes == last.total_bytes
    assert last.fraction == 1.0


@pytest.mark.parametrize(("height", "expected"), [(None, 720), (720, 720), (480, 360)])
def test_quality_limit_and_merge(
    media_server: MediaServer, tmp_path: Path, height: int | None, expected: int
) -> None:
    result, events = _run(
        DownloadRequest(
            url=media_server.url("hls/master.m3u8"),
            destination=tmp_path,
            quality=QualityPreset("test", height),
            container=VideoContainer.MP4,
        )
    )
    assert result.status is DownloadStatus.COMPLETED, result.error
    (file,) = result.files
    streams = _probe(file)["streams"]
    video = [s for s in streams if s["codec_type"] == "video"]
    audio = [s for s in streams if s["codec_type"] == "audio"]
    assert video and video[0]["height"] == expected
    assert audio, "separate audio rendition should have been merged"
    assert any(e.status is DownloadStatus.PROCESSING for e in events)


@pytest.mark.parametrize(
    ("codec", "suffix", "probe_codec"),
    [
        (AudioCodec.MP3, ".mp3", "mp3"),
        (AudioCodec.M4A, ".m4a", "aac"),
        (AudioCodec.WAV, ".wav", "pcm_s16le"),
        (AudioCodec.FLAC, ".flac", "flac"),
        (AudioCodec.OPUS, ".opus", "opus"),
    ],
)
def test_audio_extraction(
    media_server: MediaServer, tmp_path: Path, codec: AudioCodec, suffix: str, probe_codec: str
) -> None:
    result, _ = _run(
        DownloadRequest(
            url=media_server.url("clip.mp4"),
            destination=tmp_path,
            kind=MediaKind.AUDIO,
            audio_codec=codec,
        )
    )
    assert result.status is DownloadStatus.COMPLETED, result.error
    (file,) = result.files
    assert file.suffix == suffix
    streams = _probe(file)["streams"]
    assert [s["codec_name"] for s in streams] == [probe_codec]


def test_cancel_keeps_partial_and_resume_completes(
    slow_media_server: MediaServer, tmp_path: Path
) -> None:
    cancel = threading.Event()
    seen: list[DownloadProgress] = []

    def on_progress(p: DownloadProgress) -> None:
        seen.append(p)
        if p.status is DownloadStatus.DOWNLOADING and p.downloaded_bytes > 100_000:
            cancel.set()

    request = DownloadRequest(url=slow_media_server.url("big.mp4"), destination=tmp_path)
    result = DownloadEngine().download(request, on_progress=on_progress, cancel_event=cancel)
    assert result.status is DownloadStatus.CANCELLED
    assert seen[-1].status is DownloadStatus.CANCELLED
    parts = list(tmp_path.glob("*.part"))
    assert parts, "partial file should be kept for resuming"
    partial_size = parts[0].stat().st_size

    resumed: list[DownloadProgress] = []
    result = DownloadEngine().download(request, on_progress=resumed.append)
    assert result.status is DownloadStatus.COMPLETED, result.error
    first = next(e for e in resumed if e.status is DownloadStatus.DOWNLOADING)
    assert first.downloaded_bytes >= partial_size  # resumed, not restarted
    assert not list(tmp_path.glob("*.part"))


def test_cancel_before_start(media_server: MediaServer, tmp_path: Path) -> None:
    cancel = threading.Event()
    cancel.set()
    result = DownloadEngine().download(
        DownloadRequest(url=media_server.url("clip.mp4"), destination=tmp_path), cancel_event=cancel
    )
    assert result.status is DownloadStatus.CANCELLED
    assert not list(tmp_path.iterdir())


def test_failed_download_returns_friendly_error(media_server: MediaServer, tmp_path: Path) -> None:
    result, events = _run(DownloadRequest(url=media_server.url("nope.mp4"), destination=tmp_path))
    assert result.status is DownloadStatus.FAILED
    assert result.error and "ERROR" not in result.error
    assert events[-1].status is DownloadStatus.FAILED


def _broken_tools(tmp_path: Path) -> DependencyReport:
    """FFmpeg/ffprobe files that exist but can't run (like ones blocked by antivirus)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    suffix = ".exe" if sys.platform == "win32" else ""
    tools = {}
    for name in ("ffmpeg", "ffprobe"):
        exe = bin_dir / f"{name}{suffix}"
        exe.write_text("not a program")
        tools[name] = Dependency(name, exe)
    return DependencyReport(
        ffmpeg=tools["ffmpeg"], ffprobe=tools["ffprobe"], deno=Dependency("deno", None)
    )


def test_ffmpeg_that_wont_start_is_reported(
    media_server: MediaServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _broken_tools(tmp_path)
    monkeypatch.setattr(dependencies, "binary_candidates", lambda name: [deps.ffmpeg.path])
    out = tmp_path / "out"
    out.mkdir()
    result = DownloadEngine(dependencies=deps).download(
        DownloadRequest(url=media_server.url("hls/master.m3u8"), destination=out)
    )
    assert result.status is DownloadStatus.FAILED
    assert result.error and "couldn't be started" in result.error


def test_falls_back_to_an_ffmpeg_that_runs(
    media_server: MediaServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _broken_tools(tmp_path)
    working = Path(shutil.which("ffmpeg") or "")
    monkeypatch.setattr(dependencies, "binary_candidates", lambda name: [deps.ffmpeg.path, working])
    out = tmp_path / "out"
    out.mkdir()
    result = DownloadEngine(dependencies=deps).download(
        DownloadRequest(url=media_server.url("hls/master.m3u8"), destination=out)
    )
    assert result.status is DownloadStatus.COMPLETED, result.error
    assert len(result.files) == 1
