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
in-app updater) keeps working as upstream evolves.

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

## 5. Dependencies, updates and packaging

### Finding binaries

`core/dependencies.py` locates FFmpeg, ffprobe and Deno in this order:

1. Bundled directory (`sys._MEIPASS/bin` inside PyInstaller, `<exe>/bin`, or `<repo>/bin` from source).
2. Ryuk's per-user tools directory (`<data_dir>/bin`, where the in-app installer puts them).
3. System `PATH`.

### Installing missing tools (`core/tools.py`)

Settings → Components can install a missing (or reinstall a broken) tool
without admin rights:

| Tool | Source | Verification |
|------|--------|--------------|
| Deno | official `deno` platform wheel on PyPI | PyPI's published SHA-256 |
| FFmpeg + ffprobe | BtbN LGPL builds (Windows/Linux, x64/arm64) | release `checksums.sha256` |

Archives are downloaded to a temp file (`core/net.py`: TLS always verified,
size-capped, cancellable), hashed, then extracted by `core/archives.py`,
which rejects absolute paths and `..` and skips links. Only the
named executables are kept. On macOS the user is pointed to `brew install ffmpeg`.

### Updating yt-dlp without reinstalling (`core/updater.py`, `bootstrap.py`)

Extractors break as sites change, so yt-dlp must be updatable on its own:

1. `YtDlpUpdater.check()` asks PyPI's JSON API for the latest `yt-dlp`.
2. `install()` downloads the pure-Python wheel and the `yt-dlp-ejs` version it
   pins, verifies both digests, extracts only `yt_dlp/`, `yt_dlp_ejs/` and
   their `.dist-info` into `<data_dir>/ytdlp-overlay/<version>/`, then
   atomically writes `active.json`. Older overlays are pruned.
3. On the next start, `ryuk.bootstrap.activate_overlay()` runs **before any
   module imports yt-dlp** and prepends the overlay to `sys.path` if it is
   complete and newer than the bundled copy. If importing it fails, Ryuk
   removes it from `sys.path`, deletes the pointer and falls back to the
   bundled yt-dlp, so a bad update can't stop the app from starting.

### Packaging

`ryuk.spec` builds a PyInstaller **one-dir** bundle. It includes yt-dlp's
metadata (so the updater can compare versions), `yt_dlp_ejs` data, the app
icon, licences and `bin/` (filled by `scripts/fetch_binaries.py`). It leaves
out unused Qt modules (Quick/QML/PDF). One-dir keeps PySide6 (LGPLv3) as
replaceable shared libraries and starts faster than one-file.

* `scripts/build.py` fetches binaries, writes Windows version info, runs
  PyInstaller and zips the portable build.
* `installer/ryuk.iss` (Inno Setup) builds a per-user installer that needs
  no admin rights.
* `Ryuk --self-test` checks yt-dlp, the extractor count, the bundled tools and
  that the main window builds. `--self-test-url URL` also downloads URL as
  MKV + GIF and MP3.

### CI (`.github/workflows/`)

* `ci.yml`: ruff, ruff format, mypy, then the full pytest suite (unit,
  integration against a local media server, offscreen GUI) on Windows, macOS
  and Linux, with Python 3.10 and 3.13.
* `release.yml`: on a `v*` tag, builds on Windows and self-tests the frozen
  `Ryuk.exe`, including a real download through the bundled FFmpeg. It then
  builds the installer and attaches the installer and portable zip to a
  draft GitHub Release.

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
│   ├── app.py                # entry point, CLI flags, --self-test
│   ├── bootstrap.py          # activates the yt-dlp update overlay (before import)
│   ├── versioning.py         # version comparison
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
│   │   ├── ytdl_logger.py    # yt-dlp logger -> logging bridge
│   │   ├── net.py            # verified HTTPS downloads
│   │   ├── pypi.py           # PyPI JSON API wheel lookup
│   │   ├── archives.py       # safe zip/tar extraction
│   │   ├── updater.py        # yt-dlp overlay updater
│   │   └── tools.py          # FFmpeg / Deno installer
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
│   │   ├── pages/            # home, downloads, history, settings, components
│   │   └── widgets/          # sidebar, download card, common widgets
│   ├── assets/               # app icon (png/ico)
│   └── utils/
│       └── logging_setup.py
├── scripts/                  # build.py, fetch_binaries.py, make_icon.py
├── ryuk.spec                 # PyInstaller spec
├── installer/ryuk.iss        # Inno Setup script
├── .github/workflows/        # ci.yml, release.yml
└── tests/
    ├── unit/                 # pure core/config tests
    ├── integration/          # real yt-dlp + ffmpeg against a local server
    └── gui/                  # pytest-qt smoke tests (offscreen)
```
