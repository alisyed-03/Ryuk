"""Application logging: rotating file in the per-user log dir + stderr."""

from __future__ import annotations

import logging
import logging.handlers
import os
import sys
from pathlib import Path

from ryuk.config.paths import log_dir

LOG_FILENAME = "ryuk.log"
_FORMAT = "%(asctime)s %(levelname)-7s %(threadName)s %(name)s: %(message)s"


def setup_logging(debug: bool | None = None) -> Path:
    """Configure root logging once and return the log file path.

    Debug output is enabled with ``debug=True`` or ``RYUK_DEBUG=1``.
    """
    if debug is None:
        debug = os.environ.get("RYUK_DEBUG", "").lower() in ("1", "true", "yes")
    level = logging.DEBUG if debug else logging.INFO
    log_path = log_dir() / LOG_FILENAME

    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    file_handler = logging.handlers.RotatingFileHandler(
        log_path, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(logging.Formatter(_FORMAT))
    root.addHandler(file_handler)

    # GUI builds on Windows have no console (sys.stderr is None).
    if sys.stderr is not None:
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(logging.Formatter(_FORMAT))
        stream.setLevel(level)
        root.addHandler(stream)

    logging.getLogger("ryuk.ytdlp").setLevel(logging.DEBUG if debug else logging.INFO)
    return log_path
