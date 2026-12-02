from __future__ import annotations

import pytest

from ryuk.core.errors import UnsupportedSiteError
from ryuk.core.inspector import detect_site, parse_info, site_display_name
from ryuk.core.models import QUALITY_PRESETS

URL = "https://www.youtube.com/watch?v=abc"


def _video_info(**over):
    info = {
        "id": "abc",
        "title": "My Video",
        "extractor_key": "Youtube",
        "webpage_url": URL,
        "uploader": "Someone",
        "duration": 212.0,
        "thumbnail": "https://i.ytimg.com/vi/abc/hq.jpg",
        "subtitles": {"en": [{}], "live_chat": [{}], "de": [{}]},
        "formats": [
            {"format_id": "140", "vcodec": "none", "acodec": "mp4a.40.2"},
            {"format_id": "137", "height": 1080, "vcodec": "avc1", "acodec": "none"},
            {"format_id": "136", "height": 720, "vcodec": "avc1", "acodec": "none"},
            {"format_id": "sb0", "height": 90, "vcodec": "none", "acodec": "none"},  # storyboard
        ],
    }
    info.update(over)
    return info


def test_parse_video_info() -> None:
    info = parse_info(URL, _video_info())
    assert info.title == "My Video"
    assert info.extractor == "YouTube"
    assert info.heights == (1080, 720)
    assert info.max_height == 1080
    assert info.subtitle_languages == ("de", "en")
    assert info.has_audio and info.has_video
    labels = [p.label for p in info.available_presets()]
    assert labels == ["Best available", "1080p", "720p", "480p", "360p"]


def test_parse_audio_only() -> None:
    info = parse_info(
        URL, _video_info(formats=[{"format_id": "a", "vcodec": "none", "acodec": "opus"}])
    )
    assert not info.has_video
    assert info.heights == ()


def test_unknown_heights_offer_all_presets() -> None:
    info = parse_info(URL, _video_info(formats=[{"url": "x", "ext": "mp4"}]))
    assert info.available_presets() == list(QUALITY_PRESETS)


def test_thumbnail_fallback_picks_largest() -> None:
    info = parse_info(
        URL,
        _video_info(
            thumbnail=None, thumbnails=[{"url": "s", "width": 120}, {"url": "l", "width": 1280}]
        ),
    )
    assert info.thumbnail == "l"


def test_parse_playlist() -> None:
    info = parse_info(
        "https://www.youtube.com/playlist?list=PL1",
        {
            "_type": "playlist",
            "id": "PL1",
            "title": "Mix",
            "extractor_key": "YoutubeTab",
            "entries": [{"id": "a", "title": "A", "url": "u1"}, None, {"id": "b", "url": "u2"}],
        },
    )
    assert info.is_playlist
    assert [e.title for e in info.entries] == ["A", "b"]
    assert [e.index for e in info.entries] == [1, 2]
    assert info.extractor == "YouTube"


def test_no_formats_is_unsupported() -> None:
    with pytest.raises(UnsupportedSiteError):
        parse_info(URL, {"id": "x", "title": "t", "extractor_key": "Generic"})


@pytest.mark.parametrize(
    ("url", "site"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "YouTube"),
        ("https://youtu.be/dQw4w9WgXcQ", "YouTube"),
        ("https://vimeo.com/76979871", "Vimeo"),
        ("https://soundcloud.com/artist/track", "SoundCloud"),
        ("https://example.com/some/page", None),
        ("garbage", None),
    ],
)
def test_detect_site(url: str, site: str | None) -> None:
    assert detect_site(url) == site


def test_site_display_name() -> None:
    assert site_display_name("youtube:tab") == "YouTube"
    assert site_display_name("SomeNewSite") == "SomeNewSite"
    assert site_display_name("") == "Unknown"
