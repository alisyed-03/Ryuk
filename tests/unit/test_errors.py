from __future__ import annotations

import pytest
from yt_dlp.utils import (
    DownloadCancelled,
    DownloadError,
    ExtractorError,
    GeoRestrictedError,
    PostProcessingError,
    UnsupportedError,
)

from ryuk.core import errors as e


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("ERROR: [youtube] abc: This video is DRM protected", e.DrmProtectedError),
        ("ERROR: [youtube] abc: Sign in to confirm your age", e.LoginRequiredError),
        (
            "ERROR: [youtube] abc: Private video. Sign in if you've been granted access",
            e.LoginRequiredError,
        ),
        (
            "ERROR: [x] The uploader has not made this video available in your country",
            e.GeoBlockedError,
        ),
        ("ERROR: Unsupported URL: https://example.com", e.UnsupportedSiteError),
        ("ERROR: [youtube] abc: Video unavailable", e.MediaUnavailableError),
        (
            "ERROR: unable to download video data: HTTP Error 404: Not Found",
            e.MediaUnavailableError,
        ),
        ("ERROR: [Errno -2] Name or service not known", e.NetworkError),
        ("ERROR: Unable to download webpage: timed out", e.NetworkError),
        (
            "ERROR: You have requested merging of multiple formats but ffmpeg is not installed",
            e.MissingDependencyError,
        ),
        ("ERROR: ffprobe and ffmpeg not found. Please install", e.MissingDependencyError),
        ("ERROR: ffmpeg exited with code 1", e.FFmpegFailedError),
        ("ERROR: Postprocessing: ffmpeg version mismatch", e.FFmpegFailedError),
        ("ERROR: [youtube] abc: This live event will begin in 3 hours", e.LiveStreamError),
        ("ERROR: something completely new happened", e.RyukError),
    ],
)
def test_translate_message(message: str, expected: type[e.RyukError]) -> None:
    err = e.translate_message(message)
    assert type(err) is expected
    assert err.user_message
    assert not err.detail.startswith("ERROR")


def test_clean_message_strips_ansi_and_prefix() -> None:
    raw = "\x1b[0;31mERROR:\x1b[0m [youtube] dQw4w9WgXcQ: Video unavailable"
    assert e.clean_message(raw) == "Video unavailable"


def test_translate_exception_types() -> None:
    assert isinstance(e.translate_exception(DownloadCancelled()), e.CancelledError)
    assert isinstance(
        e.translate_exception(UnsupportedError("https://x.com")), e.UnsupportedSiteError
    )
    assert isinstance(e.translate_exception(GeoRestrictedError("blocked")), e.GeoBlockedError)
    assert isinstance(
        e.translate_exception(ExtractorError("This video is DRM protected", expected=True)),
        e.DrmProtectedError,
    )
    assert isinstance(
        e.translate_exception(PostProcessingError("Conversion failed!")), e.ProcessingError
    )
    assert isinstance(e.translate_exception(ValueError("boom")), e.RyukError)


def test_translate_wrapped_download_error() -> None:
    cause = DownloadCancelled()
    wrapped = DownloadError("ERROR: cancelled", exc_info=(type(cause), cause, None))
    assert isinstance(e.translate_exception(wrapped), e.CancelledError)

    cause2 = UnsupportedError("https://example.com/x")
    wrapped2 = DownloadError("ERROR: Unsupported URL", exc_info=(type(cause2), cause2, None))
    assert isinstance(e.translate_exception(wrapped2), e.UnsupportedSiteError)


def test_ryuk_error_passthrough() -> None:
    err = e.NetworkError()
    assert e.translate_exception(err) is err
