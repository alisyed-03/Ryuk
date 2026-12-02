from __future__ import annotations

from pathlib import Path

import pytest

from ryuk.core.errors import MissingDependencyError
from ryuk.core.formats import (
    DEFAULT_TEMPLATE,
    PLAYLIST_TEMPLATE,
    build_format_params,
    output_template,
    video_format_selector,
)
from ryuk.core.models import AudioCodec, DownloadRequest, MediaKind, QualityPreset, VideoContainer

DEST = Path("/tmp/out")


def _req(**kw) -> DownloadRequest:
    return DownloadRequest(url="https://example.com/v", destination=DEST, **kw)


def test_video_selector_variants() -> None:
    assert video_format_selector(None, True) == "bv*+ba/b"
    assert video_format_selector(1080, True) == "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b"
    assert video_format_selector(720, False) == "b[height<=720]/b"
    assert video_format_selector(None, False) == "b"


@pytest.mark.parametrize(
    ("container", "merge", "sort_tail", "remux"),
    [
        (VideoContainer.MP4, "mp4", ["ext:mp4:m4a"], True),
        (VideoContainer.WEBM, "webm/mkv", ["ext:webm:webm"], False),
        (VideoContainer.MKV, "mkv", [], True),
    ],
)
def test_video_params(
    container: VideoContainer, merge: str, sort_tail: list[str], remux: bool
) -> None:
    params = build_format_params(
        _req(container=container, quality=QualityPreset("1080p", 1080)), can_merge=True
    )
    assert params["merge_output_format"] == merge
    assert params["format_sort"] == ["res:1080", *sort_tail]
    keys = [pp["key"] for pp in params["postprocessors"]]
    assert ("FFmpegVideoRemuxer" in keys) is remux


def test_resolution_sorts_before_container() -> None:
    params = build_format_params(_req(), can_merge=True)
    assert params["format_sort"][0] == "res"


def test_video_without_ffmpeg_has_no_merge_or_pp() -> None:
    params = build_format_params(_req(), can_merge=False)
    assert "merge_output_format" not in params
    assert params["postprocessors"] == []


@pytest.mark.parametrize("codec", [AudioCodec.MP3, AudioCodec.M4A, AudioCodec.OPUS])
def test_lossy_audio_has_bitrate(codec: AudioCodec) -> None:
    params = build_format_params(
        _req(kind=MediaKind.AUDIO, audio_codec=codec, audio_bitrate_kbps=256), True
    )
    (pp,) = params["postprocessors"]
    assert pp == {
        "key": "FFmpegExtractAudio",
        "preferredcodec": codec.value,
        "preferredquality": "256",
    }


@pytest.mark.parametrize("codec", [AudioCodec.WAV, AudioCodec.FLAC])
def test_lossless_audio_has_no_bitrate(codec: AudioCodec) -> None:
    (pp,) = build_format_params(_req(kind=MediaKind.AUDIO, audio_codec=codec), True)[
        "postprocessors"
    ]
    assert "preferredquality" not in pp


def test_original_audio_needs_no_ffmpeg() -> None:
    params = build_format_params(_req(kind=MediaKind.AUDIO, audio_codec=AudioCodec.ORIGINAL), False)
    assert params["format"] == "ba/b"
    assert params["postprocessors"] == []


def test_audio_conversion_without_ffmpeg_raises() -> None:
    with pytest.raises(MissingDependencyError):
        build_format_params(_req(kind=MediaKind.AUDIO, audio_codec=AudioCodec.MP3), False)


def test_subtitles() -> None:
    params = build_format_params(_req(subtitles=("en", "fr")), True)
    assert params["writesubtitles"] is True
    assert params["subtitleslangs"] == ["en", "fr"]
    assert any(pp["key"] == "FFmpegEmbedSubtitle" for pp in params["postprocessors"])


def test_output_templates() -> None:
    assert output_template(_req()) == DEFAULT_TEMPLATE
    assert output_template(_req(is_playlist=True)) == PLAYLIST_TEMPLATE
    assert output_template(_req(filename_template="%(id)s.%(ext)s")) == "%(id)s.%(ext)s"
