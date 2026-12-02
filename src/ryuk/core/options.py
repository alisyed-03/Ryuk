"""Engine-wide download options (the "Advanced" settings).

Kept separate from :class:`DownloadRequest` because these apply to every job
and change rarely. The GUI maps persisted settings onto :class:`EngineOptions`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from yt_dlp.cookies import SUPPORTED_BROWSERS

from ryuk.core.validation import validate_proxy

COOKIE_BROWSERS: tuple[str, ...] = tuple(sorted(SUPPORTED_BROWSERS))


@dataclass(frozen=True, slots=True)
class EngineOptions:
    rate_limit_kbps: int = 0  # 0 = unlimited
    proxy: str = ""
    cookies_from_browser: str = ""  # "" = don't use browser cookies
    embed_metadata: bool = True
    embed_thumbnail: bool = False

    def __post_init__(self) -> None:
        if self.rate_limit_kbps < 0:
            raise ValueError("rate_limit_kbps must be >= 0")
        if self.cookies_from_browser and self.cookies_from_browser not in COOKIE_BROWSERS:
            raise ValueError(f"Unsupported browser: {self.cookies_from_browser}")
        validate_proxy(self.proxy)

    def ytdlp_params(self) -> dict[str, Any]:
        """Network/auth params. Post-processors are added via :meth:`postprocessors`."""
        params: dict[str, Any] = {}
        if self.rate_limit_kbps:
            params["ratelimit"] = self.rate_limit_kbps * 1024
        if self.proxy:
            params["proxy"] = validate_proxy(self.proxy)
        if self.cookies_from_browser:
            # (browser, profile, keyring, container); cookies are read on demand, never stored.
            params["cookiesfrombrowser"] = (self.cookies_from_browser, None, None, None)
        if self.embed_thumbnail:
            params["writethumbnail"] = True
        return params

    def postprocessors(self, can_merge: bool, audio_original: bool = False) -> list[dict[str, Any]]:
        if not can_merge:
            return []
        pps: list[dict[str, Any]] = []
        if self.embed_metadata:
            pps.append({"key": "FFmpegMetadata", "add_metadata": True, "add_chapters": True})
        if self.embed_thumbnail and not audio_original:
            pps.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})
        return pps
