# Changelog

All notable changes to Ryuk are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [1.0.2] — 2026-12-03

### Added
- GIFs from longer videos: when a video is over 10 seconds, choose the start and end time of the part (up to 10 seconds) to turn into a GIF.

### Changed
- Clicking **Download** now switches to the Downloads page, so it's clear the download started.

## [1.0.1] — 2026-12-02

### Fixed
- When the bundled FFmpeg can't be started, Ryuk falls back to another FFmpeg that works: one installed from the Components page, or one on the system PATH.
- When FFmpeg is installed but can't be started (for example because security software blocks it), downloads now say so and give the reason. Before, they wrongly said FFmpeg was missing.
- Other FFmpeg failures are no longer reported as "FFmpeg is missing".

## [1.0.0] — 2026-12-02

First public release.

### Downloading
- Paste or drag in a link from any of the 1,700+ sites yt-dlp supports. Ryuk detects the site offline and shows a preview (title, channel, length, thumbnail, resolutions).
- Video as MP4, MKV or WebM, from 360p to 4K or the best available. Audio as MP3, M4A, Opus, WAV, FLAC or the original stream.
- Local GIF maker for videos of 10 seconds or less (FFmpeg palette-optimised).
- Playlists and channels with per-item selection; files are numbered in their own folder.
- Subtitles, embedded or as separate files; embedded metadata and optional cover art.

### Queue and history
- Concurrent downloads (1–10) with live speed, size and ETA.
- Cancel, retry and resume from partial files.
- Searchable SQLite history with open, show in folder, copy link and download again.

### App
- Dark and light themes, a responsive layout and subtle animations.
- Clipboard link detection (offer only, never auto-download), drag and drop, and keyboard shortcuts (F1).
- Plain-language error messages for unsupported sites, DRM, geo-blocks, sign-in walls, unavailable media and network problems.
- Speed limit, proxy and use-sign-in-from-browser settings.

### Staying up to date
- In-app yt-dlp updater: verified PyPI wheels in a per-user overlay, falling back automatically to the bundled copy.
- FFmpeg and Deno detection, plus one-click, SHA-256-verified installs on Windows and Linux.

### Distribution
- Installers for every desktop OS, each with FFmpeg and Deno bundled:
  - Windows x64 and native ARM64 (Inno Setup, per user, no admin rights) plus portable zips.
  - macOS DMGs for Apple Silicon and Intel.
  - Linux `.deb` and AppImage for x64 and ARM64.
- Each package is smoke-tested in CI with a real download before it is published, with `SHA256SUMS.txt`.
- The FFmpeg installer follows the newest stable upstream series, and installs FFmpeg in the app on macOS too.
- `--self-test` and `--self-test-url` for checking a build.
