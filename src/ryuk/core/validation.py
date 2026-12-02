"""Input validation for user-supplied URLs and destination folders."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from ryuk.core.errors import InvalidDestinationError, InvalidUrlError

_ALLOWED_SCHEMES = frozenset({"http", "https"})
_PROXY_SCHEMES = frozenset({"http", "https", "socks4", "socks4a", "socks5", "socks5h"})
_MAX_URL_LENGTH = 4096
_URL_IN_TEXT_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


def normalize_url(raw: str) -> str:
    """Return a cleaned, validated URL or raise :class:`InvalidUrlError`.

    A missing scheme is tolerated (``youtube.com/watch?v=..`` becomes
    ``https://youtube.com/watch?v=..``) because users often copy URLs that way.
    Only http(s) is accepted: yt-dlp can also open ``file://`` and other
    schemes, which a GUI should never expose.
    """
    url = (raw or "").strip()
    if not url:
        raise InvalidUrlError("Paste a link to get started.")
    if len(url) > _MAX_URL_LENGTH:
        raise InvalidUrlError("That link is too long to be valid.")
    if any(ch.isspace() for ch in url):
        raise InvalidUrlError("A link can't contain spaces. Paste a single link.")

    if "://" not in url:
        url = f"https://{url}"

    parts = urlsplit(url)
    if parts.scheme.lower() not in _ALLOWED_SCHEMES:
        raise InvalidUrlError(f"Links starting with '{parts.scheme}://' aren't supported.")
    host = parts.hostname or ""
    if not host or ("." not in host and host != "localhost" and not _is_ip(host)):
        raise InvalidUrlError()
    return url


def _is_ip(host: str) -> bool:
    import ipaddress

    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def find_url_in_text(text: str) -> str | None:
    """Return the first valid http(s) URL found in arbitrary text (e.g. clipboard)."""
    for match in _URL_IN_TEXT_RE.finditer(text or ""):
        candidate = match.group(0).rstrip(".,;:!?)]}")
        try:
            return normalize_url(candidate)
        except InvalidUrlError:
            continue
    return None


def validate_destination(path: str | os.PathLike[str]) -> Path:
    """Ensure ``path`` is a usable download directory, creating it if needed."""
    raw = str(path).strip() if path is not None else ""
    if not raw:
        raise InvalidDestinationError("Choose a folder to save downloads to.")
    directory = Path(raw).expanduser()
    if directory.exists() and not directory.is_dir():
        raise InvalidDestinationError(f"'{directory}' is a file, not a folder.")
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise InvalidDestinationError(
            f"Couldn't create the folder '{directory}'.", detail=str(exc)
        ) from exc
    # os.access is unreliable on Windows ACLs; probe with a real temp file.
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".ryuk-write-test-"):
            pass
    except OSError as exc:
        raise InvalidDestinationError(
            f"Ryuk doesn't have permission to save files in '{directory}'.", detail=str(exc)
        ) from exc
    return directory.resolve()


def validate_proxy(raw: str) -> str:
    """Validate a proxy URL such as ``socks5://127.0.0.1:1080``. Empty means no proxy."""
    proxy = (raw or "").strip()
    if not proxy:
        return ""
    parts = urlsplit(proxy)
    if parts.scheme.lower() not in _PROXY_SCHEMES or not parts.hostname:
        raise ValueError(
            "Proxy must look like http://host:port or socks5://host:port "
            f"(supported: {', '.join(sorted(_PROXY_SCHEMES))})."
        )
    try:
        _ = parts.port  # raises ValueError for a malformed port
    except ValueError as exc:
        raise ValueError("Proxy port must be a number between 0 and 65535.") from exc
    return proxy
