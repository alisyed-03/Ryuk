from __future__ import annotations

import json
from pathlib import Path

from ryuk.config.settings import Settings, SettingsStore


def test_defaults_when_missing(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert store.settings == Settings()


def test_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    SettingsStore(path).update(download_dir="/x/y", theme="light", quality_height=1080)
    reloaded = SettingsStore(path).settings
    assert reloaded.download_dir == "/x/y"
    assert reloaded.theme == "light"
    assert reloaded.quality_height == 1080


def test_corrupt_file_falls_back(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    assert SettingsStore(path).settings == Settings()
    path.write_text("[1, 2]")
    assert SettingsStore(path).settings == Settings()


def test_invalid_values_ignored(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "theme": "neon",
                "media_kind": "hologram",
                "max_concurrent_downloads": 99,
                "audio_bitrate_kbps": "loud",
                "clipboard_monitoring": 1,
                "unknown_key": True,
                "video_container": "mkv",
            }
        )
    )
    s = SettingsStore(path).settings
    d = Settings()
    assert s.theme == d.theme
    assert s.media_kind == d.media_kind
    assert s.max_concurrent_downloads == d.max_concurrent_downloads
    assert s.audio_bitrate_kbps == d.audio_bitrate_kbps
    assert s.clipboard_monitoring == d.clipboard_monitoring
    assert s.video_container == "mkv"


def test_save_is_atomic_no_temp_left(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    store.update(theme="light")
    assert [p.name for p in tmp_path.iterdir()] == ["settings.json"]


def test_resolved_download_dir_default_uses_platform_dir() -> None:
    assert Settings().resolved_download_dir().name == "Ryuk"


def test_advanced_values_validated(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps({"proxy": "not a proxy", "cookies_from_browser": "ie6", "rate_limit_kbps": -5})
    )
    s = SettingsStore(path).settings
    assert s.proxy == "" and s.cookies_from_browser == "" and s.rate_limit_kbps == 0


def test_engine_options_mapping(tmp_path: Path) -> None:
    from ryuk.config.settings import engine_options

    store = SettingsStore(tmp_path / "s.json")
    s = store.update(proxy="http://p:3128", rate_limit_kbps=100, embed_thumbnail=True)
    opts = engine_options(s)
    assert opts.proxy == "http://p:3128" and opts.rate_limit_kbps == 100 and opts.embed_thumbnail
