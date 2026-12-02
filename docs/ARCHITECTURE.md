# Ryuk — Architecture

Ryuk is a desktop front-end for [yt-dlp](https://github.com/yt-dlp/yt-dlp). It
lets non-technical users download video and audio from any site yt-dlp
supports, without a terminal, Python install, or manual dependency setup.

## 1. How yt-dlp is integrated

yt-dlp exposes a stable, documented embedding API (README, *"Embedding
yt-dlp"*). Ryuk uses **only** that public surface:

| Need | yt-dlp API used |
|------|-----------------|
| Inspect a URL (title, thumbnail, formats) | `YoutubeDL(params).extract_info(url, download=False)` + `sanitize_info()` |
| Download | `YoutubeDL(params).download([url])` |
| Progress | `progress_hooks` and `postprocessor_hooks` callbacks |
| Cancellation | raising `yt_dlp.utils.DownloadCancelled` from a progress hook |
| Logging | custom `logger` object (`debug` / `info` / `warning` / `error`) |
| Format choice | `format`, `format_sort`, `merge_output_format` params |
| Audio extraction | `FFmpegExtractAudio` post-processor |
| Subtitles | `writesubtitles`, `subtitleslangs`, `FFmpegEmbedSubtitle` |
| Site detection | `yt_dlp.extractor.gen_extractor_classes()` + `suitable(url)` |
| JS challenges | `js_runtimes={'deno': {'path': ...}}` |
| Binaries | `ffmpeg_location` |

We never patch or subclass extractors, so upgrading yt-dlp (including the
in-app updater planned for Phase 4) keeps working as upstream evolves.

### Why the Python API instead of spawning the `yt-dlp` executable?

* Structured data (dicts) instead of parsing console output.
* Progress arrives as typed numbers, not regex-scraped text.
* No subprocess means no shell-injection surface for user-supplied URLs.
* One process, one bundle for PyInstaller.

The trade-off — yt-dlp runs in our process — is handled by running every
yt-dlp call on a worker thread and constructing a **fresh `YoutubeDL`
instance per job** (instances are not thread-safe, but separate instances
are independent).

## 2. Layering

```
┌───────────────────────────────────────────────────────────┐
│ gui/        PySide6 widgets, windows, view logic           │
│             (only layer that imports Qt Widgets)          │
├───────────────────────────────────────────────────────────┤
│ gui/workers Qt bridge: QRunnable jobs on QThreadPool that  │
│             call core and emit Qt signals back to the UI   │
├───────────────────────────────────────────────────────────┤
│ core/       Pure Python, no Qt. Inspector, download engine,│
│             format selection, error translation, models,   │
│             validation, dependency discovery               │
├───────────────────────────────────────────────────────────┤
│ config/     Settings dataclass + JSON persistence, paths   │
│ utils/      Logging setup                                   │
└───────────────────────────────────────────────────────────┘
                 │
                 ▼
          yt-dlp  ·  FFmpeg  ·  Deno
```

Rules:

* `core` and `config` never import PySide6. They are unit-testable without a
  display and reusable for a future CLI or a different UI toolkit.
* Data crosses layer boundaries as **immutable dataclasses**
  (`MediaInfo`, `DownloadRequest`, `DownloadProgress`), never raw yt-dlp dicts.
* yt-dlp exceptions are translated into `RyukError` subclasses with a
  user-facing message at the core boundary (`core/errors.py`), so the GUI
  never shows a Python traceback.

## 3. Threading model

* The Qt main thread only renders and handles input.
* Each inspection or download is a `QRunnable` on a `QThreadPool`.
* `core/queue.py` owns scheduling (FIFO, concurrency limit, retry, cancel)
  but not execution: it receives a *runner* callable. The GUI's
  `QueueBridge` (`gui/services.py`) supplies a runner that starts a
  `DownloadWorker` on the pool, implements the queue's listener protocol and
  re-emits every change as a Qt signal. Tests use a plain-thread runner, so
  the scheduling logic is verified without Qt.
* Workers communicate back exclusively through Qt signals (queued
  connections), which are thread-safe by construction.
* Cancellation is cooperative: the UI sets a `threading.Event`; the progress
  hook checks it on every callback and raises `DownloadCancelled`.
* `.part` files are kept on cancel so a retry resumes (`continuedl=True`).

## 4. Format selection

The UI exposes intent (“MP4, up to 1080p”), and `core/formats.py` translates
it into yt-dlp parameters:

* Video: `format = bv*[height<=H]+ba/b[height<=H]/bv*+ba/b` (falls back to the
  best available if nothing that small exists), `format_sort` prefers the
  chosen container's native codecs, `merge_output_format` sets the container,
  and a remux post-processor normalises single-file results.
* Audio: `format = ba/b` + `FFmpegExtractAudio` to MP3 / M4A / WAV / Opus /
  FLAC, or *Original* to keep the source stream without re-encoding.
* Without FFmpeg, selectors degrade to pre-muxed single files and the UI warns.

## 5. Dependencies and packaging (Phase 4)

`core/dependencies.py` locates binaries in this order:

1. Bundled directory (`<app>/bin`, or `sys._MEIPASS/bin` inside PyInstaller).
2. Ryuk's per-user tools directory (where the updater installs binaries).
3. System `PATH`.

Windows builds ship as a PyInstaller **one-dir** bundle wrapped in an Inno
Setup installer, plus a portable zip. One-dir is used because it keeps
PySide6 (LGPLv3) as replaceable shared libraries, satisfying its relinking
requirement, and it starts faster than one-file.

yt-dlp updates: the bundled yt-dlp is the fallback; an updated copy of the
pure-Python `yt-dlp` wheel can be installed into the per-user data directory
and prepended to `sys.path` at startup, so users get extractor fixes without
reinstalling Ryuk.

### Licences

| Component | Licence | Obligation |
|-----------|---------|------------|
| Ryuk | MIT | — |
| yt-dlp | Unlicense | none |
| PySide6 / Qt | LGPLv3 | ship as shared libs, include licence, link source |
| FFmpeg | LGPL build preferred (GPL build if needed) | ship licence + source link; separate executable |
| Deno | MIT | include licence |

## 6. Security

* URLs are validated (http/https only) before reaching yt-dlp; `file://` and
  other schemes are rejected.
* No subprocess is spawned with user input; yt-dlp invokes FFmpeg with
  argument lists, not a shell.
* Output paths use yt-dlp's own filename sanitisation plus a byte-length cap;
  the destination directory is validated as writable.
* No credentials are stored. Cookie/browser-login support, if added, will
  read the user's browser on demand and never persist secrets.
* Ryuk does not implement or bundle DRM circumvention. yt-dlp's DRM
  detection surfaces as a clear “DRM-protected, cannot be downloaded” message.

## 7. Directory structure

```
Ryuk/
├── pyproject.toml            # metadata, dependencies, tool config
├── README.md
├── LICENSE
├── docs/
│   ├── ARCHITECTURE.md       # this file
│   └── ROADMAP.md
├── src/ryuk/
│   ├── __init__.py           # version
│   ├── __main__.py           # `python -m ryuk`
│   ├── app.py                # QApplication bootstrap
│   ├── core/
│   │   ├── models.py         # dataclasses shared across layers
│   │   ├── formats.py        # UI intent -> yt-dlp params
│   │   ├── inspector.py      # metadata extraction, site detection
│   │   ├── engine.py         # download execution, hooks, cancel
│   │   ├── errors.py         # yt-dlp exception -> friendly message
│   │   ├── validation.py     # URL / destination validation
│   │   ├── dependencies.py   # ffmpeg / deno discovery
│   │   ├── queue.py          # scheduling, concurrency, retry (runner injected)
│   │   ├── history.py        # SQLite download history
│   │   ├── playlist.py       # playlist -> per-item jobs
│   │   ├── options.py        # engine-wide advanced options
│   │   ├── gif.py            # local GIF creation (FFmpeg)
│   │   ├── filenames.py      # cross-platform safe names
│   │   ├── formatting.py     # human-readable sizes/durations
│   │   └── ytdl_logger.py    # yt-dlp logger -> logging bridge
│   ├── config/
│   │   ├── paths.py          # per-user config/data/log dirs
│   │   └── settings.py       # Settings dataclass + JSON store
│   ├── gui/
│   │   ├── main_window.py    # sidebar + stacked pages
│   │   ├── services.py       # AppServices, QueueBridge (queue <-> Qt signals)
│   │   ├── workers.py        # QRunnable jobs
│   │   ├── theme.py          # design tokens, dark/light QSS
│   │   ├── icons.py          # inline SVG icon set
│   │   ├── thumbnails.py     # async thumbnail loader + disk cache
│   │   ├── playlist_dialog.py
│   │   ├── pages/            # home, downloads, history, settings
│   │   └── widgets/          # sidebar, download card, common widgets
│   └── utils/
│       └── logging_setup.py
└── tests/
    ├── unit/                 # pure core/config tests
    ├── integration/          # real yt-dlp + ffmpeg against a local server
    └── gui/                  # pytest-qt smoke tests (offscreen)
```
