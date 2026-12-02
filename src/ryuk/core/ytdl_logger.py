"""Bridge yt-dlp's logger protocol onto :mod:`logging`.

yt-dlp calls ``debug``/``info``/``warning``/``error`` on the object passed as
the ``logger`` param. We forward everything to the ``ryuk.ytdlp`` logger and
remember the last error so it can be shown to the user if the job fails
without a structured exception.
"""

from __future__ import annotations

import logging

from ryuk.core.errors import clean_message

_log = logging.getLogger("ryuk.ytdlp")


class YtdlLogger:
    def __init__(self, job_label: str = "") -> None:
        self._prefix = f"[{job_label}] " if job_label else ""
        self.last_error: str | None = None
        self.warnings: list[str] = []

    def debug(self, msg: str) -> None:
        # yt-dlp routes both debug and regular screen output through debug();
        # screen output is not prefixed with "[debug] ".
        if msg.startswith("[debug] "):
            _log.debug("%s%s", self._prefix, msg)
        else:
            self.info(msg)

    def info(self, msg: str) -> None:
        _log.info("%s%s", self._prefix, msg)

    def warning(self, msg: str) -> None:
        cleaned = clean_message(msg.removeprefix("WARNING:").strip())
        self.warnings.append(cleaned)
        _log.warning("%s%s", self._prefix, cleaned)

    def error(self, msg: str) -> None:
        self.last_error = msg
        _log.error("%s%s", self._prefix, clean_message(msg))
