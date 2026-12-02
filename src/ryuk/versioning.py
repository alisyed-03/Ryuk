"""Version comparison helpers (stdlib only; safe to import before yt-dlp)."""

from __future__ import annotations

import re


def version_key(version: str) -> tuple[int, ...]:
    """Sort key for yt-dlp style versions (``2026.11.23`` / ``2026.11.23.1``).

    Non-numeric parts sort as 0, so pre-release tags never rank above releases.
    """
    return tuple(int(p) if p.isdigit() else 0 for p in re.split(r"[.\-+]", version))


def is_newer(candidate: str, current: str | None) -> bool:
    return current is None or version_key(candidate) > version_key(current)
