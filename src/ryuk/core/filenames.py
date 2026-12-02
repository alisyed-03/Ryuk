"""Safe file/folder names for anything Ryuk names itself.

yt-dlp sanitises the names it generates from templates; this module covers
names Ryuk builds directly (e.g. a playlist's folder). Rules follow the
strictest platform (Windows) so files stay portable.
"""

from __future__ import annotations

import re
import unicodedata

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


def safe_name(name: str, fallback: str = "Untitled", max_length: int = 100) -> str:
    """Return ``name`` made safe as a single path component on every OS."""
    text = unicodedata.normalize("NFC", name or "")
    text = _INVALID_CHARS.sub("_", text)
    text = re.sub(r"\s+", " ", text).strip().rstrip(". ")
    if len(text) > max_length:
        text = text[:max_length].rstrip(". ")
    if not text or text in {".", ".."}:
        text = fallback
    if text.split(".")[0].upper() in _RESERVED:
        text = f"_{text}"
    return text
