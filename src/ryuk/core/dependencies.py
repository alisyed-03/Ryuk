"""Locate external binaries (FFmpeg, ffprobe, Deno) that yt-dlp relies on.

Search order:

1. A ``bin`` directory shipped with the application (PyInstaller bundle or a
   source checkout).
2. Ryuk's per-user tools directory, where the Phase 4 dependency manager
   installs downloaded binaries.
3. The system ``PATH``.

Nothing here spawns processes with user input; version probing passes fixed
argument lists to :func:`subprocess.run` without a shell.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ryuk.config.paths import tools_dir

log = logging.getLogger(__name__)

_EXE_SUFFIX = ".exe" if sys.platform == "win32" else ""


@dataclass(frozen=True, slots=True)
class Dependency:
    name: str
    path: Path | None
    version: str | None = None

    @property
    def available(self) -> bool:
        return self.path is not None


@dataclass(frozen=True, slots=True)
class DependencyReport:
    ffmpeg: Dependency
    ffprobe: Dependency
    deno: Dependency

    @property
    def can_merge(self) -> bool:
        """FFmpeg is needed to merge separate video/audio streams and convert audio."""
        return self.ffmpeg.available

    @property
    def ffmpeg_location(self) -> str | None:
        """Directory to pass as yt-dlp's ``ffmpeg_location``."""
        return str(self.ffmpeg.path.parent) if self.ffmpeg.path else None


def bundled_bin_dirs() -> list[Path]:
    dirs: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass) / "bin")
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent / "bin")
    else:
        # src/ryuk/core/dependencies.py -> repository root /bin
        dirs.append(Path(__file__).resolve().parents[3] / "bin")
    return dirs


def find_binary(name: str, extra_dirs: list[Path] | None = None) -> Path | None:
    """Return the first matching executable for ``name`` or ``None``."""
    candidates = [*(extra_dirs or []), *bundled_bin_dirs(), tools_dir()]
    for directory in candidates:
        exe = directory / f"{name}{_EXE_SUFFIX}"
        if exe.is_file():
            return exe
    found = shutil.which(name)
    return Path(found) if found else None


def _probe_version(exe: Path, args: list[str]) -> str | None:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        out = subprocess.run(
            [str(exe), *args],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            creationflags=creationflags,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("Could not run %s: %s", exe, exc)
        return None
    first_line = (out.stdout or out.stderr).strip().splitlines()
    return first_line[0] if first_line else None


def start_error(exe: Path) -> str | None:
    """Run ``exe -version`` and return why it failed, or ``None`` if it ran."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        out = subprocess.run(
            [str(exe), "-version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30,
            check=False,
            creationflags=creationflags,
        )
    except subprocess.TimeoutExpired:
        return "it didn't respond within 30 seconds"
    except OSError as exc:
        return str(exc)
    if out.returncode != 0:
        lines = (out.stderr or out.stdout).strip().splitlines()
        tail = f": {lines[-1]}" if lines else ""
        return f"it exited with code {out.returncode}{tail}"
    return None


def _detect(name: str, version_args: list[str], probe: bool) -> Dependency:
    path = find_binary(name)
    version = _probe_version(path, version_args) if (path and probe) else None
    return Dependency(name=name, path=path, version=version)


@lru_cache(maxsize=1)
def detect_dependencies(probe_versions: bool = False) -> DependencyReport:
    report = DependencyReport(
        ffmpeg=_detect("ffmpeg", ["-version"], probe_versions),
        ffprobe=_detect("ffprobe", ["-version"], probe_versions),
        deno=_detect("deno", ["--version"], probe_versions),
    )
    log.info(
        "Dependencies: ffmpeg=%s ffprobe=%s deno=%s",
        report.ffmpeg.path,
        report.ffprobe.path,
        report.deno.path,
    )
    return report


def ytdlp_dependency_params(report: DependencyReport | None = None) -> dict[str, object]:
    """yt-dlp params that point it at the binaries we found."""
    report = report or detect_dependencies()
    params: dict[str, object] = {}
    if report.ffmpeg_location:
        params["ffmpeg_location"] = report.ffmpeg_location
    if report.deno.path:
        params["js_runtimes"] = {"deno": {"path": str(report.deno.path)}}
    return params
