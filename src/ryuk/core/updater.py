"""Update yt-dlp without reinstalling Ryuk.

Site extractors break often, so users need fresh yt-dlp releases between
Ryuk releases. yt-dlp (and its ``yt-dlp-ejs`` companion) are pure-Python
wheels, so an update is: download the wheels from PyPI, verify PyPI's SHA-256,
extract them into a versioned *overlay* directory, and put that directory at
the front of ``sys.path`` on the next start. The bundled copy stays untouched
and is used again automatically if the overlay is missing or broken.

:func:`activate_overlay` must run before anything imports ``yt_dlp``.
"""

from __future__ import annotations

import importlib
import json
import logging
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from ryuk.bootstrap import POINTER as _POINTER
from ryuk.bootstrap import OverlayState, activate_overlay, overlay_root
from ryuk.core import net, pypi
from ryuk.core.archives import extract_zip
from ryuk.core.errors import RyukError

log = logging.getLogger(__name__)

__all__ = [
    "OverlayState",
    "UpdateCheck",
    "UpdateError",
    "YtDlpUpdater",
    "activate_overlay",
    "current_version",
]

PACKAGE = "yt-dlp"
COMPANIONS = ("yt-dlp-ejs",)  # pinned by yt-dlp's "default" extra
_TOP_LEVEL_DIRS = ("yt_dlp/", "yt_dlp_ejs/")


class UpdateError(RyukError):
    user_message = "Updating yt-dlp failed. Your current version keeps working."


def current_version() -> str | None:
    """Version of the yt-dlp actually imported in this process."""
    try:
        module = importlib.import_module("yt_dlp.version")
    except Exception:
        return None
    return str(getattr(module, "__version__", "")) or None


@dataclass(frozen=True, slots=True)
class UpdateCheck:
    current: str | None
    latest: str
    wheel: pypi.WheelFile

    @property
    def available(self) -> bool:
        return pypi.is_newer(self.latest, self.current)


class YtDlpUpdater:
    def __init__(self, root: Path | None = None, index_url: str = pypi.DEFAULT_INDEX) -> None:
        self.root = root or overlay_root()
        self.index_url = index_url

    def check(self, current: str | None = None) -> UpdateCheck:
        wheel = pypi.find_wheel(PACKAGE, index_url=self.index_url)
        return UpdateCheck(current=current or current_version(), latest=wheel.version, wheel=wheel)

    def install(
        self,
        check: UpdateCheck | None = None,
        progress: net.DownloadProgressFn | None = None,
        cancel: threading.Event | None = None,
    ) -> str:
        """Install the latest yt-dlp into a new overlay. Returns the installed version."""
        check = check or self.check()
        wheels = [check.wheel]
        for companion in COMPANIONS:
            pinned = pypi.pinned_requirement(check.wheel.requires_dist, companion)
            if pinned:
                wheels.append(pypi.find_wheel(companion, pinned, index_url=self.index_url))

        version = check.latest
        staging = self.root / f".staging-{version}-{int(time.time())}"
        final = self.root / version
        try:
            for wheel in wheels:
                log.info("Downloading %s", wheel.filename)
                archive = net.download(
                    wheel.url,
                    staging,
                    sha256=wheel.sha256,
                    progress=progress,
                    cancel=cancel,
                    max_bytes=max(wheel.size * 2, 64 * 1024 * 1024),
                )
                extract_zip(archive, staging, _wheel_filter)
                archive.unlink(missing_ok=True)
            if not (staging / "yt_dlp" / "__init__.py").is_file():
                raise UpdateError(detail="Downloaded wheel did not contain the yt_dlp package")
            if final.exists():
                shutil.rmtree(final)
            staging.rename(final)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        pointer = self.root / _POINTER
        tmp = pointer.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"version": version, "installed_at": time.time()}), encoding="utf-8"
        )
        tmp.replace(pointer)
        self._prune(keep=version)
        log.info("Installed yt-dlp %s overlay at %s", version, final)
        return version

    def remove_overlay(self) -> None:
        """Go back to the bundled yt-dlp (takes effect after restart)."""
        (self.root / _POINTER).unlink(missing_ok=True)

    def _prune(self, keep: str) -> None:
        if not self.root.is_dir():
            return
        for child in self.root.iterdir():
            if child.is_dir() and child.name != keep:
                shutil.rmtree(child, ignore_errors=True)


def _wheel_filter(name: str) -> str | None:
    """Keep only the importable packages (and their dist-info for metadata)."""
    if name.startswith(_TOP_LEVEL_DIRS) or ".dist-info/" in name:
        return name
    return None
