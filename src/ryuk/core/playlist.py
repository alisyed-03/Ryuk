"""Turn a playlist into download jobs.

Preferred: one job per selected entry, which gives per-item progress,
concurrency and retry. Some extractors return entries without a direct URL;
then the playlist is downloaded as a single job restricted with yt-dlp's
``playlist_items``.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from ryuk.core.errors import InvalidUrlError
from ryuk.core.filenames import safe_name
from ryuk.core.models import DownloadRequest, MediaInfo, PlaylistEntry
from ryuk.core.validation import normalize_url

ENTRY_TEMPLATE = "{index:03d} - %(title).150B [%(id)s].%(ext)s"


@dataclass(frozen=True, slots=True)
class PlannedJob:
    request: DownloadRequest
    title: str


def _entry_url(entry: PlaylistEntry) -> str | None:
    if not entry.url:
        return None
    try:
        return normalize_url(entry.url) if "://" in entry.url else None
    except InvalidUrlError:
        return None


def plan_playlist(
    info: MediaInfo,
    base: DownloadRequest,
    selected: Iterable[int] | None = None,
) -> list[PlannedJob]:
    """Create jobs for the selected entry indices (1-based); ``None`` selects all."""
    if not info.is_playlist:
        raise ValueError("plan_playlist requires playlist MediaInfo")
    wanted = set(selected) if selected is not None else {e.index for e in info.entries}
    entries = [e for e in info.entries if e.index in wanted]
    if not entries:
        return []

    folder = base.destination / safe_name(info.title, fallback="Playlist")
    urls = [_entry_url(e) for e in entries]

    if all(urls):
        return [
            PlannedJob(
                request=replace(
                    base,
                    url=url,
                    destination=folder,
                    is_playlist=False,
                    playlist_items=None,
                    filename_template=ENTRY_TEMPLATE.format(index=entry.index),
                ),
                title=entry.title,
            )
            for entry, url in zip(entries, urls, strict=True)
            if url
        ]

    items = ",".join(str(e.index) for e in sorted(entries, key=lambda e: e.index))
    all_selected = len(entries) == len(info.entries)
    return [
        PlannedJob(
            request=replace(
                base,
                url=info.url,
                is_playlist=True,
                playlist_items=None if all_selected else items,
            ),
            title=info.title,
        )
    ]
