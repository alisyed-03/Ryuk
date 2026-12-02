"""Startup steps that must run before anything imports ``yt_dlp``.

This module deliberately imports nothing from :mod:`ryuk.core` (which imports
yt-dlp) — only the standard library and :mod:`ryuk.config.paths`.
"""

from __future__ import annotations

import importlib
import json
import logging
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from ryuk.config.paths import data_dir
from ryuk.versioning import is_newer

log = logging.getLogger(__name__)

PACKAGE = "yt-dlp"
POINTER = "active.json"


def overlay_root() -> Path:
    return data_dir() / "ytdlp-overlay"


@dataclass(frozen=True, slots=True)
class OverlayState:
    active_version: str | None
    path: Path | None
    bundled_version: str | None


def read_pointer(root: Path) -> dict[str, str] | None:
    try:
        data = json.loads((root / POINTER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _bundled_version() -> str | None:
    try:
        return metadata.version(PACKAGE)
    except metadata.PackageNotFoundError:
        return None


def activate_overlay(root: Path | None = None) -> OverlayState:
    """Prepend the installed yt-dlp update (if valid and newer) to ``sys.path``."""
    root = root or overlay_root()
    bundled = _bundled_version()
    pointer = read_pointer(root)
    if not pointer:
        return OverlayState(None, None, bundled)
    version = str(pointer.get("version", ""))
    path = root / version
    if not version or not (path / "yt_dlp" / "__init__.py").is_file():
        log.warning("Ignoring incomplete yt-dlp overlay %s", path)
        return OverlayState(None, None, bundled)
    if bundled and not is_newer(version, bundled):
        log.info(
            "Bundled yt-dlp %s is not older than overlay %s; ignoring overlay", bundled, version
        )
        return OverlayState(None, None, bundled)
    if "yt_dlp" in sys.modules:
        log.warning("yt_dlp was imported before the overlay; %s applies after restart", version)
        return OverlayState(None, None, bundled)
    sys.path.insert(0, str(path))
    try:
        importlib.import_module("yt_dlp")
    except Exception:
        log.exception("yt-dlp overlay %s failed to import; using the bundled copy", version)
        sys.path.remove(str(path))
        for name in [m for m in sys.modules if m.split(".")[0] in ("yt_dlp", "yt_dlp_ejs")]:
            del sys.modules[name]
        (root / POINTER).unlink(missing_ok=True)
        return OverlayState(None, None, bundled)
    log.info("Using updated yt-dlp %s from %s", version, path)
    return OverlayState(version, path, bundled)
