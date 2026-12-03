"""Create animated GIFs locally from short downloaded videos using FFmpeg.

GIFs are at most :data:`MAX_GIF_DURATION` seconds long; longer GIFs get very
large and are rarely what users want. Short videos are converted whole; for
longer ones the caller picks a clip (start and end time) to convert. Everything runs on the
user's machine. FFmpeg is called with an argument list (never a shell), and
the output is written to a temporary name first, so a cancelled or failed
conversion never leaves a half-written ``.gif`` behind.

The conversion uses FFmpeg's two-stage palette pipeline (``palettegen`` +
``paletteuse``) in a single pass, which gives far better colours than the
default 256-colour web palette.
"""

from __future__ import annotations

import logging
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from ryuk.core.errors import CancelledError, MissingDependencyError, RyukError

log = logging.getLogger(__name__)

MAX_GIF_DURATION = 10.0  # seconds
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class GifError(RyukError):
    user_message = "The video downloaded, but creating the GIF failed."


class GifTooLongError(GifError):
    user_message = (
        f"This video is longer than {int(MAX_GIF_DURATION)} seconds. "
        "Choose a part of it to turn into a GIF."
    )


class GifClipError(GifError):
    user_message = f"The GIF clip must be between 1 and {int(MAX_GIF_DURATION)} seconds long."


@dataclass(frozen=True, slots=True)
class GifOptions:
    fps: int = 15
    max_width: int = 480

    def __post_init__(self) -> None:
        if not 1 <= self.fps <= 50:
            raise ValueError("fps must be between 1 and 50")
        if not 16 <= self.max_width <= 1920:
            raise ValueError("max_width must be between 16 and 1920")


def is_gif_eligible(duration: float | None) -> bool:
    """True when ``duration`` is known and within the GIF limit."""
    return duration is not None and 0 < duration <= MAX_GIF_DURATION


def check_clip(clip: tuple[float, float], duration: float | None = None) -> tuple[float, float]:
    """Validate a ``(start, end)`` clip and trim it to the video's ``duration``."""
    start, end = clip
    if duration is not None:
        if start >= duration:
            raise GifClipError(
                "The GIF start time is after the end of the video.",
                detail=f"start={start:.2f}s duration={duration:.2f}s",
            )
        end = min(end, duration)
    length = end - start
    if start < 0 or length <= 0 or length > MAX_GIF_DURATION + 1e-6:
        raise GifClipError(detail=f"clip={start:.2f}-{end:.2f}s")
    return start, end


def probe_duration(ffprobe: Path, video: Path) -> float | None:
    """Return the media duration in seconds, or ``None`` if it can't be read."""
    try:
        out = subprocess.run(
            [
                str(ffprobe),
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(video.resolve()),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            creationflags=_CREATE_NO_WINDOW,
        )
        return float(out.stdout.strip())
    except (OSError, subprocess.SubprocessError, ValueError):
        log.warning("Could not read duration of %s", video, exc_info=True)
        return None


def unique_gif_path(video: Path) -> Path:
    """``clip.mp4`` -> ``clip.gif``, or ``clip (1).gif`` if that already exists."""
    candidate = video.with_suffix(".gif")
    counter = 1
    while candidate.exists():
        candidate = video.with_name(f"{video.stem} ({counter}).gif")
        counter += 1
    return candidate


def build_gif_command(
    ffmpeg: Path,
    source: Path,
    target: Path,
    options: GifOptions,
    clip: tuple[float, float] | None = None,
) -> list[str]:
    vf = (
        f"fps={options.fps},"
        f"scale='min({options.max_width},iw)':-1:flags=lanczos,"
        "split[a][b];[a]palettegen=stats_mode=diff[p];"
        "[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle"
    )
    return [
        str(ffmpeg),
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        # Seeking before -i is fast and frame-accurate when re-encoding.
        *(["-ss", f"{clip[0]:.3f}", "-t", f"{clip[1] - clip[0]:.3f}"] if clip else []),
        # Absolute paths can never be mistaken for FFmpeg options (e.g. "-name.mp4").
        "-i",
        str(source.resolve()),
        "-vf",
        vf,
        "-loop",
        "0",
        "-f",
        "gif",
        str(target.resolve()),
    ]


def create_gif(
    source: Path,
    *,
    ffmpeg: Path | None,
    ffprobe: Path | None = None,
    options: GifOptions | None = None,
    duration: float | None = None,
    clip: tuple[float, float] | None = None,
    cancel_event: threading.Event | None = None,
    timeout: float = 300.0,
) -> Path:
    """Convert ``source`` into a GIF next to it and return the GIF's path.

    ``duration`` may be supplied if already known; otherwise it is probed with
    ffprobe. Without ``clip`` the whole video is converted, which must be
    :data:`MAX_GIF_DURATION` seconds or shorter. With ``clip=(start, end)``
    only that part is converted. Raises :class:`GifTooLongError`,
    :class:`GifClipError`, :class:`MissingDependencyError`,
    :class:`CancelledError` or :class:`GifError`.
    """
    if ffmpeg is None:
        raise MissingDependencyError("Creating a GIF requires FFmpeg.")
    if not source.is_file():
        raise GifError(detail=f"Source video not found: {source}")

    if duration is None and ffprobe is not None:
        duration = probe_duration(ffprobe, source)
    if clip is not None:
        clip = check_clip(clip, duration)
    elif duration is None:
        raise GifError("Couldn't determine the video's length, so no GIF was made.")
    elif not is_gif_eligible(duration):
        raise GifTooLongError(detail=f"duration={duration:.2f}s")

    options = options or GifOptions()
    target = unique_gif_path(source)
    tmp = target.with_name(f".{target.stem}.ryuk-tmp.gif")
    cmd = build_gif_command(ffmpeg, source, tmp, options, clip)
    log.info("Creating GIF: %s", target)

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=_CREATE_NO_WINDOW,
        )
    except OSError as exc:
        raise GifError(detail=str(exc)) from exc

    deadline = time.monotonic() + timeout
    try:
        while proc.poll() is None:
            if cancel_event is not None and cancel_event.is_set():
                proc.kill()
                proc.wait()
                raise CancelledError()
            if time.monotonic() > deadline:
                proc.kill()
                proc.wait()
                raise GifError(detail="FFmpeg timed out while creating GIF")
            time.sleep(0.05)
        stderr = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
        if proc.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
            raise GifError(detail=stderr.strip() or f"ffmpeg exited with {proc.returncode}")
        tmp.replace(target)
    finally:
        if proc.stderr:
            proc.stderr.close()
        tmp.unlink(missing_ok=True)
    return target
