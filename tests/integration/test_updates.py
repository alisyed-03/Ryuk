"""yt-dlp overlay updates and tool installs against a fake local PyPI/GitHub."""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import textwrap
import zipfile
from pathlib import Path

import pytest

from ryuk.core import net, pypi, tools
from ryuk.core.dependencies import detect_dependencies
from ryuk.core.updater import YtDlpUpdater

from .conftest import _serve

pytestmark = pytest.mark.integration
SRC = str(Path(__file__).resolve().parents[2] / "src")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _wheel(path: Path, members: dict[str, str | bytes], executable: set[str] = frozenset()) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members.items():
            info = zipfile.ZipInfo(name)
            info.external_attr = (0o100755 if name in executable else 0o100644) << 16
            zf.writestr(info, data)
    return path


def _publish(
    root: Path,
    base_url: str,
    package: str,
    version: str,
    wheel: Path,
    requires=(),
    pinned_path: bool = False,
    sha: str | None = None,
) -> None:
    files = root / "files"
    files.mkdir(exist_ok=True)
    target = files / wheel.name
    if wheel != target:
        wheel.replace(target)
    meta = {
        "info": {"version": version, "requires_dist": list(requires)},
        "urls": [
            {
                "packagetype": "bdist_wheel",
                "filename": target.name,
                "url": f"{base_url}/files/{target.name}",
                "digests": {"sha256": sha or _sha(target)},
                "size": target.stat().st_size,
            }
        ],
    }
    for rel in [f"pypi/{package}/json"] + (
        [f"pypi/{package}/{version}/json"] if pinned_path else []
    ):
        out = root / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(meta))


@pytest.fixture
def index(tmp_path: Path):
    root = tmp_path / "index"
    root.mkdir()
    gen = _serve(root, throttle=None)
    server = next(gen)
    yield root, server.base_url
    next(gen, None)


def _fake_ytdlp(tmp: Path, version: str, broken: bool = False) -> Path:
    init = "raise ImportError('broken build')\n" if broken else "from .version import __version__\n"
    return _wheel(
        tmp / f"yt_dlp-{version}-py3-none-any.whl",
        {
            "yt_dlp/__init__.py": init,
            "yt_dlp/version.py": f"__version__ = '{version}'\n",
            f"yt_dlp-{version}.dist-info/METADATA": f"Metadata-Version: 2.1\nName: yt-dlp\nVersion: {version}\n",
            "evil/../../escape.txt" if False else "docs/ignored.txt": "not extracted",
        },
    )


def _run_activation(home: Path) -> str:
    code = textwrap.dedent("""
        from ryuk.bootstrap import activate_overlay
        state = activate_overlay()
        import yt_dlp.version
        print(state.active_version, yt_dlp.version.__version__)
    """)
    env = {**os.environ, "RYUK_HOME": str(home), "PYTHONPATH": SRC}
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True
    )
    return out.stdout.strip()


def test_update_install_and_activate(index, tmp_path: Path, isolated_home: Path) -> None:
    root, base = index
    _publish(
        root,
        base,
        "yt-dlp",
        "2099.1.1",
        _fake_ytdlp(tmp_path, "2099.1.1"),
        requires=['yt-dlp-ejs==9.9.9; extra == "default"'],
    )
    ejs = _wheel(
        tmp_path / "yt_dlp_ejs-9.9.9-py3-none-any.whl",
        {"yt_dlp_ejs/__init__.py": "version = '9.9.9'\n"},
    )
    _publish(root, base, "yt-dlp-ejs", "9.9.9", ejs, pinned_path=True)

    updater = YtDlpUpdater(index_url=f"{base}/pypi")
    check = updater.check(current="2026.1.1")
    assert check.available and check.latest == "2099.1.1"
    progress: list[int] = []
    assert updater.install(check, progress=lambda done, total: progress.append(done)) == "2099.1.1"
    assert progress

    overlay = updater.root / "2099.1.1"
    assert (overlay / "yt_dlp" / "version.py").exists()
    assert (overlay / "yt_dlp_ejs" / "__init__.py").exists()
    assert not (overlay / "docs").exists()  # only package dirs are extracted
    assert _run_activation(isolated_home) == "2099.1.1 2099.1.1"


