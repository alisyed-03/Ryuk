from __future__ import annotations

from pathlib import Path

import pytest

from ryuk.core.errors import MissingDependencyError
from ryuk.core.gif import (
    MAX_GIF_DURATION,
    GifClipError,
    GifError,
    GifOptions,
    GifTooLongError,
    build_gif_command,
    check_clip,
    create_gif,
    is_gif_eligible,
    unique_gif_path,
)


@pytest.mark.parametrize(
    ("duration", "ok"),
    [
        (None, False),
        (0, False),
        (-1, False),
        (0.5, True),
        (MAX_GIF_DURATION, True),
        (10.01, False),
        (600, False),
    ],
)
def test_is_gif_eligible(duration: float | None, ok: bool) -> None:
    assert is_gif_eligible(duration) is ok


def test_unique_gif_path(tmp_path: Path) -> None:
    video = tmp_path / "clip [x].mp4"
    assert unique_gif_path(video).name == "clip [x].gif"
    (tmp_path / "clip [x].gif").touch()
    (tmp_path / "clip [x] (1).gif").touch()
    assert unique_gif_path(video).name == "clip [x] (2).gif"


def test_command_is_argument_list_with_absolute_paths(tmp_path: Path) -> None:
    src = tmp_path / "-tricky; rm -rf.mp4"
    cmd = build_gif_command(
        Path("/usr/bin/ffmpeg"), src, tmp_path / "out.gif", GifOptions(fps=12, max_width=320)
    )
    i = cmd.index("-i")
    assert Path(cmd[i + 1]).is_absolute()
    assert cmd[i + 1] == str(src.resolve())  # passed verbatim, no shell interpretation
    vf = cmd[cmd.index("-vf") + 1]
    assert "fps=12" in vf and "min(320,iw)" in vf and "palettegen" in vf


@pytest.mark.parametrize("kw", [{"fps": 0}, {"fps": 100}, {"max_width": 8}, {"max_width": 5000}])
def test_options_validation(kw: dict) -> None:
    with pytest.raises(ValueError):
        GifOptions(**kw)


def test_requires_ffmpeg(tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    video.touch()
    with pytest.raises(MissingDependencyError):
        create_gif(video, ffmpeg=None, duration=3)


def test_missing_source(tmp_path: Path) -> None:
    with pytest.raises(GifError):
        create_gif(tmp_path / "nope.mp4", ffmpeg=Path("ffmpeg"), duration=3)


def test_too_long_rejected_before_running_ffmpeg(tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    video.touch()
    with pytest.raises(GifTooLongError):
        create_gif(video, ffmpeg=Path("/nonexistent/ffmpeg"), duration=30)


def test_unknown_duration(tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    video.touch()
    with pytest.raises(GifError):
        create_gif(video, ffmpeg=Path("/nonexistent/ffmpeg"), ffprobe=None)


def test_clip_seeks_before_input(tmp_path: Path) -> None:
    cmd = build_gif_command(
        Path("/usr/bin/ffmpeg"), tmp_path / "v.mp4", tmp_path / "o.gif", GifOptions(), (12.5, 20.0)
    )
    i = cmd.index("-i")
    assert cmd[cmd.index("-ss") + 1] == "12.500" and cmd.index("-ss") < i
    assert cmd[cmd.index("-t") + 1] == "7.500" and cmd.index("-t") < i
    assert "-ss" not in build_gif_command(
        Path("/usr/bin/ffmpeg"), tmp_path / "v.mp4", tmp_path / "o.gif", GifOptions()
    )


def test_check_clip() -> None:
    assert check_clip((5, 15)) == (5, 15)
    assert check_clip((55, 65), duration=60) == (55, 60)  # trimmed to the end
    for bad in [(5, 5), (8, 3), (-1, 4), (0, 10.5)]:
        with pytest.raises(GifClipError):
            check_clip(bad)
    with pytest.raises(GifClipError):
        check_clip((60, 65), duration=60)
