from __future__ import annotations

from pathlib import Path

import pytest

from ryuk.core.filenames import safe_name
from ryuk.core.models import DownloadRequest, MediaInfo, PlaylistEntry
from ryuk.core.playlist import plan_playlist

BASE = DownloadRequest(url="https://example.com/pl", destination=Path("/dl"))


def _info(entries) -> MediaInfo:
    return MediaInfo(
        url="https://example.com/pl",
        title='My: "Mix"?',
        extractor="X",
        webpage_url="u",
        is_playlist=True,
        entries=tuple(entries),
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('My: "Mix"?', "My_ _Mix__"),
        ("  spaced   out  ", "spaced out"),
        ("trailing dots...", "trailing dots"),
        ("CON", "_CON"),
        ("nul.txt", "_nul.txt"),
        ("", "Untitled"),
        ("..", "Untitled"),
        ("a/b\\c", "a_b_c"),
        ("x" * 300, "x" * 100),
    ],
)
def test_safe_name(raw: str, expected: str) -> None:
    assert safe_name(raw) == expected


def test_plan_per_entry_jobs() -> None:
    info = _info(PlaylistEntry(i, f"T{i}", f"https://example.com/v{i}") for i in range(1, 5))
    jobs = plan_playlist(info, BASE, selected=[1, 3])
    assert [j.title for j in jobs] == ["T1", "T3"]
    req = jobs[1].request
    assert req.url == "https://example.com/v3"
    assert req.destination == Path("/dl") / "My_ _Mix__"
    assert req.filename_template.startswith("003 - ")
    assert not req.is_playlist


def test_plan_falls_back_to_single_job_when_urls_missing() -> None:
    info = _info(
        [PlaylistEntry(1, "A", "id-only"), PlaylistEntry(2, "B", None), PlaylistEntry(3, "C", None)]
    )
    (job,) = plan_playlist(info, BASE, selected=[3, 1])
    assert job.request.is_playlist
    assert job.request.playlist_items == "1,3"
    (all_job,) = plan_playlist(info, BASE)
    assert all_job.request.playlist_items is None


def test_plan_nothing_selected() -> None:
    info = _info([PlaylistEntry(1, "A", "https://e.com/a")])
    assert plan_playlist(info, BASE, selected=[]) == []


def test_plan_requires_playlist() -> None:
    with pytest.raises(ValueError):
        plan_playlist(MediaInfo(url="u", title="t", extractor="x", webpage_url="u"), BASE)
