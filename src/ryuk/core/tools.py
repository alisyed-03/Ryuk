"""Download and install helper binaries (FFmpeg/ffprobe, Deno) per user.

Binaries go to :func:`ryuk.config.paths.tools_dir`, which
:mod:`ryuk.core.dependencies` searches before the system PATH. Every
download is verified with SHA-256 before anything is extracted:

* **Deno** — the official ``deno`` wheels on PyPI (MIT), verified with PyPI's
  published digest.
* **FFmpeg on Windows/Linux** (x64 and ARM64) — the FFmpeg-Builds project's
  LGPL builds on GitHub, verified against the release's ``checksums.sha256``.
  The newest stable ``nX.Y`` series listed there is chosen, so a series being
  retired upstream doesn't break installs. LGPL builds include everything Ryuk
  uses (merging, MP3/Opus/AAC/FLAC encoding, GIF).
* **FFmpeg on macOS** (Apple Silicon and Intel) — Martin Riedl's signed static
  release builds (separate ``ffmpeg.zip`` and ``ffprobe.zip``), verified
  against the ``.sha256`` file published next to each download.
"""

from __future__ import annotations

import logging
import platform
import re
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
FFMPEG_RELEASE = "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/latest"
FFMPEG_MACOS = "https://ffmpeg.martin-riedl.de/redirect/latest"
FFMPEG_BINARIES = ("ffmpeg", "ffprobe")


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


def _arch_is_arm() -> bool:
    return _arch() == "arm64"


def ffmpeg_platform() -> str:
    """Identify this OS/CPU for FFmpeg downloads, e.g. ``winarm64`` or ``macos-arm64``.

    Raises :class:`UnsupportedPlatformError` where no verified build is known.
    """
    if sys.platform == "win32":
        return f"win{_arch()}"
    if sys.platform.startswith("linux"):
        return f"linux{_arch()}"
    if sys.platform == "darwin":
        return "macos-arm64" if _arch_is_arm() else "macos-amd64"
    raise UnsupportedPlatformError(
        "Automatic FFmpeg installation isn't available on this system. Install FFmpeg "
        "with your package manager and restart Ryuk."
    )


def ffmpeg_supported() -> bool:
    try:
        ffmpeg_platform()
    except UnsupportedPlatformError:
        return False
    return True


def parse_checksums(text: str) -> dict[str, str]:
    """Parse ``sha256sum`` output (``<hex>  <name>`` or ``<hex> *<name>``)."""
    sums: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) == 2 and len(parts[0]) == 64:
            sums[parts[1].lstrip("*").strip()] = parts[0].lower()
    return sums


def select_release_asset(sums: dict[str, str], plat: str) -> tuple[str, str]:
    """Pick the newest stable LGPL static build for ``plat`` from a checksum list.

    Returns ``(asset_name, version)``; e.g. ``ffmpeg-n9.1-latest-win64-lgpl-9.1.zip``.
    """
    ext = r"zip" if plat.startswith("win") else r"tar\.xz"
    pattern = re.compile(rf"^ffmpeg-n(\d+(?:\.\d+)*)-latest-{re.escape(plat)}-lgpl-\1\.{ext}$")
    candidates = [(m.group(1), name) for name in sums if (m := pattern.match(name))]
    if not candidates:
        raise ToolInstallError(detail=f"No LGPL FFmpeg build for {plat} in the release")
    version, asset = max(candidates, key=lambda c: pypi.version_key(c[0]))
    return asset, version


def _release_packages(release_url: str, plat: str) -> list[ToolPackage]:
    sums = parse_checksums(net.get_text(f"{release_url}/checksums.sha256"))
    asset, version = select_release_asset(sums, plat)
    return [
        ToolPackage(
            name="ffmpeg",
            version=version,
            url=f"{release_url}/{asset}",
            sha256=sums[asset],
            binaries=FFMPEG_BINARIES,
        )
    ]


_SHA_RE = re.compile(r"\b[0-9a-fA-F]{64}\b")
_MACOS_VERSION_RE = re.compile(r"/\d+_([0-9][\w.]*)/[^/]+$")


def _macos_packages(base_url: str, plat: str) -> list[ToolPackage]:
    arch = plat.split("-", 1)[1]
    packages = []
    for binary in FFMPEG_BINARIES:
        # Resolve "latest" once so the archive and its checksum belong to the same build.
        url = net.resolve_url(f"{base_url}/macos/{arch}/release/{binary}.zip")
        match = _SHA_RE.search(net.get_text(f"{url}.sha256"))
        if not match:
            raise ToolInstallError(detail=f"No checksum published for {url}")
        version = _MACOS_VERSION_RE.search(url)
        packages.append(
            ToolPackage(
                name=binary,
                version=version.group(1) if version else "latest",
                url=url,
                sha256=match.group(0).lower(),
                binaries=(binary,),
            )
        )
    return packages


def ffmpeg_packages(
    release_url: str = FFMPEG_RELEASE, macos_url: str = FFMPEG_MACOS
) -> list[ToolPackage]:
    """The verified download(s) that provide ``ffmpeg`` and ``ffprobe`` here."""
    plat = ffmpeg_platform()
    if plat.startswith("macos-"):
        return _macos_packages(macos_url, plat)
    return _release_packages(release_url, plat)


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


def tool_packages(name: str) -> list[ToolPackage]:
    if name == "deno":
        return [deno_package()]
    if name == "ffmpeg":
        return ffmpeg_packages()
    raise ValueError(f"Unknown tool: {name}")


def install_tool(
    name: str,
    progress: net.DownloadProgressFn | None = None,
    cancel: threading.Event | None = None,
    dest: Path | None = None,
) -> list[Path]:
    installed: list[Path] = []
    for package in tool_packages(name):
        installed += install_package(package, dest=dest, progress=progress, cancel=cancel)
    return installed
