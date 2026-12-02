"""Per-user filesystem locations, resolved via :mod:`platformdirs`.

No machine-specific paths are hardcoded; the ``RYUK_HOME`` environment
variable overrides everything (used by tests and portable installs).
"""

from __future__ import annotations

import os
from pathlib import Path

import platformdirs

from ryuk import __app_name__

_APP_DIR_NAME = __app_name__


def _override() -> Path | None:
    home = os.environ.get("RYUK_HOME")
    return Path(home).expanduser() if home else None


def _ensure(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_dir() -> Path:
    base = _override()
    if base:
        return _ensure(base / "config")
    return _ensure(Path(platformdirs.user_config_dir(_APP_DIR_NAME, appauthor=False)))


def data_dir() -> Path:
    base = _override()
    if base:
        return _ensure(base / "data")
    return _ensure(Path(platformdirs.user_data_dir(_APP_DIR_NAME, appauthor=False)))


def log_dir() -> Path:
    base = _override()
    if base:
        return _ensure(base / "logs")
    return _ensure(Path(platformdirs.user_log_dir(_APP_DIR_NAME, appauthor=False)))


def cache_dir() -> Path:
    base = _override()
    if base:
        return _ensure(base / "cache")
    return _ensure(Path(platformdirs.user_cache_dir(_APP_DIR_NAME, appauthor=False)))


def tools_dir() -> Path:
    """Where downloaded helper binaries (FFmpeg, Deno) are installed."""
    return data_dir() / "bin"


def default_download_dir() -> Path:
    try:
        downloads = Path(platformdirs.user_downloads_dir())
    except Exception:  # platformdirs can fail on unusual Linux setups
        downloads = Path.home() / "Downloads"
    return downloads / _APP_DIR_NAME
