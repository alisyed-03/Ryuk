"""Asynchronous thumbnail loading with an on-disk HTTP cache."""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkDiskCache,
    QNetworkReply,
    QNetworkRequest,
)

from ryuk import __app_name__, __version__
from ryuk.config.paths import cache_dir

log = logging.getLogger(__name__)

_MAX_BYTES = 8 * 1024 * 1024  # refuse absurdly large "thumbnails"


class ThumbnailLoader(QObject):
    """Fetch images by URL. Emits ``loaded(url, pixmap)``; failures emit a null pixmap."""

    loaded = Signal(str, QPixmap)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._nam = QNetworkAccessManager(self)
        cache = QNetworkDiskCache(self)
        cache.setCacheDirectory(str(cache_dir() / "thumbnails"))
        cache.setMaximumCacheSize(100 * 1024 * 1024)
        self._nam.setCache(cache)
        self._memory: dict[str, QPixmap] = {}
        self._pending: set[str] = set()

    def request(self, url: str | None) -> None:
        if not url or urlsplit(url).scheme not in ("http", "https"):
            return
        if url in self._memory:
            self.loaded.emit(url, self._memory[url])
            return
        if url in self._pending:
            return
        self._pending.add(url)
        req = QNetworkRequest(QUrl(url))
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, f"{__app_name__}/{__version__}")
        req.setAttribute(
            QNetworkRequest.Attribute.CacheLoadControlAttribute,
            QNetworkRequest.CacheLoadControl.PreferCache,
        )
        req.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
        )
        req.setTransferTimeout(15_000)
        reply = self._nam.get(req)
        reply.finished.connect(lambda: self._on_finished(url, reply))

    def _on_finished(self, url: str, reply: QNetworkReply) -> None:
        self._pending.discard(url)
        pixmap = QPixmap()
        if reply.error() == QNetworkReply.NetworkError.NoError:
            data = reply.read(_MAX_BYTES)
            if not pixmap.loadFromData(data):
                log.debug("Unrecognised thumbnail data from %s", url)
        else:
            log.debug("Thumbnail failed %s: %s", url, reply.errorString())
        reply.deleteLater()
        if not pixmap.isNull():
            if len(self._memory) > 200:
                self._memory.pop(next(iter(self._memory)))
            self._memory[url] = pixmap
        self.loaded.emit(url, pixmap)
