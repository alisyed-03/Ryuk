"""Translate a :class:`DownloadRequest` into yt-dlp parameters.

This is the only module that knows yt-dlp's format-selection mini-language.
See yt-dlp's README sections "FORMAT SELECTION" and "Sorting Formats".
"""

from __future__ import annotations

from typing import Any

from ryuk.core.errors import MissingDependencyError
from ryuk.core.models import AudioCodec, DownloadRequest, MediaKind, VideoContainer

DEFAULT_TEMPLATE = "%(title).180B [%(id)s].%(ext)s"
PLAYLIST_TEMPLATE = (
    "%(playlist_title,playlist_id|Playlist).120B/"
    "%(playlist_index|0)03d - %(title).150B [%(id)s].%(ext)s"
)

# Codec preference passed to format_sort *after* resolution, so a higher
# resolution always wins and the container only breaks ties.
_CONTAINER_SORT: dict[VideoContainer, list[str]] = {
    VideoContainer.MP4: ["ext:mp4:m4a"],
    VideoContainer.WEBM: ["ext:webm:webm"],
    VideoContainer.MKV: [],
}

# merge_output_format: WebM only accepts VP8/VP9/AV1 + Vorbis/Opus, so when a
# site offers nothing compatible yt-dlp falls back to MKV instead of failing.
_MERGE_FORMAT: dict[VideoContainer, str] = {
    VideoContainer.MP4: "mp4",
    VideoContainer.WEBM: "webm/mkv",
    VideoContainer.MKV: "mkv",
}

# Audio streams that can be kept as-is for each target (avoids re-encoding).
_AUDIO_PREFERENCE: dict[AudioCodec, str] = {
    AudioCodec.M4A: "ba[ext=m4a]/ba/b",
    AudioCodec.OPUS: "ba[acodec=opus]/ba/b",
}
_LOSSLESS = frozenset({AudioCodec.WAV, AudioCodec.FLAC})


def video_format_selector(max_height: int | None, can_merge: bool) -> str:
    """Build a ``format`` string, falling back to *something* rather than failing."""
    limit = f"[height<={max_height}]" if max_height else ""
    if can_merge:
        if limit:
            return f"bv*{limit}+ba/b{limit}/bv*+ba/b"
        return "bv*+ba/b"
    # Without FFmpeg only pre-muxed single files can be produced.
    return f"b{limit}/b" if limit else "b"


def build_format_params(request: DownloadRequest, can_merge: bool) -> dict[str, Any]:
    """Return the yt-dlp params controlling which streams are fetched and how they're processed."""
    postprocessors: list[dict[str, Any]] = []
    params: dict[str, Any] = {}

    if request.kind is MediaKind.AUDIO:
        codec = request.audio_codec
        params["format"] = _AUDIO_PREFERENCE.get(codec, "ba/b")
        if codec is not AudioCodec.ORIGINAL:
            if not can_merge:
                raise MissingDependencyError(
                    f"Converting audio to {codec.value.upper()} requires FFmpeg. "
                    "Choose 'Original' or install FFmpeg."
                )
            pp: dict[str, Any] = {"key": "FFmpegExtractAudio", "preferredcodec": codec.value}
            if codec not in _LOSSLESS:
                pp["preferredquality"] = str(request.audio_bitrate_kbps)
            postprocessors.append(pp)
    else:
        height = request.quality.max_height
        container = request.container
        params["format"] = video_format_selector(height, can_merge)
        params["format_sort"] = [f"res:{height}" if height else "res", *_CONTAINER_SORT[container]]
        if can_merge:
            params["merge_output_format"] = _MERGE_FORMAT[container]
            if container is not VideoContainer.WEBM:
                # Normalise single-file downloads (e.g. a .flv) into the chosen container.
                postprocessors.append(
                    {"key": "FFmpegVideoRemuxer", "preferedformat": container.value}
                )

    if request.subtitles:
        params["writesubtitles"] = True
        params["subtitleslangs"] = list(request.subtitles)
        if request.embed_subtitles and request.kind is MediaKind.VIDEO and can_merge:
            postprocessors.append({"key": "FFmpegEmbedSubtitle", "already_have_subtitle": False})

    params["postprocessors"] = postprocessors
    return params


def output_template(request: DownloadRequest) -> str:
    if request.filename_template:
        return request.filename_template
    return PLAYLIST_TEMPLATE if request.is_playlist else DEFAULT_TEMPLATE
