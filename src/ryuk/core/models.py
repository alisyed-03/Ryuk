"""Immutable data objects shared between the core and the GUI.

These decouple the rest of the application from yt-dlp's raw ``info_dict``
structure, which is large, loosely typed and may change between releases.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class MediaKind(str, enum.Enum):
    """Whether the user wants a video file or an audio-only file."""

    VIDEO = "video"
    AUDIO = "audio"


class VideoContainer(str, enum.Enum):
    MP4 = "mp4"
    WEBM = "webm"
    MKV = "mkv"


class AudioCodec(str, enum.Enum):
    """Target audio formats. ``ORIGINAL`` keeps the source stream untouched."""

    ORIGINAL = "original"
    MP3 = "mp3"
    M4A = "m4a"
    OPUS = "opus"
    WAV = "wav"
    FLAC = "flac"


class DownloadStatus(str, enum.Enum):
    QUEUED = "queued"
    STARTING = "starting"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"

    @property
    def is_terminal(self) -> bool:
        return self in (DownloadStatus.COMPLETED, DownloadStatus.CANCELLED, DownloadStatus.FAILED)


@dataclass(frozen=True, slots=True)
class QualityPreset:
    """A user-facing resolution choice. ``max_height=None`` means best available."""

    label: str
    max_height: int | None


QUALITY_BEST = QualityPreset("Best available", None)
QUALITY_PRESETS: tuple[QualityPreset, ...] = (
    QUALITY_BEST,
    QualityPreset("2160p (4K)", 2160),
    QualityPreset("1440p", 1440),
    QualityPreset("1080p", 1080),
    QualityPreset("720p", 720),
    QualityPreset("480p", 480),
    QualityPreset("360p", 360),
)


@dataclass(frozen=True, slots=True)
class PlaylistEntry:
    index: int
    title: str
    url: str | None
    duration: float | None = None


@dataclass(frozen=True, slots=True)
class MediaInfo:
    """Metadata about a URL, produced by :mod:`ryuk.core.inspector`."""

    url: str
    title: str
    extractor: str
    webpage_url: str
    media_id: str | None = None
    uploader: str | None = None
    duration: float | None = None
    thumbnail: str | None = None
    heights: tuple[int, ...] = ()
    has_video: bool = True
    has_audio: bool = True
    subtitle_languages: tuple[str, ...] = ()
    is_playlist: bool = False
    entries: tuple[PlaylistEntry, ...] = ()

    @property
    def max_height(self) -> int | None:
        return max(self.heights) if self.heights else None

    def available_presets(self) -> list[QualityPreset]:
        """Presets that make sense for this media.

        "Best" is always offered. Fixed presets are offered when the source has
        a stream at least that tall, or always when heights are unknown
        (playlists, or extractors that do not report resolution).
        """
        if self.max_height is None:
            return list(QUALITY_PRESETS)
        presets = [QUALITY_BEST]
        presets.extend(
            p
            for p in QUALITY_PRESETS
            if p.max_height is not None and p.max_height <= self.max_height
        )
        return presets


@dataclass(frozen=True, slots=True)
class DownloadRequest:
    """Everything the engine needs to perform one download job."""

    url: str
    destination: Path
    kind: MediaKind = MediaKind.VIDEO
    quality: QualityPreset = QUALITY_BEST
    container: VideoContainer = VideoContainer.MP4
    audio_codec: AudioCodec = AudioCodec.MP3
    audio_bitrate_kbps: int = 192
    is_playlist: bool = False
    playlist_items: str | None = None  # e.g. "1,3,5-7"; None = all
    subtitles: tuple[str, ...] = ()
    embed_subtitles: bool = True
    filename_template: str | None = None
    make_gif: bool = False  # also create a GIF if the video is short enough
    # (start, end) in seconds: the part of a longer video to turn into the GIF.
    gif_clip: tuple[float, float] | None = None


@dataclass(frozen=True, slots=True)
class DownloadProgress:
    """A progress snapshot emitted by the engine while a job runs."""

    status: DownloadStatus
    downloaded_bytes: int = 0
    total_bytes: int | None = None
    speed_bps: float | None = None
    eta_seconds: float | None = None
    filename: str | None = None
    title: str | None = None
    playlist_index: int | None = None
    playlist_count: int | None = None
    message: str | None = None

    @property
    def fraction(self) -> float | None:
        """Completion in ``[0, 1]`` or ``None`` when the total is unknown."""
        if not self.total_bytes:
            return None
        return max(0.0, min(1.0, self.downloaded_bytes / self.total_bytes))


@dataclass(frozen=True, slots=True)
class DownloadResult:
    status: DownloadStatus
    files: tuple[Path, ...] = ()
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
