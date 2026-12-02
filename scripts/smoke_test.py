"""Smoke-test a packaged Ryuk: run its --self-test with a real download.

    python scripts/smoke_test.py PATH/TO/Ryuk[.exe] [--ffmpeg FFMPEG] [--bundled-root DIR]

1. Generates a 3-second clip with FFmpeg (the bundled one by default).
2. Serves it from a local HTTP server.
3. Runs ``Ryuk --self-test --self-test-url <clip> --report <file>``, which
   builds the main window, then downloads the clip as MKV + GIF and as MP3.
4. Checks the report. With ``--bundled-root``, FFmpeg and Deno must have been
   found inside that directory, proving the packaged copies are used.

Used by the release workflow on every OS/CPU for the app folder and for the
installed package (deb, Windows installer, DMG, AppImage).
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

EXE = ".exe" if sys.platform == "win32" else ""


def find_bundled(app: Path, name: str) -> Path | None:
    """Look for ``bin/<name>`` in the packaged app around ``app``."""
    roots = [app.parent, *list(app.parents)[1:3]]  # Ryuk/, or Ryuk.app/Contents
    for root in roots:
        for candidate in root.rglob(f"{name}{EXE}"):
            if candidate.parent.name == "bin" and candidate.is_file():
                return candidate
    return None


def make_clip(ffmpeg: str, out: Path) -> None:
    subprocess.run(
        [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=duration=3:size=320x240:rate=15",
            "-f", "lavfi", "-i", "sine=duration=3",
            "-c:v", "mpeg4", "-b:v", "500k", "-c:a", "aac", "-shortest", str(out),
        ],
        check=True,
    )  # fmt: skip


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


def _inside(path: object, root: Path) -> bool:
    if not path:
        return False
    try:
        Path(str(path)).resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("app", type=Path, help="the packaged Ryuk executable")
    parser.add_argument("--ffmpeg", help="FFmpeg used to create the test clip")
    parser.add_argument("--bundled-root", type=Path, help="FFmpeg/Deno must be found in here")
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()

    app = args.app.resolve()
    ffmpeg = args.ffmpeg or find_bundled(app, "ffmpeg") or shutil.which("ffmpeg")
    if not ffmpeg:
        print("error: no FFmpeg to create the test clip", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="ryuk-smoke-") as tmp:
        tmp_dir = Path(tmp)
        media = tmp_dir / "media"
        media.mkdir()
        make_clip(str(ffmpeg), media / "clip.mp4")
        handler = functools.partial(_Quiet, directory=str(media))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/clip.mp4"

        report_file = tmp_dir / "report.json"
        env = {
            **os.environ,
            "RYUK_HOME": str(tmp_dir / "home"),
            "QT_QPA_PLATFORM": "offscreen",
            "APPIMAGE_EXTRACT_AND_RUN": "1",  # AppImages without FUSE (CI)
        }
        cmd = [str(app), "--self-test", "--self-test-url", url, "--report", str(report_file)]
        print("+", " ".join(cmd), flush=True)
        proc = subprocess.run(cmd, env=env, timeout=args.timeout, capture_output=True, text=True)
        server.shutdown()
        if not report_file.exists():
            print(proc.stdout, proc.stderr, sep="\n", file=sys.stderr)
            print(f"error: no report written (exit code {proc.returncode})", file=sys.stderr)
            return 1
        report = json.loads(report_file.read_text(encoding="utf-8"))

    print(json.dumps(report, indent=2))
    problems: list[str] = []
    if proc.returncode != 0 or not report.get("ok"):
        problems.append(f"self-test failed (exit code {proc.returncode})")
    for tool in ("ffmpeg", "ffprobe", "deno"):
        if not report.get(tool):
            problems.append(f"{tool} was not found or did not run")
    video = (report.get("downloads") or {}).get("video") or {}
    if ".gif" not in video.get("files", []):
        problems.append("no GIF was created")
    if args.bundled_root:
        for key in ("ffmpeg_path", "deno_path"):
            if not _inside(report.get(key), args.bundled_root):
                problems.append(f"{key}={report.get(key)} is not inside {args.bundled_root}")
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("Smoke test passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
