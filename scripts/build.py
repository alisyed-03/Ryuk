"""Build Ryuk for the current OS/CPU with PyInstaller, plus its installer.

Usage:
    python scripts/build.py                 # fetch FFmpeg+Deno, build, package
    python scripts/build.py --no-fetch      # use whatever is already in ./bin
    python scripts/build.py --no-installer  # app folder (+ portable archive) only

Outputs in dist/ (<v> = version, <arch> = x64 | arm64):

    Windows  Ryuk/Ryuk.exe            Ryuk-<v>-windows-<arch>-setup.exe (Inno Setup)
                                      Ryuk-<v>-windows-<arch>-portable.zip
    macOS    Ryuk.app                 Ryuk-<v>-macos-<arch>.dmg
    Linux    Ryuk/Ryuk                ryuk_<v>_<amd64|arm64>.deb
                                      Ryuk-<v>-linux-<arch>.AppImage (portable)

Installers are built with the platform's own tools: Inno Setup (``iscc``),
``hdiutil`` and ``dpkg-deb``/``appimagetool``. ``appimagetool`` is taken from
the PATH or the APPIMAGETOOL environment variable; without it the AppImage is
skipped with a warning (``--require-all`` turns that into an error).
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ryuk import __version__  # noqa: E402

VERSION_INFO = """# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Ryuk contributors'),
      StringStruct('FileDescription', 'Ryuk media downloader'),
      StringStruct('FileVersion', '{v}'),
      StringStruct('InternalName', 'Ryuk'),
      StringStruct('LegalCopyright', 'MIT License'),
      StringStruct('OriginalFilename', 'Ryuk.exe'),
      StringStruct('ProductName', 'Ryuk'),
      StringStruct('ProductVersion', '{v}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def arch() -> str:
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64"):
        return "arm64"
    if machine in ("amd64", "x86_64", "x64"):
        return "x64"
    return machine


def platform_tag() -> str:
    system = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    return f"{system}-{arch()}"


def write_version_info() -> None:
    parts = [int(p) for p in __version__.split(".")[:3] if p.isdigit()]
    parts = [*parts, 0, 0, 0, 0][:4]
    (ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "build" / "version_info.txt").write_text(
        VERSION_INFO.format(t=tuple(parts), v=__version__), encoding="utf-8"
    )


def run(cmd: list[str], **kwargs: object) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=kwargs.pop("cwd", ROOT), **kwargs)  # type: ignore[arg-type]


DIST = ROOT / "dist"
BASENAME = f"Ryuk-{__version__}-{platform_tag()}"


# ------------------------------------------------------------------ Windows
def find_iscc() -> str | None:
    found = shutil.which("iscc")
    if found:
        return found
    for env in ("ProgramFiles(x86)", "ProgramFiles"):
        candidate = Path(os.environ.get(env, "")) / "Inno Setup 6" / "ISCC.exe"
        if candidate.is_file():
            return str(candidate)
    return None


def package_windows(require_all: bool) -> list[Path]:
    outputs = [make_zip()]
    iscc = find_iscc()
    if iscc is None:
        return outputs + missing_tool("Inno Setup (iscc)", require_all)
    run(
        [
            iscc,
            f"/DAppVersion={__version__}",
            f"/DAppArch={arch()}",
            f"/DOutputName={BASENAME}-setup",
            str(ROOT / "installer" / "ryuk.iss"),
        ]
    )
    return [*outputs, DIST / f"{BASENAME}-setup.exe"]


def make_zip() -> Path:
    # Not Path.with_suffix: the version's dots would be taken for a suffix.
    archive = shutil.make_archive(
        str(DIST / f"{BASENAME}-portable"), "zip", root_dir=DIST, base_dir="Ryuk"
    )
    return Path(archive)


# -------------------------------------------------------------------- macOS
def package_macos(require_all: bool) -> list[Path]:
    app = DIST / "Ryuk.app"
    if shutil.which("codesign"):
        # Ad-hoc signature over the whole bundle (required on Apple Silicon).
        # A Developer ID signature + notarization would replace this.
        run(["codesign", "--force", "--deep", "--sign", "-", str(app)])
    if not shutil.which("hdiutil"):
        return missing_tool("hdiutil", require_all)
    stage = ROOT / "build" / "dmg"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    run(["ditto", str(app), str(stage / "Ryuk.app")])
    (stage / "Applications").symlink_to("/Applications")
    dmg = DIST / f"{BASENAME}.dmg"
    dmg.unlink(missing_ok=True)
    run(
        [
            "hdiutil",
            "create",
            "-volname",
            f"Ryuk {__version__}",
            "-srcfolder",
            str(stage),
            "-ov",
            "-format",
            "UDZO",
            str(dmg),
        ]
    )
    return [dmg]


# -------------------------------------------------------------------- Linux
LINUX_DIR = ROOT / "packaging" / "linux"
DEB_ARCH = {"x64": "amd64", "arm64": "arm64"}
APPIMAGE_ARCH = {"x64": "x86_64", "arm64": "aarch64"}
# glibc required by the PySide6 wheels (manylinux_2_34 x86_64, manylinux_2_39 aarch64).
MIN_GLIBC = {"x64": "2.34", "arm64": "2.39"}
# Shared libraries the bundled Qt needs from the system (xcb platform plugin, GL, fonts).
DEB_DEPENDS = (
    "libegl1, libgl1, libfontconfig1, libfreetype6, libdbus-1-3, "
    "libxkbcommon0, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-keysyms1, "
    "libxcb-shape0, libxcb-xinerama0, libxcb-randr0, libxcb-render-util0, libxcb-image0, "
    "libglib2.0-0 | libglib2.0-0t64"
)


