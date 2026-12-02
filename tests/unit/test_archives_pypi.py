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
    ("plat", "expected"), [("win32", "win64-lgpl-7.1.zip"), ("linux", "linux64-lgpl-7.1.tar.xz")]
)
def test_ffmpeg_asset_name(monkeypatch: pytest.MonkeyPatch, plat: str, expected: str) -> None:
    monkeypatch.setattr(sys, "platform", plat)
    monkeypatch.setattr(tools.platform, "machine", lambda: "AMD64")
    assert tools.ffmpeg_asset_name().endswith(expected)


def test_ffmpeg_unsupported_on_macos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(tools.UnsupportedPlatformError) as exc:
        tools.ffmpeg_asset_name()
    assert "brew install ffmpeg" in exc.value.user_message


def test_bootstrap_does_not_import_ytdlp() -> None:
    """The overlay can only work if bootstrap runs before yt_dlp is imported."""
    import subprocess

    code = "import sys, ryuk.app, ryuk.bootstrap; print('yt_dlp' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"
