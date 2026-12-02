from __future__ import annotations

import io
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

from ryuk.core import tools
from ryuk.core.archives import UnsafeArchiveError, extract, extract_tar, extract_zip
from ryuk.core.pypi import _pick_wheel, is_newer, pinned_requirement, version_key


def _zip(path: Path, members: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path


def test_zip_slip_rejected(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "evil.zip", {"../../evil.txt": b"x"})
    with pytest.raises(UnsafeArchiveError):
        extract_zip(archive, tmp_path / "out")
    assert not (tmp_path / "evil.txt").exists()


def test_absolute_path_rejected(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "abs.zip", {"/etc/evil": b"x"})
    with pytest.raises(UnsafeArchiveError):
        extract_zip(archive, tmp_path / "out")


def test_zip_symlink_skipped(tmp_path: Path) -> None:
    archive = tmp_path / "link.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        info = zipfile.ZipInfo("link")
        info.external_attr = 0o120777 << 16
        zf.writestr(info, "/etc/passwd")
        zf.writestr("ok.txt", b"ok")
    written = extract_zip(archive, tmp_path / "out")
    assert [p.name for p in written] == ["ok.txt"]


def test_filter_flattens(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "a.zip", {"pkg/bin/tool": b"1", "pkg/readme": b"2"})
    out = extract(archive, tmp_path / "out", lambda n: Path(n).name if n.endswith("tool") else None)
    assert [p.name for p in out] == ["tool"]


def test_tar_slip_and_links(tmp_path: Path) -> None:
    archive = tmp_path / "t.tar.xz"
    with tarfile.open(archive, "w:xz") as tf:
        for name, data in (("good/file", b"ok"), ("../bad", b"no")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo("good/link")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        tf.addfile(link)
    with pytest.raises(UnsafeArchiveError):
        extract_tar(archive, tmp_path / "out")
    written = extract_tar(archive, tmp_path / "out2", lambda n: None if n.startswith("..") else n)
    assert [p.name for p in written] == ["file"]


@pytest.mark.parametrize(
    ("a", "b", "newer"),
    [
        ("2026.11.23", "2026.10.1", True),
        ("2026.11.23.1", "2026.11.23", True),
        ("2026.1.2", "2026.1.10", False),
        ("1.0", None, True),
    ],
)
def test_versions(a: str, b: str | None, newer: bool) -> None:
    assert is_newer(a, b) is newer
    assert version_key("2026.11.23") == (2026, 11, 23)


def test_pinned_requirement() -> None:
    reqs = (
        'brotli; extra == "default"',
        'yt-dlp-ejs==0.8.0; extra == "default"',
        'deno>=2.9.8; extra == "deno"',
        "other==1.0",
    )
    assert pinned_requirement(reqs, "yt-dlp-ejs") == "0.8.0"
    assert pinned_requirement(reqs, "yt_dlp_ejs") == "0.8.0"
    assert pinned_requirement(reqs, "deno") is None
    assert pinned_requirement(reqs, "other") == "1.0"
    assert pinned_requirement(('x==2; extra == "pin"',), "x") is None


def test_pick_wheel() -> None:
    urls = [
        {"packagetype": "sdist", "filename": "p-1.tar.gz"},
        {"packagetype": "bdist_wheel", "filename": "p-1-py3-none-win_amd64.whl"},
        {"packagetype": "bdist_wheel", "filename": "p-1-py3-none-manylinux_2_27_x86_64.whl"},
        {"packagetype": "bdist_wheel", "filename": "p-1-py3-none-any.whl", "yanked": True},
    ]
    assert _pick_wheel(urls, None) is None  # yanked pure wheel is skipped
    assert _pick_wheel(urls, ("win_amd64",))["filename"].endswith("win_amd64.whl")


def test_parse_checksums() -> None:
    text = f"{'a' * 64}  ffmpeg-x.zip\n{'B' * 64} *ffmpeg-y.tar.xz\ngarbage\n"
    assert tools.parse_checksums(text) == {"ffmpeg-x.zip": "a" * 64, "ffmpeg-y.tar.xz": "b" * 64}


@pytest.mark.parametrize(
    ("plat", "machine", "expected"),
    [
        ("win32", "AMD64", "win64"),
        ("win32", "ARM64", "winarm64"),
        ("linux", "x86_64", "linux64"),
        ("linux", "aarch64", "linuxarm64"),
        ("darwin", "arm64", "macos-arm64"),
        ("darwin", "x86_64", "macos-amd64"),
    ],
)
def test_ffmpeg_platform(
    monkeypatch: pytest.MonkeyPatch, plat: str, machine: str, expected: str
) -> None:
    monkeypatch.setattr(sys, "platform", plat)
    monkeypatch.setattr(tools.platform, "machine", lambda: machine)
    assert tools.ffmpeg_platform() == expected
    assert tools.ffmpeg_supported()


def test_ffmpeg_unsupported_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "freebsd14")
    assert not tools.ffmpeg_supported()
    with pytest.raises(tools.UnsupportedPlatformError):
        tools.ffmpeg_platform()


# Asset names as published by the FFmpeg-Builds "latest" release (Dec 2026).
_RELEASE_ASSETS = [
    f"ffmpeg-{series}-latest-{plat}-{lic}.{ext}"
    for series, plat, ext in [
        (s, p, "zip" if p.startswith("win") else "tar.xz")
        for s in ("master", "n8.1", "n9.1")
        for p in ("win64", "winarm64", "linux64", "linuxarm64")
    ]
    for lic in (
        ("gpl", "lgpl", "lgpl-shared")
        if series == "master"
        else (f"gpl-{series[1:]}", f"lgpl-{series[1:]}", f"lgpl-shared-{series[1:]}")
    )
]


@pytest.mark.parametrize("plat", ["win64", "winarm64", "linux64", "linuxarm64"])
def test_select_release_asset_prefers_newest_stable_lgpl(plat: str) -> None:
    sums = {name: "a" * 64 for name in _RELEASE_ASSETS}
    asset, version = tools.select_release_asset(sums, plat)
    ext = "zip" if plat.startswith("win") else "tar.xz"
    assert (asset, version) == (f"ffmpeg-n9.1-latest-{plat}-lgpl-9.1.{ext}", "9.1")


def test_select_release_asset_version_ordering() -> None:
    sums = {
        "ffmpeg-n10.0-latest-win64-lgpl-10.0.zip": "a" * 64,
        "ffmpeg-n9.1-latest-win64-lgpl-9.1.zip": "b" * 64,
        "ffmpeg-n10.0-latest-win64-gpl-10.0.zip": "c" * 64,
    }
    assert tools.select_release_asset(sums, "win64")[1] == "10.0"  # numeric, not lexical
    with pytest.raises(tools.ToolInstallError):
        tools.select_release_asset(sums, "winarm64")


def test_windows_arm_falls_back_to_x64_wheels(monkeypatch: pytest.MonkeyPatch) -> None:
    from ryuk.core import pypi

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(pypi.platform, "machine", lambda: "ARM64")
    urls = [
        {"packagetype": "bdist_wheel", "filename": "deno-2-py3-none-win_amd64.whl"},
        {"packagetype": "bdist_wheel", "filename": "deno-2-py3-none-macosx_11_0_arm64.whl"},
    ]
    assert pypi.platform_wheel_tags() == ("win_arm64", "win_amd64")
    picked = _pick_wheel(urls, pypi.platform_wheel_tags())
    assert picked is not None and picked["filename"].endswith("win_amd64.whl")
    urls.insert(0, {"packagetype": "bdist_wheel", "filename": "deno-2-py3-none-win_arm64.whl"})
    picked = _pick_wheel(urls, pypi.platform_wheel_tags())
    assert picked is not None and picked["filename"].endswith("win_arm64.whl")


def test_bootstrap_does_not_import_ytdlp() -> None:
    """The overlay can only work if bootstrap runs before yt_dlp is imported."""
    import subprocess

    code = "import sys, ryuk.app, ryuk.bootstrap; print('yt_dlp' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_net_retries_transient_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.error
    import urllib.request

    from ryuk.core import net
    from ryuk.core.errors import NetworkError

    calls: list[str] = []

    def flaky(request, timeout, context):  # type: ignore[no-untyped-def]
        calls.append(request.full_url)
        if len(calls) < 3:
            raise TimeoutError("handshake timed out")
        return "response"

    monkeypatch.setattr(net, "RETRY_DELAY", 0)
    monkeypatch.setattr(urllib.request, "urlopen", flaky)
    assert net._open("https://example.com/x", 1) == "response"
    assert len(calls) == 3

    def not_found(request, timeout, context):  # type: ignore[no-untyped-def]
        calls.append("404")
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)  # type: ignore[arg-type]

    calls.clear()
    monkeypatch.setattr(urllib.request, "urlopen", not_found)
    with pytest.raises(NetworkError):
        net._open("https://example.com/missing", 1)
    assert calls == ["404"]  # client errors are not retried