def test_tampered_wheel_is_rejected(index, tmp_path: Path) -> None:
    root, base = index
    _publish(root, base, "yt-dlp", "2099.1.1", _fake_ytdlp(tmp_path, "2099.1.1"), sha="0" * 64)
    updater = YtDlpUpdater(index_url=f"{base}/pypi")
    with pytest.raises(net.IntegrityError):
        updater.install()
    assert not (updater.root / "active.json").exists()
    assert not [p for p in updater.root.iterdir() if p.is_dir()] if updater.root.exists() else True


def test_broken_overlay_falls_back(index, tmp_path: Path, isolated_home: Path) -> None:
    root, base = index
    _publish(root, base, "yt-dlp", "2099.2.2", _fake_ytdlp(tmp_path, "2099.2.2", broken=True))
    updater = YtDlpUpdater(index_url=f"{base}/pypi")
    updater.install()
    active, version = _run_activation(isolated_home).split()
    assert active == "None"
    assert version != "2099.2.2"  # the bundled yt-dlp was used
    assert not (updater.root / "active.json").exists()


def test_older_overlay_ignored(index, tmp_path: Path, isolated_home: Path) -> None:
    root, base = index
    _publish(root, base, "yt-dlp", "2000.1.1", _fake_ytdlp(tmp_path, "2000.1.1"))
    YtDlpUpdater(index_url=f"{base}/pypi").install()
    assert _run_activation(isolated_home).split()[0] == "None"


