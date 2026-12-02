"""Translate yt-dlp failures into messages a non-technical user can act on.

yt-dlp reports most problems as ``DownloadError``/``ExtractorError`` whose
text is aimed at developers (``ERROR: [youtube] abc: Sign in to confirm...``).
:func:`translate_exception` maps them onto a small set of :class:`RyukError`
subclasses, each carrying a short, friendly ``user_message`` and the original
technical ``detail`` for the log file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from yt_dlp.utils import (
    DownloadCancelled,
    DownloadError,
    ExtractorError,
    GeoRestrictedError,
    PostProcessingError,
    UnsupportedError,
    YoutubeDLError,
)


class RyukError(Exception):
    """Base class for errors that are safe to show to the user."""

    user_message: str = "Something went wrong while processing this link."

    def __init__(self, user_message: str | None = None, detail: str | None = None) -> None:
        if user_message:
            self.user_message = user_message
        self.detail = detail or self.user_message
        super().__init__(self.user_message)


class InvalidUrlError(RyukError):
    user_message = (
        "That doesn't look like a valid web address. Links should start with http:// or https://."
    )


class InvalidDestinationError(RyukError):
    user_message = "The selected download folder can't be used."


class UnsupportedSiteError(RyukError):
    user_message = (
        "This website or link isn't supported, or no downloadable media was found on the page."
    )


class DrmProtectedError(RyukError):
    user_message = "This media is DRM-protected and can't be downloaded."


class GeoBlockedError(RyukError):
    user_message = "This media isn't available in your country."


class LoginRequiredError(RyukError):
    user_message = (
        "This media requires signing in (it may be private, members-only or age-restricted)."
    )


class MediaUnavailableError(RyukError):
    user_message = "This media is unavailable. It may have been removed or made private."


class NetworkError(RyukError):
    user_message = "Couldn't reach the website. Check your internet connection and try again."


class MissingDependencyError(RyukError):
    user_message = "A required component (FFmpeg) is missing, so this format can't be produced."


class FFmpegUnusableError(MissingDependencyError):
    """FFmpeg exists on disk but the operating system won't let it run."""

    user_message = (
        "FFmpeg is installed but couldn't be started. Security software may be blocking it."
    )

    @classmethod
    def with_reason(cls, reason: str) -> FFmpegUnusableError:
        return cls(
            f"FFmpeg is installed but couldn't be started ({reason}). "
            "Security software such as an antivirus or Smart App Control may be blocking it.",
            detail=reason,
        )


class FFmpegFailedError(RyukError):
    user_message = "FFmpeg failed while processing this media."


class LiveStreamError(RyukError):
    user_message = "This live stream hasn't started yet or can't be downloaded right now."


class ProcessingError(RyukError):
    user_message = "The download finished but converting the file failed."


class CancelledError(RyukError):
    user_message = "Download cancelled."


@dataclass(frozen=True, slots=True)
class _Rule:
    pattern: re.Pattern[str]
    error: type[RyukError]


def _rule(pattern: str, error: type[RyukError]) -> _Rule:
    return _Rule(re.compile(pattern, re.IGNORECASE), error)


# Ordered: first match wins. Patterns target wording that has been stable in
# yt-dlp for years; unknown messages fall through to a generic RyukError.
_RULES: tuple[_Rule, ...] = (
    _rule(r"\bDRM\b", DrmProtectedError),
    _rule(r"available (in|from) your (country|location)|geo.?restrict", GeoBlockedError),
    _rule(
        r"sign in|log ?in|login required|private video|members.only|age.restrict|"
        r"confirm your age|cookies",
        LoginRequiredError,
    ),
    _rule(
        r"(ffmpeg|ffprobe)( and ffmpeg)? (is not installed|not found)|"
        r"ffmpeg-location .* does not exist",
        MissingDependencyError,
    ),
    _rule(r"ffmpeg|ffprobe", FFmpegFailedError),
    _rule(r"unsupported url|no video formats found|no media found", UnsupportedSiteError),
    _rule(
        r"live event will begin|premieres in|is not currently live|user is not live",
        LiveStreamError,
    ),
    _rule(
        r"video unavailable|has been removed|no longer available|does not exist|"
        r"HTTP Error 404|HTTP Error 410",
        MediaUnavailableError,
    ),
    _rule(
        r"getaddrinfo|name or service not known|temporary failure in name resolution|"
        r"timed out|connection (refused|reset|aborted)|network is unreachable|"
        r"unable to download webpage|failed to resolve|ssl|certificate",
        NetworkError,
    ),
)

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_PREFIX_RE = re.compile(r"^\s*ERROR:\s*(\[[^\]]+\]\s*)?([\w-]+:\s*)?", re.IGNORECASE)


def clean_message(text: str) -> str:
    """Strip ANSI colours and yt-dlp's ``ERROR: [site] id:`` prefix."""
    text = _ANSI_RE.sub("", text).strip()
    return _PREFIX_RE.sub("", text, count=1).strip()


def translate_message(text: str) -> RyukError:
    """Map a raw yt-dlp error string to a :class:`RyukError`."""
    detail = clean_message(text)
    for rule in _RULES:
        if rule.pattern.search(detail):
            return rule.error(detail=detail)
    return RyukError(detail=detail)


def translate_exception(exc: BaseException) -> RyukError:
    """Map any exception raised while using yt-dlp to a :class:`RyukError`."""
    if isinstance(exc, RyukError):
        return exc
    if isinstance(exc, DownloadCancelled):
        return CancelledError(detail=str(exc))

    # DownloadError wraps the real cause in ``exc_info``.
    cause: BaseException | None = None
    if isinstance(exc, DownloadError) and exc.exc_info and exc.exc_info[1] is not None:
        cause = exc.exc_info[1]
        if isinstance(cause, DownloadCancelled):
            return CancelledError(detail=str(cause))

    root = cause or exc
    if isinstance(root, UnsupportedError):
        return UnsupportedSiteError(detail=clean_message(str(root)))
    if isinstance(root, GeoRestrictedError):
        return GeoBlockedError(detail=clean_message(str(root)))
    if isinstance(root, PostProcessingError):
        translated = translate_message(str(root))
        if type(translated) is RyukError:
            return ProcessingError(detail=translated.detail)
        return translated
    if isinstance(root, (ExtractorError, YoutubeDLError, OSError)):
        return translate_message(str(exc) if cause is None else f"{exc} {cause}")
    return RyukError(detail=f"{type(exc).__name__}: {exc}")
