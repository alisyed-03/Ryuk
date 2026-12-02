"""Retrieve metadata for a URL without downloading it, and detect the source site."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from functools import lru_cache
from typing import Any

import yt_dlp
from yt_dlp.extractor import gen_extractor_classes, get_info_extractor

from ryuk.core.dependencies import ytdlp_dependency_params
from ryuk.core.errors import UnsupportedSiteError, translate_exception
from ryuk.core.models import MediaInfo, PlaylistEntry
from ryuk.core.validation import normalize_url
from ryuk.core.ytdl_logger import YtdlLogger

log = logging.getLogger(__name__)

# Friendlier display names for the most common extractors. Anything else is
# derived from yt-dlp's IE_NAME, so new sites work without code changes.
_SITE_NAMES: dict[str, str] = {
    "youtube": "YouTube",
    "tiktok": "TikTok",
    "twitter": "X (Twitter)",
    "instagram": "Instagram",
    "facebook": "Facebook",
    "vimeo": "Vimeo",
    "dailymotion": "Dailymotion",
    "twitch": "Twitch",
    "reddit": "Reddit",
    "soundcloud": "SoundCloud",
    "bandcamp": "Bandcamp",
    "bilibili": "Bilibili",
    "generic": "Web page",
}


@lru_cache(maxsize=1)
def _specific_extractors() -> tuple[type[Any], ...]:
    return tuple(ie for ie in gen_extractor_classes() if ie.ie_key() != "Generic")


def _ie_name_for_key(key: str) -> str:
    """Map an extractor key (``YoutubeTab``) to its IE_NAME (``youtube:tab``)."""
    try:
        return str(get_info_extractor(key).IE_NAME)
    except Exception:
        return key


def supported_site_count() -> int:
    """Number of site-specific extractors (excludes the generic fallback)."""
    return len(_specific_extractors())


def site_display_name(extractor_name: str) -> str:
    base = extractor_name.split(":")[0].strip()
    return _SITE_NAMES.get(base.lower(), base[:1].upper() + base[1:] if base else "Unknown")


def detect_site(url: str) -> str | None:
    """Return a display name for the site handling ``url`` or ``None`` if only
    yt-dlp's generic extractor would try it. Works offline."""
    try:
        url = normalize_url(url)
    except Exception:
        return None
    for ie in _specific_extractors():
        try:
            if ie.suitable(url):
                return site_display_name(ie.IE_NAME)
        except Exception:  # a broken extractor regex must not break detection
            log.debug("suitable() failed for %s", ie, exc_info=True)
    return None


def warm_up() -> None:
    """Compile every extractor's URL regex (≈0.25 s) so the first
    :func:`detect_site` call is instant. Safe to run on a background thread."""
    detect_site("https://example.invalid/warm-up")


def _has_codec(fmt: Mapping[str, Any], key: str) -> bool:
    """``None`` codec means unknown, which we treat as present."""
    return fmt.get(key) != "none"


def _collect_heights(formats: Iterable[Mapping[str, Any]]) -> tuple[int, ...]:
    heights = {
        int(f["height"])
        for f in formats
        if isinstance(f.get("height"), (int, float)) and f["height"] > 0 and _has_codec(f, "vcodec")
    }
    return tuple(sorted(heights, reverse=True))


def _best_thumbnail(info: Mapping[str, Any]) -> str | None:
    if info.get("thumbnail"):
        return str(info["thumbnail"])
    thumbs = [t for t in info.get("thumbnails") or [] if t.get("url")]
    if not thumbs:
        return None
    thumbs.sort(key=lambda t: (t.get("preference") or 0, t.get("width") or 0))
    return str(thumbs[-1]["url"])


def parse_info(url: str, info: Mapping[str, Any]) -> MediaInfo:
    """Convert a (sanitized) yt-dlp info dict into :class:`MediaInfo`."""
    extractor = str(
        info.get("extractor")
        or (
            _ie_name_for_key(str(info["extractor_key"])) if info.get("extractor_key") else "generic"
        )
    )
    is_playlist = info.get("_type") in ("playlist", "multi_video")

    entries: tuple[PlaylistEntry, ...] = ()
    heights: tuple[int, ...] = ()
    has_video = has_audio = True
    subtitle_langs: tuple[str, ...] = ()

    if is_playlist:
        entries = tuple(
            PlaylistEntry(
                index=i,
                title=str(e.get("title") or e.get("id") or f"Item {i}"),
                url=e.get("url") or e.get("webpage_url"),
                duration=e.get("duration"),
            )
            for i, e in enumerate((e for e in info.get("entries") or [] if e), start=1)
        )
    else:
        formats = info.get("formats") or [info]
        heights = _collect_heights(formats)
        has_video = any(_has_codec(f, "vcodec") for f in formats)
        has_audio = any(_has_codec(f, "acodec") for f in formats)
        subtitle_langs = tuple(
            sorted(lang for lang in (info.get("subtitles") or {}) if lang != "live_chat")
        )

    if not is_playlist and not info.get("formats") and not info.get("url"):
        raise UnsupportedSiteError()

    return MediaInfo(
        url=url,
        title=str(info.get("title") or info.get("id") or "Untitled"),
        extractor=site_display_name(extractor),
        webpage_url=str(info.get("webpage_url") or url),
        media_id=info.get("id"),
        uploader=info.get("uploader") or info.get("channel") or info.get("uploader_id"),
        duration=info.get("duration"),
        thumbnail=_best_thumbnail(info),
        heights=heights,
        has_video=has_video,
        has_audio=has_audio,
        subtitle_languages=subtitle_langs,
        is_playlist=is_playlist,
        entries=entries,
    )


class MediaInspector:
    """Fetch metadata for a URL. Each call uses its own ``YoutubeDL`` instance,
    so one inspector can be shared across threads."""

    def __init__(self, extra_params: Mapping[str, Any] | None = None) -> None:
        self._extra_params = dict(extra_params or {})

    def _params(self, logger: YtdlLogger) -> dict[str, Any]:
        return {
            "quiet": True,
            "no_color": True,
            "noprogress": True,
            "skip_download": True,
            "noplaylist": True,  # a watch URL with &list= means the single video
            "extract_flat": "in_playlist",
            "logger": logger,
            **ytdlp_dependency_params(),
            **self._extra_params,
        }

    def inspect(self, raw_url: str) -> MediaInfo:
        url = normalize_url(raw_url)
        logger = YtdlLogger("inspect")
        try:
            with yt_dlp.YoutubeDL(self._params(logger)) as ydl:
                info = ydl.extract_info(url, download=False)
                if info is None:
                    raise UnsupportedSiteError()
                info = ydl.sanitize_info(info)
        except Exception as exc:
            err = translate_exception(exc)
            log.info("Inspection failed for %s: %s", url, err.detail)
            raise err from exc
        return parse_info(url, info)
