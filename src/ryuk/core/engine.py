"""Execute downloads through yt-dlp's Python API.

:class:`DownloadEngine` is synchronous and Qt-free: callers run it on a worker
thread, pass a progress callback, and signal cancellation through a
:class:`threading.Event`. A new ``YoutubeDL`` instance is created per job so
concurrent jobs never share mutable yt-dlp state.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import yt_dlp
from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
from yt_dlp.utils import DownloadCancelled

from ryuk.core.dependencies import (
    DependencyReport,
    detect_dependencies,
    start_error,
    ytdlp_dependency_params,
)
from ryuk.core.errors import (
    CancelledError,
    FFmpegUnusableError,
    RyukError,
    translate_exception,
    translate_message,
)
from ryuk.core.formats import build_format_params, output_template
from ryuk.core.gif import GifError, GifTooLongError, create_gif
from ryuk.core.models import (
    AudioCodec,
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    DownloadStatus,
    MediaKind,
)
from ryuk.core.options import EngineOptions
from ryuk.core.validation import normalize_url, validate_destination
from ryuk.core.ytdl_logger import YtdlLogger

log = logging.getLogger(__name__)

ProgressCallback = Callable[[DownloadProgress], None]

_POSTPROCESSOR_LABELS: dict[str, str] = {
    "Merger": "Merging video and audio…",
    "FFmpegMerger": "Merging video and audio…",
    "ExtractAudio": "Converting audio…",
    "FFmpegExtractAudio": "Converting audio…",
    "VideoRemuxer": "Finalizing file…",
    "FFmpegVideoRemuxer": "Finalizing file…",
    "EmbedSubtitle": "Embedding subtitles…",
    "FFmpegEmbedSubtitle": "Embedding subtitles…",
}

_MIN_EMIT_INTERVAL = 0.1  # seconds; yt-dlp may call hooks hundreds of times per second


class _JobState:
    """Mutable per-job state shared by the yt-dlp hook callbacks."""

    def __init__(self, callback: ProgressCallback, cancel_event: threading.Event) -> None:
        self.callback = callback
        self.cancel_event = cancel_event
        self.files: list[Path] = []
        self._last_emit = 0.0
        self._last_progress: DownloadProgress | None = None

    def check_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise DownloadCancelled()

    def emit(self, progress: DownloadProgress, force: bool = False) -> None:
        if progress == self._last_progress:
            return
        now = time.monotonic()
        last_status = self._last_progress.status if self._last_progress else None
        status_changed = progress.status is not last_status
        if not (force or status_changed) and now - self._last_emit < _MIN_EMIT_INTERVAL:
            return
        self._last_emit = now
        self._last_progress = progress
        try:
            self.callback(progress)
        except Exception:  # a UI bug must never abort a download
            log.exception("Progress callback raised")


def _playlist_position(info: Mapping[str, Any]) -> tuple[int | None, int | None]:
    index = info.get("playlist_autonumber") or info.get("playlist_index")
    count = info.get("n_entries") or info.get("playlist_count")
    return (int(index) if index else None, int(count) if count else None)


class DownloadEngine:
    def __init__(
        self,
        dependencies: DependencyReport | None = None,
        extra_params: Mapping[str, Any] | None = None,
        options: EngineOptions | None = None,
    ) -> None:
        self._deps = dependencies
        self._extra_params = dict(extra_params or {})
        self.options = options or EngineOptions()

    @property
    def dependencies(self) -> DependencyReport:
        if self._deps is None:
            self._deps = detect_dependencies()
        return self._deps

    def build_params(
        self, request: DownloadRequest, state: _JobState, logger: YtdlLogger
    ) -> dict[str, Any]:
        destination = validate_destination(request.destination)
        params: dict[str, Any] = {
            "quiet": True,
            "no_color": True,
            "noprogress": True,
            "consoletitle": False,
            "logger": logger,
            "paths": {"home": str(destination)},
            "outtmpl": {"default": output_template(request)},
            "windowsfilenames": True,  # portable names even when saved on Linux/macOS
            "noplaylist": not request.is_playlist,
            **({"playlist_items": request.playlist_items} if request.playlist_items else {}),
            "ignoreerrors": "only_download" if request.is_playlist else False,
            "continuedl": True,  # resume .part files after cancel/retry
            "retries": 10,
            "fragment_retries": 10,
            "concurrent_fragment_downloads": 4,
            "progress_hooks": [lambda d: self._on_progress(d, state)],
            "postprocessor_hooks": [lambda d: self._on_postprocess(d, state)],
            "post_hooks": [lambda path: state.files.append(Path(path))],
            **ytdlp_dependency_params(self.dependencies),
            **self.options.ytdlp_params(),
            **build_format_params(request, can_merge=self.dependencies.can_merge),
            **self._extra_params,
        }
        audio_original = (
            request.kind is MediaKind.AUDIO and request.audio_codec is AudioCodec.ORIGINAL
        )
        params["postprocessors"] = [
            *params.get("postprocessors", []),
            *self.options.postprocessors(self.dependencies.can_merge, audio_original),
        ]
        return params

    @staticmethod
    def _on_progress(d: Mapping[str, Any], state: _JobState) -> None:
        state.check_cancelled()
        info = d.get("info_dict") or {}
        index, count = _playlist_position(info)
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            state.emit(
                DownloadProgress(
                    status=DownloadStatus.DOWNLOADING,
                    downloaded_bytes=int(d.get("downloaded_bytes") or 0),
                    total_bytes=int(total) if total else None,
                    speed_bps=d.get("speed"),
                    eta_seconds=d.get("eta"),
                    filename=d.get("filename"),
                    title=info.get("title"),
                    playlist_index=index,
                    playlist_count=count,
                )
            )
        elif status == "finished":
            total = d.get("total_bytes") or d.get("downloaded_bytes")
            state.emit(
                DownloadProgress(
                    status=DownloadStatus.DOWNLOADING,
                    downloaded_bytes=int(total or 0),
                    total_bytes=int(total) if total else None,
                    filename=d.get("filename"),
                    title=info.get("title"),
                    playlist_index=index,
                    playlist_count=count,
                ),
                force=True,
            )

    @staticmethod
    def _on_postprocess(d: Mapping[str, Any], state: _JobState) -> None:
        if d.get("status") != "started":
            return
        state.check_cancelled()
        name = str(d.get("postprocessor") or "")
        label = _POSTPROCESSOR_LABELS.get(name)
        if label is None:
            return  # MoveFiles, metadata etc. are too quick to be worth showing
        info = d.get("info_dict") or {}
        index, count = _playlist_position(info)
        state.emit(
            DownloadProgress(
                status=DownloadStatus.PROCESSING,
                title=info.get("title"),
                playlist_index=index,
                playlist_count=count,
                message=label,
            ),
            force=True,
        )

    def download(
        self,
        request: DownloadRequest,
        on_progress: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> DownloadResult:
        """Run ``request`` to completion. Never raises; failures are returned in the result."""
        cancel_event = cancel_event or threading.Event()
        state = _JobState(on_progress or (lambda _p: None), cancel_event)
        logger = YtdlLogger("download")
        state.emit(
            DownloadProgress(status=DownloadStatus.STARTING, message="Starting…"), force=True
        )

        try:
            url = normalize_url(request.url)
            state.check_cancelled()
            params = self.build_params(request, state, logger)
            with yt_dlp.YoutubeDL(params) as ydl:
                self._check_ffmpeg_runs(ydl)
                retcode = ydl.download([url])
        except Exception as exc:
            err = translate_exception(exc)
            if isinstance(err, CancelledError) or cancel_event.is_set():
                log.info("Download cancelled: %s", request.url)
                return self._finish(state, DownloadStatus.CANCELLED, CancelledError())
            if type(err) is RyukError and logger.last_error:
                err = translate_message(logger.last_error)
            log.warning("Download failed: %s (%s)", request.url, err.detail)
            return self._finish(state, DownloadStatus.FAILED, err)

        files = tuple(dict.fromkeys(state.files))  # de-duplicate, keep order
        if retcode != 0 and not files:
            err = translate_message(logger.last_error or "Download failed.")
            return self._finish(state, DownloadStatus.FAILED, err)

        partial = retcode != 0  # playlist where some entries failed
        notes: list[str] = []
        if request.make_gif and request.kind is MediaKind.VIDEO:
            try:
                gifs, gif_notes = self._make_gifs(files, state)
            except CancelledError:
                log.info("GIF creation cancelled: %s", request.url)
                return self._finish(state, DownloadStatus.CANCELLED, CancelledError())
            files = (*files, *gifs)
            notes.extend(gif_notes)

        message = "Some items couldn't be downloaded." if partial else "Download complete."
        if notes:
            message = f"{message} {' '.join(dict.fromkeys(notes))}"
        state.emit(DownloadProgress(status=DownloadStatus.COMPLETED, message=message), force=True)
        return DownloadResult(
            status=DownloadStatus.COMPLETED,
            files=files,
            error=translate_message(logger.last_error).user_message
            if partial and logger.last_error
            else None,
            extra={"notes": notes} if notes else {},
        )

    def _check_ffmpeg_runs(self, ydl: yt_dlp.YoutubeDL) -> None:
        """Fail clearly if FFmpeg exists but yt-dlp can't run it.

        Otherwise yt-dlp reports "ffmpeg is not installed" midway through,
        which is misleading when the file is right there.
        """
        deps = self.dependencies
        if not deps.can_merge or FFmpegPostProcessor(ydl).available:
            return
        assert deps.ffmpeg.path is not None
        reason = start_error(deps.ffmpeg.path) or "yt-dlp couldn't read its version"
        log.warning("FFmpeg at %s can't be used: %s", deps.ffmpeg.path, reason)
        raise FFmpegUnusableError.with_reason(reason)

    def _make_gifs(self, files: tuple[Path, ...], state: _JobState) -> tuple[list[Path], list[str]]:
        """Create GIFs for downloaded videos that are short enough.

        GIF problems never fail the download itself; they are reported as notes.
        Cancellation propagates as :class:`CancelledError`.
        """
        deps = self.dependencies
        gifs: list[Path] = []
        notes: list[str] = []
        for video in files:
            if video.suffix.lower() == ".gif":
                continue
            state.emit(
                DownloadProgress(status=DownloadStatus.PROCESSING, message="Creating GIF…"),
                force=True,
            )
            try:
                gifs.append(
                    create_gif(
                        video,
                        ffmpeg=deps.ffmpeg.path,
                        ffprobe=deps.ffprobe.path,
                        cancel_event=state.cancel_event,
                    )
                )
            except GifTooLongError as exc:
                notes.append(f"No GIF made: {exc.user_message}")
            except CancelledError:
                raise
            except (GifError, RyukError) as exc:
                log.warning("GIF creation failed for %s: %s", video, exc.detail)
                notes.append(exc.user_message)
        if gifs:
            notes.insert(0, "GIF created.")
        return gifs, notes

    @staticmethod
    def _finish(state: _JobState, status: DownloadStatus, err: RyukError) -> DownloadResult:
        state.emit(DownloadProgress(status=status, message=err.user_message), force=True)
        return DownloadResult(
            status=status,
            files=tuple(dict.fromkeys(state.files)),
            error=err.user_message,
            extra={"detail": err.detail},
        )
