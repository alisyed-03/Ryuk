"""Download FFmpeg/ffprobe and Deno into ./bin for bundling into a release.

Usage: python scripts/fetch_binaries.py [--only ffmpeg|deno]

Uses the same verified download code as the in-app installer
(:mod:`ryuk.core.tools`), so every binary is SHA-256 checked.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ryuk.core import tools  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=["ffmpeg", "deno"], action="append")
    parser.add_argument("--dest", type=Path, default=ROOT / "bin")
    args = parser.parse_args()
    wanted = args.only or ["ffmpeg", "deno"]

    last = [-1]

    def progress(done: int, total: int | None) -> None:
        if total and (pct := int(done / total * 10)) != last[0]:
            last[0] = pct
            print(f"  {pct * 10:3d}%  {done // 1_048_576} / {total // 1_048_576} MB", flush=True)

    for name in wanted:
        package = tools.deno_package() if name == "deno" else tools.ffmpeg_package()
        print(f"{package.name} {package.version}: {package.url}")
        installed = tools.install_package(package, dest=args.dest, progress=progress)
        print("\n  ->", ", ".join(str(p) for p in installed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
