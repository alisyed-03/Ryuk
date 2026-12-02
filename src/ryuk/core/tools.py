"""Download and install helper binaries (FFmpeg/ffprobe, Deno) per user.

Binaries go to :func:`ryuk.config.paths.tools_dir`, which
:mod:`ryuk.core.dependencies` searches before the system PATH. Every
download is verified with SHA-256 before anything is extracted:

* **Deno** — the official ``deno`` wheels on PyPI (MIT), verified with PyPI's
  published digest.
* **FFmpeg** — BtbN's LGPL builds on GitHub (Windows/Linux x64 & arm64),
  verified against the release's ``checksums.sha256``. LGPL builds include
  everything Ryuk uses (merging, MP3/Opus/AAC/FLAC encoding, GIF). On macOS
  users are pointed to Homebrew; Ryuk then finds FFmpeg on the PATH.
"""

from __future__ import annotations

import logging
import platform
import shutil
import sys
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ryuk.config.paths import tools_dir
from ryuk.core import net, pypi
from ryuk.core.archives import extract
from ryuk.core.dependencies import detect_dependencies
from ryuk.core.errors import RyukError

log = logging.getLogger(__name__)

EXE = ".exe" if sys.platform == "win32" else ""
FFMPEG_RELEASE = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest"
FFMPEG_SERIES = "n7.1"


class ToolInstallError(RyukError):
    user_message = "The component couldn't be installed."


class UnsupportedPlatformError(ToolInstallError):
    user_message = "Automatic installation isn't available on this system."


@dataclass(frozen=True, slots=True)
class ToolPackage:
    """A verified download containing one or more executables."""

    name: str
    version: str
    url: str
    sha256: str
    binaries: tuple[str, ...]  # executable names to extract, e.g. ("ffmpeg", "ffprobe")
    size: int = 0


def _arch() -> str:
    machine = platform.machine().lower()
    return "arm64" if machine in ("arm64", "aarch64") else "64"


def deno_package(index_url: str = pypi.DEFAULT_INDEX) -> ToolPackage:
    wheel = pypi.find_wheel("deno", binary=True, index_url=index_url)
    return ToolPackage(
        name="deno",
        version=wheel.version,
        url=wheel.url,
        sha256=wheel.sha256,
        binaries=("deno",),
        size=wheel.size,
    )


def ffmpeg_asset_name() -> str:
    if sys.platform == "win32":
        os_name, ext = "win", "zip"
    elif sys.platform.startswith("linux"):
        os_name, ext = "linux", "tar.xz"
    else:
        raise UnsupportedPlatformError(
            "Automatic FFmpeg installation isn't available on macOS. Install it with "
            "Homebrew (brew install ffmpeg) and restart Ryuk."
        )
    major = FFMPEG_SERIES.lstrip("n")
    return f"ffmpeg-{FFMPEG_SERIES}-latest-{os_name}{_arch()}-lgpl-{major}.{ext}"


def parse_checksums(text: str) -> dict[str, str]:
    """Parse ``sha256sum`` output (``<hex>  <name>`` or ``<hex> *<name>``)."""
    sums: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) == 2 and len(parts[0]) == 64:
            sums[parts[1].lstrip("*").strip()] = parts[0].lower()
    return sums


def ffmpeg_package(release_url: str = FFMPEG_RELEASE) -> ToolPackage:
    asset = ffmpeg_asset_name()
    sums = parse_checksums(net.get_text(f"{release_url}/checksums.sha256"))
    sha = sums.get(asset)
    if not sha:
        raise ToolInstallError(detail=f"No checksum published for {asset}")
    return ToolPackage(
        name="ffmpeg",
        version=FFMPEG_SERIES,
        url=f"{release_url}/{asset}",
        sha256=sha,
        binaries=("ffmpeg", "ffprobe"),
    )


def _binary_filter(binaries: tuple[str, ...]) -> Callable[[str], str | None]:
    wanted = {f"{b}{EXE}" for b in binaries}

    def keep(member: str) -> str | None:
        name = PurePosixPath(member.replace("\\", "/")).name
        return name if name in wanted else None  # flatten into the tools dir

    return keep


def install_package(
    package: ToolPackage,
    dest: Path | None = None,
    progress: net.DownloadProgressFn | None = None,
    cancel: threading.Event | None = None,
) -> list[Path]:
    """Download, verify and install ``package``; returns installed executables."""
    dest = dest or tools_dir()
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest, prefix=".install-") as tmp:
        tmp_dir = Path(tmp)
        archive = net.download(
            package.url,
            tmp_dir,
            sha256=package.sha256,
            progress=progress,
            cancel=cancel,
            max_bytes=max(package.size * 2, 400 * 1024 * 1024),
        )
        suffix = ".zip" if package.url.endswith((".zip", ".whl")) else ".tar.xz"
        archive = archive.rename(archive.with_suffix(suffix))
        staged = extract(archive, tmp_dir / "out", _binary_filter(package.binaries))
        found = {p.name for p in staged}
        missing = [b for b in package.binaries if f"{b}{EXE}" not in found]
        if missing:
            raise ToolInstallError(detail=f"{package.url} did not contain {', '.join(missing)}")
        installed: list[Path] = []
        for path in staged:
            target = dest / path.name
            # Replace atomically where possible; a running binary on Windows
            # can't be overwritten, so move it aside first.
            if target.exists():
                old = target.with_name(target.name + ".old")
                old.unlink(missing_ok=True)
                target.replace(old)
            shutil.move(str(path), target)
            target.chmod(target.stat().st_mode | 0o755)
            installed.append(target)
    for leftover in dest.glob("*.old"):
        leftover.unlink(missing_ok=True)
    detect_dependencies.cache_clear()
    log.info("Installed %s %s: %s", package.name, package.version, installed)
    return installed


def install_tool(
    name: str,
    progress: net.DownloadProgressFn | None = None,
    cancel: threading.Event | None = None,
) -> list[Path]:
    if name == "deno":
        package = deno_package()
    elif name == "ffmpeg":
        package = ffmpeg_package()
    else:
        raise ValueError(f"Unknown tool: {name}")
    return install_package(package, progress=progress, cancel=cancel)
