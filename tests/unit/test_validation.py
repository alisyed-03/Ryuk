from __future__ import annotations

import sys
from pathlib import Path

import pytest

from ryuk.core.errors import InvalidDestinationError, InvalidUrlError
from ryuk.core.validation import find_url_in_text, normalize_url, validate_destination


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://www.youtube.com/watch?v=abc", "https://www.youtube.com/watch?v=abc"),
        ("  http://vimeo.com/123  ", "http://vimeo.com/123"),
        ("youtube.com/watch?v=abc", "https://youtube.com/watch?v=abc"),
        ("http://127.0.0.1:8000/a.mp4", "http://127.0.0.1:8000/a.mp4"),
        ("http://localhost/a.mp4", "http://localhost/a.mp4"),
    ],
)
def test_normalize_url_accepts(raw: str, expected: str) -> None:
    assert normalize_url(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "file:///etc/passwd",
        "ftp://example.com/x",
        "javascript:alert(1)",
        "https://",
        "not a url",
        "https://exa mple.com",
        "https://nohost",
        "https://example.com/" + "a" * 5000,
    ],
)
def test_normalize_url_rejects(raw: str) -> None:
    with pytest.raises(InvalidUrlError) as exc_info:
        normalize_url(raw)
    assert exc_info.value.user_message


def test_find_url_in_text() -> None:
    text = "check this out: https://youtu.be/xyz123, so good!"
    assert find_url_in_text(text) == "https://youtu.be/xyz123"
    assert find_url_in_text("no links here") is None
    assert find_url_in_text("") is None


def test_validate_destination_creates_folder(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b"
    assert validate_destination(target) == target.resolve()
    assert target.is_dir()
    assert not list(target.iterdir()), "write probe must clean up after itself"


def test_validate_destination_rejects_file(tmp_path: Path) -> None:
    f = tmp_path / "file.txt"
    f.write_text("x")
    with pytest.raises(InvalidDestinationError):
        validate_destination(f)


def test_validate_destination_rejects_empty() -> None:
    with pytest.raises(InvalidDestinationError):
        validate_destination("")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_validate_destination_rejects_readonly(tmp_path: Path) -> None:
    import os

    if os.geteuid() == 0:
        pytest.skip("root bypasses permission checks")
    ro = tmp_path / "ro"
    ro.mkdir(mode=0o500)
    with pytest.raises(InvalidDestinationError):
        validate_destination(ro)