def test_install_deno_from_index(index, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, base = index
    tag = pypi.platform_wheel_tags()[0]
    exe = tools.EXE
    script = "#!/bin/sh\necho 'deno 9.9.9'\n"
    wheel = _wheel(
        tmp_path / f"deno-9.9.9-py3-none-{tag}.whl",
        {f"deno-9.9.9.data/scripts/deno{exe}": script, "deno/__init__.py": ""},
        executable={f"deno-9.9.9.data/scripts/deno{exe}"},
    )
    _publish(root, base, "deno", "9.9.9", wheel)
    package = tools.deno_package(index_url=f"{base}/pypi")
    installed = tools.install_package(package, dest=tmp_path / "bin")
    assert [p.name for p in installed] == [f"deno{exe}"]
    assert os.access(installed[0], os.X_OK)
    if sys.platform != "win32":
        assert (
            subprocess.run([str(installed[0])], capture_output=True, text=True).stdout.strip()
            == "deno 9.9.9"
        )


def test_install_ffmpeg_from_release(
    index, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    root, base = index
    from ryuk.core import dependencies

    monkeypatch.setattr(dependencies, "bundled_bin_dirs", lambda: [])  # ignore a dev's ./bin
    exe = tools.EXE
    plat = tools.ffmpeg_platform() if sys.platform != "darwin" else "linux64"
    if sys.platform == "darwin":  # exercise the Linux code path with POSIX names
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setattr(tools.platform, "machine", lambda: "x86_64")
    ext = "zip" if plat.startswith("win") else "tar.xz"
    asset = f"ffmpeg-n9.1-latest-{plat}-lgpl-9.1.{ext}"
    older = f"ffmpeg-n8.1-latest-{plat}-lgpl-8.1.{ext}"
    archive = root / asset
    members = {
        f"ffmpeg-n9.1-latest-{plat}-lgpl-9.1/bin/ffmpeg{exe}": b"#!/bin/sh\necho ok\n",
        f"ffmpeg-n9.1-latest-{plat}-lgpl-9.1/bin/ffprobe{exe}": b"#!/bin/sh\necho ok\n",
        "README.txt": b"readme",
    }
    if ext == "zip":
        with zipfile.ZipFile(archive, "w") as zf:
            for name, data in members.items():
                zf.writestr(name, data)
    else:
        with tarfile.open(archive, "w:xz") as tf:
            for name, data in members.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755
                tf.addfile(info, io.BytesIO(data))
    (root / "checksums.sha256").write_text(
        f"{_sha(archive)}  {asset}\n{'0' * 64}  {older}\n{'1' * 64}  ffmpeg-master-latest-{plat}-lgpl.{ext}\n"
    )
    (package,) = tools.ffmpeg_packages(release_url=base)
    assert package.version == "9.1"
    installed = tools.install_package(package)
    assert sorted(p.name for p in installed) == [f"ffmpeg{exe}", f"ffprobe{exe}"]
    # The dependency scanner now finds the per-user copy first.
    report = detect_dependencies()
    assert report.ffmpeg.path is not None and report.ffmpeg.path.parent == installed[0].parent


def test_install_ffmpeg_macos(
    index, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    """macOS builds: one zip per binary behind a 'latest' redirect, plus .sha256 files."""
    root, base = index
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(tools.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(tools, "EXE", "")
    build = root / "download" / "macos" / "arm64" / "1795207104_9.1"
    build.mkdir(parents=True)
    for binary in ("ffmpeg", "ffprobe"):
        archive = build / f"{binary}.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr(binary, b"#!/bin/sh\necho ok\n")
        (build / f"{binary}.zip.sha256").write_text(f"{_sha(archive)}  {binary}.zip\n")
        redirect = root / "redirect" / "latest" / "macos" / "arm64" / "release"
        redirect.mkdir(parents=True, exist_ok=True)
        (redirect / f"{binary}.zip.redirect").write_text(
            f"/download/macos/arm64/1795207104_9.1/{binary}.zip"
        )
    packages = tools.ffmpeg_packages(macos_url=f"{base}/redirect/latest")
    assert [(p.name, p.version) for p in packages] == [("ffmpeg", "9.1"), ("ffprobe", "9.1")]
    assert packages[0].url == f"{base}/download/macos/arm64/1795207104_9.1/ffmpeg.zip"
    installed = [p for pkg in packages for p in tools.install_package(pkg, dest=tmp_path / "bin")]
    assert sorted(p.name for p in installed) == ["ffmpeg", "ffprobe"]

    # A tampered checksum is refused before anything is installed.
    (build / "ffmpeg.zip.sha256").write_text("f" * 64)
    (bad, _) = tools.ffmpeg_packages(macos_url=f"{base}/redirect/latest")
    with pytest.raises(net.IntegrityError):
        tools.install_package(bad, dest=tmp_path / "bin2")
    assert not (tmp_path / "bin2" / "ffmpeg").exists()


def test_ffmpeg_missing_checksum(index, monkeypatch: pytest.MonkeyPatch) -> None:
    root, base = index
    monkeypatch.setattr(sys, "platform", "win32")
    (root / "checksums.sha256").write_text(f"{'a' * 64}  something-else.zip\n")
    with pytest.raises(tools.ToolInstallError):
        tools.ffmpeg_packages(release_url=base)


@pytest.mark.skipif(
    not os.environ.get("RYUK_NETWORK_TESTS"), reason="set RYUK_NETWORK_TESTS=1 to hit real PyPI"
)
def test_real_pypi(tmp_path: Path, isolated_home: Path) -> None:
    updater = YtDlpUpdater()
    check = updater.check()
    assert pypi.version_key(check.latest) >= (2025,)
    version = updater.install(check)
    assert _run_activation(isolated_home).split()[1] == version
    deno = tools.install_package(tools.deno_package(), dest=tmp_path / "bin")
    out = subprocess.run([str(deno[0]), "--version"], capture_output=True, text=True, check=True)
    assert out.stdout.startswith("deno ")