def _install_tree(app_dir: Path, root: Path, lib_path: str) -> None:
    """Lay out app files, launcher, desktop entry and icon under ``root``."""
    target = root / lib_path.lstrip("/")
    shutil.copytree(app_dir, target, symlinks=True)
    apps = root / "usr" / "share" / "applications"
    icons = root / "usr" / "share" / "icons" / "hicolor" / "512x512" / "apps"
    apps.mkdir(parents=True)
    icons.mkdir(parents=True)
    shutil.copy2(LINUX_DIR / "ryuk.desktop", apps / "ryuk.desktop")
    shutil.copy2(ROOT / "src" / "ryuk" / "assets" / "ryuk.png", icons / "ryuk.png")


def make_deb(require_all: bool) -> list[Path]:
    if not shutil.which("dpkg-deb"):
        return missing_tool("dpkg-deb", require_all)
    deb_arch = DEB_ARCH.get(arch(), arch())
    root = ROOT / "build" / "deb"
    shutil.rmtree(root, ignore_errors=True)
    _install_tree(DIST / "Ryuk", root, "/opt/ryuk")
    bindir = root / "usr" / "bin"
    bindir.mkdir(parents=True)
    (bindir / "ryuk").symlink_to("/opt/ryuk/Ryuk")
    size_kb = sum(p.lstat().st_size for p in root.rglob("*") if not p.is_dir()) // 1024
    depends = f"libc6 (>= {MIN_GLIBC.get(arch(), '2.34')}), {DEB_DEPENDS}"
    debian = root / "DEBIAN"
    debian.mkdir()
    (debian / "control").write_text(
        f"""Package: ryuk
Version: {__version__}
Architecture: {deb_arch}
Maintainer: Ryuk contributors <https://github.com/alisyed-03/Ryuk>
Installed-Size: {size_kb}
Depends: {depends}
Section: video
Priority: optional
Homepage: https://github.com/alisyed-03/Ryuk
Description: Desktop media downloader powered by yt-dlp
 Ryuk downloads video and audio from the 1,700+ sites supported by yt-dlp,
 with a queue, history, playlists, subtitles and a local GIF maker. FFmpeg
 and Deno are bundled.
""",
        encoding="utf-8",
    )
    for path in root.rglob("*"):  # dpkg wants sane permissions
        if path.is_dir() and not path.is_symlink():
            path.chmod(0o755)
    deb = DIST / f"ryuk_{__version__}_{deb_arch}.deb"
    run(["dpkg-deb", "--build", "--root-owner-group", str(root), str(deb)])
    return [deb]


def make_appimage(require_all: bool) -> list[Path]:
    tool = os.environ.get("APPIMAGETOOL") or shutil.which("appimagetool")
    if not tool:
        return missing_tool("appimagetool", require_all)
    appdir = ROOT / "build" / "Ryuk.AppDir"
    shutil.rmtree(appdir, ignore_errors=True)
    _install_tree(DIST / "Ryuk", appdir, "/usr/lib/ryuk")
    apprun = appdir / "AppRun"
    apprun.write_text(
        '#!/bin/sh\nHERE="$(dirname "$(readlink -f "$0")")"\nexec "$HERE/usr/lib/ryuk/Ryuk" "$@"\n',
        encoding="utf-8",
    )
    apprun.chmod(0o755)
    shutil.copy2(LINUX_DIR / "ryuk.desktop", appdir / "ryuk.desktop")
    shutil.copy2(ROOT / "src" / "ryuk" / "assets" / "ryuk.png", appdir / "ryuk.png")
    out = DIST / f"{BASENAME}.AppImage"
    env = {**os.environ, "ARCH": APPIMAGE_ARCH.get(arch(), arch()), "APPIMAGE_EXTRACT_AND_RUN": "1"}
    run([tool, "--no-appstream", str(appdir), str(out)], env=env)
    return [out]


def package_linux(require_all: bool) -> list[Path]:
    return [*make_deb(require_all), *make_appimage(require_all)]


def missing_tool(name: str, require_all: bool) -> list[Path]:
    message = f"{name} not found; skipping that package."
    if require_all:
        raise SystemExit(f"error: {message}")
    print(f"warning: {message}", file=sys.stderr)
    return []


# --------------------------------------------------------------------- main
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-fetch", action="store_true", help="don't download FFmpeg/Deno")
    parser.add_argument("--no-installer", action="store_true", help="skip installers/archives")
    parser.add_argument(
        "--require-all", action="store_true", help="fail if an installer tool is missing (CI)"
    )
    args = parser.parse_args()

    if not args.no_fetch:
        shutil.rmtree(ROOT / "bin", ignore_errors=True)  # never bundle another platform's tools
        run([sys.executable, "scripts/fetch_binaries.py"])
    write_version_info()
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "ryuk.spec"])
    print(f"App: {DIST / ('Ryuk.app' if sys.platform == 'darwin' else 'Ryuk')}")
    if args.no_installer:
        return 0

    if sys.platform == "win32":
        outputs = package_windows(args.require_all)
    elif sys.platform == "darwin":
        outputs = package_macos(args.require_all)
    else:
        outputs = package_linux(args.require_all)
    for path in outputs:
        print(f"Package: {path} ({path.stat().st_size / 1_048_576:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
