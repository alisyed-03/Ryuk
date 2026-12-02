"""Local media server for integration tests.

Generates real media with FFmpeg and serves it over HTTP so yt-dlp's generic
extractor, downloader and post-processors run exactly as they would against a
real website — without depending on the internet.
"""

from __future__ import annotations

import functools
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

FFMPEG = shutil.which("ffmpeg")
requires_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason="FFmpeg is not installed")


def _ffmpeg(*args: str) -> None:
    assert FFMPEG
    subprocess.run([FFMPEG, "-loglevel", "error", "-y", *args], check=True)


@functools.lru_cache(maxsize=1)
def _video_encoder() -> str:
    """Best available H.264 encoder (LGPL builds lack libx264), else MPEG-4."""
    assert FFMPEG
    out = subprocess.run(
        [FFMPEG, "-hide_banner", "-encoders"], capture_output=True, text=True, check=True
    ).stdout
    for name in ("libx264", "libopenh264"):
        if re.search(rf"\s{name}\s", out):
            return name
    return "mpeg4"


def _vcodec(bitrate: str = "1M") -> list[str]:
    encoder = _video_encoder()
    args = ["-c:v", encoder, "-pix_fmt", "yuv420p"]
    if encoder == "libx264":
        return [*args, "-preset", "ultrafast"]
    if encoder == "mpeg4":  # repeat codec headers on keyframes so HLS segments stay decodable
        return [*args, "-b:v", bitrate, "-bsf:v", "dump_extra"]
    return [*args, "-b:v", bitrate]


def _make_media(root: Path) -> None:
    # Muxed MP4 (H.264 + AAC), 3 s.
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc=size=640x360:rate=25",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440",
        "-t",
        "3",
        *_vcodec(),
        "-c:a",
        "aac",
        "-shortest",
        str(root / "clip.mp4"),
    )
    # Larger file for throttled/cancel tests (~2 MB of mostly-incompressible noise).
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "nullsrc=s=640x360:r=25,geq=random(1)*255:128:128",
        "-t",
        "4",
        *_vcodec("4M"),
        "-b:v",
        "4M",
        str(root / "big.mp4"),
    )
    # 12 s clip: longer than the GIF limit.
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc=size=320x180:rate=10",
        "-t",
        "12",
        *_vcodec(),
        str(root / "long.mp4"),
    )
    # HLS with separate video renditions (360p, 720p) and one audio rendition,
    # so format selection and FFmpeg merging are exercised.
    hls = root / "hls"
    hls.mkdir()
    for height, width in ((360, 640), (720, 1280)):
        _ffmpeg(
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size={width}x{height}:rate=25",
            "-t",
            "2",
            *_vcodec(),
            "-an",
            "-f",
            "hls",
            "-hls_time",
            "1",
            "-hls_playlist_type",
            "vod",
            str(hls / f"v{height}.m3u8"),
        )
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440",
        "-t",
        "2",
        "-c:a",
        "aac",
        "-vn",
        "-f",
        "hls",
        "-hls_time",
        "1",
        "-hls_playlist_type",
        "vod",
        str(hls / "audio.m3u8"),
    )
    (hls / "master.m3u8").write_text(
        "#EXTM3U\n"
        '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="English",DEFAULT=YES,URI="audio.m3u8"\n'
        '#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360,CODECS="avc1.64001e,mp4a.40.2",AUDIO="aud"\n'
        "v360.m3u8\n"
        '#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720,CODECS="avc1.64001f,mp4a.40.2",AUDIO="aud"\n'
        "v720.m3u8\n",
        encoding="utf-8",
    )
    (root / "multi.html").write_text(
        "<!doctype html><html><head><title>Two Clips</title></head><body>"
        '<video src="clip.mp4"></video><video src="long.mp4"></video></body></html>',
        encoding="utf-8",
    )
    (root / "page.html").write_text(
        "<!doctype html><html><head><title>Test Page Video</title></head>"
        '<body><video controls src="clip.mp4"></video></body></html>',
        encoding="utf-8",
    )


class _Handler(SimpleHTTPRequestHandler):
    """Static file handler with optional throttling and single-range support
    (needed for yt-dlp's resume of ``.part`` files)."""

    throttle_bytes_per_sec: int | None = None
    _range_start: int = 0

    def log_message(self, format: str, *args: object) -> None:
        pass

    def send_head(self):  # type: ignore[no-untyped-def]
        self._range_start = 0
        header = self.headers.get("Range", "")
        match = re.fullmatch(r"bytes=(\d+)-(\d*)", header.strip())
        path = Path(self.translate_path(self.path))
        redirect = path.with_name(path.name + ".redirect")
        if not path.exists() and redirect.is_file():  # "<file>.redirect" holds a target path
            self.send_response(302)
            self.send_header("Location", redirect.read_text().strip())
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        if not match or not path.is_file():
            return super().send_head()
        size = path.stat().st_size
        start = int(match.group(1))
        if start >= size:
            self.send_error(416, "Requested Range Not Satisfiable")
            return None
        fh = path.open("rb")
        fh.seek(start)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(str(path)))
        self.send_header("Content-Range", f"bytes {start}-{size - 1}/{size}")
        self.send_header("Content-Length", str(size - start))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        return fh

    def copyfile(self, source, outputfile) -> None:  # type: ignore[no-untyped-def]
        if not self.throttle_bytes_per_sec:
            super().copyfile(source, outputfile)
            return
        chunk = max(1024, self.throttle_bytes_per_sec // 20)
        while data := source.read(chunk):
            try:
                outputfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                return
            time.sleep(chunk / self.throttle_bytes_per_sec)


@dataclass
class MediaServer:
    base_url: str
    root: Path

    def url(self, path: str) -> str:
        return f"{self.base_url}/{path}"


def _serve(root: Path, throttle: int | None) -> Iterator[MediaServer]:
    handler = type("H", (_Handler,), {"throttle_bytes_per_sec": throttle})
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(handler, directory=str(root)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield MediaServer(f"http://127.0.0.1:{server.server_address[1]}", root)
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="session")
def media_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if FFMPEG is None:
        pytest.skip("FFmpeg is not installed")
    root = tmp_path_factory.mktemp("media")
    _make_media(root)
    return root


@pytest.fixture(scope="session")
def media_server(media_root: Path) -> Iterator[MediaServer]:
    yield from _serve(media_root, throttle=None)


@pytest.fixture(scope="session")
def slow_media_server(media_root: Path) -> Iterator[MediaServer]:
    yield from _serve(media_root, throttle=200_000)
