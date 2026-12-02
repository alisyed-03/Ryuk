"""Persistent user settings stored as JSON in the per-user config directory.

Unknown keys are ignored and invalid values fall back to defaults, so a
corrupted or older/newer settings file never prevents the app from starting.
Writes are atomic (temp file + ``os.replace``).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
import threading
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any

from ryuk.config.paths import config_dir, default_download_dir
from ryuk.core.models import AudioCodec, MediaKind, VideoContainer
from ryuk.core.options import COOKIE_BROWSERS, EngineOptions
from ryuk.core.validation import validate_proxy

log = logging.getLogger(__name__)

SETTINGS_FILENAME = "settings.json"


@dataclass(frozen=True, slots=True)
class Settings:
    download_dir: str = ""
    media_kind: str = MediaKind.VIDEO.value
    video_container: str = VideoContainer.MP4.value
    audio_codec: str = AudioCodec.MP3.value
    quality_height: int = 0  # 0 = best available
    audio_bitrate_kbps: int = 192
    theme: str = "dark"
    max_concurrent_downloads: int = 3
    clipboard_monitoring: bool = True
    window_geometry: str = ""
    make_gif: bool = False
    subtitle_language: str = ""  # "" = no subtitles
    embed_subtitles: bool = True
    rate_limit_kbps: int = 0
    proxy: str = ""
    cookies_from_browser: str = ""
    embed_metadata: bool = True
    embed_thumbnail: bool = False
    check_updates_on_start: bool = True

    def resolved_download_dir(self) -> Path:
        return Path(self.download_dir).expanduser() if self.download_dir else default_download_dir()


_ENUM_FIELDS: dict[str, type[Any]] = {
    "media_kind": MediaKind,
    "video_container": VideoContainer,
    "audio_codec": AudioCodec,
}
_THEMES = frozenset({"dark", "light"})


def _coerce(raw: dict[str, Any]) -> Settings:
    defaults = Settings()
    values: dict[str, Any] = {}
    for f in fields(Settings):
        if f.name not in raw:
            continue
        value = raw[f.name]
        default = getattr(defaults, f.name)
        # bool is a subclass of int; keep the types strict.
        if type(value) is not type(default):
            log.warning("Ignoring setting %s=%r (wrong type)", f.name, value)
            continue
        if f.name in _ENUM_FIELDS:
            try:
                _ENUM_FIELDS[f.name](value)
            except ValueError:
                log.warning("Ignoring setting %s=%r (unknown value)", f.name, value)
                continue
        values[f.name] = value

    settings = replace(defaults, **values)
    if settings.theme not in _THEMES:
        settings = replace(settings, theme=defaults.theme)
    if not 1 <= settings.max_concurrent_downloads <= 10:
        settings = replace(settings, max_concurrent_downloads=defaults.max_concurrent_downloads)
    if not 32 <= settings.audio_bitrate_kbps <= 320:
        settings = replace(settings, audio_bitrate_kbps=defaults.audio_bitrate_kbps)
    if settings.quality_height < 0:
        settings = replace(settings, quality_height=0)
    if settings.rate_limit_kbps < 0:
        settings = replace(settings, rate_limit_kbps=0)
    if settings.cookies_from_browser and settings.cookies_from_browser not in COOKIE_BROWSERS:
        settings = replace(settings, cookies_from_browser="")
    try:
        validate_proxy(settings.proxy)
    except ValueError:
        settings = replace(settings, proxy="")
    return settings


def engine_options(settings: Settings) -> EngineOptions:
    """Map persisted settings onto the download engine's options."""
    return EngineOptions(
        rate_limit_kbps=settings.rate_limit_kbps,
        proxy=settings.proxy,
        cookies_from_browser=settings.cookies_from_browser,
        embed_metadata=settings.embed_metadata,
        embed_thumbnail=settings.embed_thumbnail,
    )


class SettingsStore:
    """Thread-safe load/save of :class:`Settings`."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (config_dir() / SETTINGS_FILENAME)
        self._lock = threading.Lock()
        self._settings = self._load()

    @property
    def path(self) -> Path:
        return self._path

    @property
    def settings(self) -> Settings:
        return self._settings

    def _load(self) -> Settings:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return Settings()
        except (OSError, ValueError) as exc:
            log.warning("Could not read settings from %s: %s; using defaults", self._path, exc)
            return Settings()
        if not isinstance(raw, dict):
            return Settings()
        return _coerce(raw)

    def update(self, **changes: Any) -> Settings:
        """Apply ``changes``, persist them, and return the new settings."""
        with self._lock:
            self._settings = _coerce({**asdict(self._settings), **changes})
            self._save(self._settings)
            return self._settings

    def _save(self, settings: Settings) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(settings), indent=2, sort_keys=True)
        fd, tmp = tempfile.mkstemp(dir=self._path.parent, prefix=".settings-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp, self._path)
        except OSError:
            log.exception("Failed to save settings to %s", self._path)
            with contextlib.suppress(OSError):
                os.unlink(tmp)
