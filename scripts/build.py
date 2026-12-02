"""Build a standalone Ryuk bundle with PyInstaller.

Usage:
    python scripts/build.py              # fetch FFmpeg+Deno, build dist/Ryuk, zip it
    python scripts/build.py --no-fetch   # use whatever is already in ./bin

Outputs dist/Ryuk/ (one-dir app) and dist/Ryuk-<version>-<platform>.zip.
On Windows, installer/ryuk.iss turns dist/Ryuk into an installer.
"""

from __future__ import annotations

import argparse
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


def platform_tag() -> str:
    system = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    machine = platform.machine().lower().replace("amd64", "x64").replace("x86_64", "x64")
    return f"{system}-{machine}"


def write_version_info() -> None:
    parts = [int(p) for p in __version__.split(".")[:3] if p.isdigit()]
    parts = [*parts, 0, 0, 0, 0][:4]
    (ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "build" / "version_info.txt").write_text(
        VERSION_INFO.format(t=tuple(parts), v=__version__), encoding="utf-8"
    )


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-fetch", action="store_true", help="don't download FFmpeg/Deno")
    parser.add_argument("--no-zip", action="store_true")
    args = parser.parse_args()

    if not args.no_fetch:
        try:
            run([sys.executable, "scripts/fetch_binaries.py"])
        except subprocess.CalledProcessError:
            if sys.platform != "darwin":
                raise
            # No official macOS FFmpeg build; fetch Deno only.
            run([sys.executable, "scripts/fetch_binaries.py", "--only", "deno"])
    write_version_info()
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "ryuk.spec"])

    dist = ROOT / "dist" / "Ryuk"
    if not args.no_zip:
        archive = ROOT / "dist" / f"Ryuk-{__version__}-{platform_tag()}"
        shutil.make_archive(str(archive), "zip", root_dir=dist.parent, base_dir=dist.name)
        print(f"Portable archive: {archive}.zip")
    print(f"App folder: {dist}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
