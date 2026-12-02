from __future__ import annotations

from pathlib import Path

import pytest

from ryuk.core.dependencies import Dependency, DependencyReport
from ryuk.core.engine import DownloadEngine, _JobState
from ryuk.core.models import AudioCodec, DownloadRequest, MediaKind
from ryuk.core.options import COOKIE_BROWSERS, EngineOptions
from ryuk.core.validation import validate_proxy
from ryuk.core.ytdl_logger import YtdlLogger


def test_defaults_add_metadata_only() -> None:
    opts = EngineOptions()
    assert opts.ytdlp_params() == {}
    assert [p["key"] for p in opts.postprocessors(can_merge=True)] == ["FFmpegMetadata"]
    assert opts.postprocessors(can_merge=False) == []


def test_network_params() -> None:
    opts = EngineOptions(
        rate_limit_kbps=500,
        proxy="socks5://127.0.0.1:1080",
        cookies_from_browser="firefox",
        embed_thumbnail=True,
    )
    params = opts.ytdlp_params()
    assert params["ratelimit"] == 500 * 1024
    assert params["proxy"] == "socks5://127.0.0.1:1080"
    assert params["cookiesfrombrowser"][0] == "firefox"
    assert params["writethumbnail"] is True
    assert "EmbedThumbnail" in [p["key"] for p in opts.postprocessors(True)]
    assert "EmbedThumbnail" not in [
        p["key"] for p in opts.postprocessors(True, audio_original=True)
    ]


@pytest.mark.parametrize(
    "kw", [{"rate_limit_kbps": -1}, {"cookies_from_browser": "netscape"}, {"proxy": "ftp://x"}]
)
def test_invalid_options(kw) -> None:
    with pytest.raises(ValueError):
        EngineOptions(**kw)


def test_supported_browsers() -> None:
    assert "chrome" in COOKIE_BROWSERS and "firefox" in COOKIE_BROWSERS


@pytest.mark.parametrize("ok", ["", "http://proxy:8080", "socks5h://user:pw@host:1080"])
def test_proxy_ok(ok: str) -> None:
    assert validate_proxy(ok) == ok


@pytest.mark.parametrize("bad", ["proxy:8080", "ftp://host", "http://", "http://host:99999"])
def test_proxy_bad(bad: str) -> None:
    with pytest.raises(ValueError):
        validate_proxy(bad)


def test_engine_merges_postprocessors(tmp_path: Path) -> None:
    deps = DependencyReport(
        Dependency("ffmpeg", Path("/x/ffmpeg")),
        Dependency("ffprobe", None),
        Dependency("deno", Path("/x/deno")),
    )
    engine = DownloadEngine(dependencies=deps, options=EngineOptions(rate_limit_kbps=10))
    import threading

    req = DownloadRequest(
        url="https://e.com/v",
        destination=tmp_path,
        kind=MediaKind.AUDIO,
        audio_codec=AudioCodec.MP3,
        playlist_items="1,2",
    )
    params = engine.build_params(req, _JobState(lambda p: None, threading.Event()), YtdlLogger())
    assert [p["key"] for p in params["postprocessors"]] == ["FFmpegExtractAudio", "FFmpegMetadata"]
    assert params["ratelimit"] == 10240
    assert params["playlist_items"] == "1,2"
    assert params["ffmpeg_location"] == str(Path("/x"))
    assert params["js_runtimes"] == {"deno": {"path": str(Path("/x/deno"))}}
