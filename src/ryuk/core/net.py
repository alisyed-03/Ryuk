"""Minimal, dependency-free HTTPS helpers for updates and tool downloads.

* TLS is always verified: the OS trust store plus certifi's bundle.
* Downloads stream to a temporary file, enforce a size limit, verify a
  SHA-256 digest before the file is used, and can be cancelled.
* Only http(s) URLs are accepted.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import ssl
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from ryuk import __app_name__, __version__
from ryuk.core.errors import CancelledError, NetworkError, RyukError

log = logging.getLogger(__name__)

USER_AGENT = f"{__app_name__}/{__version__} (+https://github.com/alisyed-03/Ryuk)"
DownloadProgressFn = Callable[[int, int | None], None]  # downloaded, total


class IntegrityError(RyukError):
    user_message = "The downloaded file was corrupted or tampered with, so it wasn't installed."


def ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    try:
        import certifi

        ctx.load_verify_locations(certifi.where())
    except Exception:  # certifi is optional; the OS store is still used
        log.debug("certifi unavailable", exc_info=True)
    return ctx


def _check_url(url: str) -> None:
    if urlsplit(url).scheme not in ("https", "http"):
        raise ValueError(f"Refusing non-HTTP URL: {url}")


RETRIES = 3
RETRY_DELAY = 2.0  # seconds, doubled after each failed attempt


def _transient(exc: OSError) -> bool:
    """Timeouts, resets and 5xx/429 responses are worth retrying; 4xx are not."""
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code >= 500 or exc.code == 429
    return True


def _open(url: str, timeout: float) -> Any:
    _check_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    context = ssl_context() if url.startswith("https://") else None
    delay = RETRY_DELAY
    for attempt in range(1, RETRIES + 1):
        try:
            return urllib.request.urlopen(request, timeout=timeout, context=context)
        except OSError as exc:  # URLError/HTTPError/timeouts are OSError subclasses
            if attempt == RETRIES or not _transient(exc):
                raise NetworkError(detail=f"{url}: {exc}") from exc
            log.warning(
                "Attempt %d for %s failed (%s); retrying in %.0fs", attempt, url, exc, delay
            )
            time.sleep(delay)
            delay *= 2
    raise AssertionError("unreachable")


def resolve_url(url: str, timeout: float = 20.0) -> str:
    """Follow redirects and return the final URL without downloading the body."""
    with _open(url, timeout) as response:
        final = str(response.geturl())
    _check_url(final)
    return final


def get_json(url: str, timeout: float = 20.0, max_bytes: int = 10 * 1024 * 1024) -> Any:
    with _open(url, timeout) as response:
        data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise NetworkError(detail=f"Response from {url} is too large")
    try:
        return json.loads(data)
    except ValueError as exc:
        raise NetworkError(detail=f"Invalid JSON from {url}") from exc


def get_text(url: str, timeout: float = 20.0, max_bytes: int = 1024 * 1024) -> str:
    with _open(url, timeout) as response:
        return response.read(max_bytes).decode("utf-8", errors="replace")


def download(
    url: str,
    dest_dir: Path,
    *,
    sha256: str | None,
    max_bytes: int = 500 * 1024 * 1024,
    progress: DownloadProgressFn | None = None,
    cancel: threading.Event | None = None,
    timeout: float = 30.0,
) -> Path:
    """Download ``url`` into a new temp file in ``dest_dir`` and return its path.

    If ``sha256`` is given the digest is verified and the file deleted on
    mismatch. Callers that cannot obtain a digest must pass ``None``
    explicitly.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dest_dir, prefix=".download-", suffix=".part")
    tmp = Path(tmp_name)
    digest = hashlib.sha256()
    received = 0
    try:
        with os.fdopen(fd, "wb") as out, _open(url, timeout) as response:
            length = response.headers.get("Content-Length")
            total = int(length) if length and length.isdigit() else None
            if total is not None and total > max_bytes:
                raise NetworkError(detail=f"{url} is larger than the {max_bytes} byte limit")
            while chunk := response.read(256 * 1024):
                if cancel is not None and cancel.is_set():
                    raise CancelledError()
                received += len(chunk)
                if received > max_bytes:
                    raise NetworkError(detail=f"{url} exceeded the {max_bytes} byte limit")
                digest.update(chunk)
                out.write(chunk)
                if progress is not None:
                    progress(received, total)
        if sha256 is not None and digest.hexdigest().lower() != sha256.lower():
            raise IntegrityError(detail=f"SHA-256 mismatch for {url}")
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return tmp
