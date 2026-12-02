# Roadmap

Each phase must be working and tested before the next begins.

## Phase 1 — Functional MVP ✅
- [x] Project skeleton, `pyproject.toml`, layered package layout
- [x] URL validation and site detection
- [x] Metadata inspection on a background thread (title, uploader, duration, resolutions)
- [x] Video (MP4 / WebM / MKV) and audio (MP3 / M4A / WAV / Opus / FLAC / original) modes
- [x] Quality presets (Best, 4K, 1440p, 1080p, 720p, 480p, 360p), filtered to what the media offers
- [x] Destination picker with writability check, remembered in settings
- [x] Working downloads with progress bar, speed, size, ETA, cancel
- [x] Friendly error messages for unsupported sites, DRM, geo-blocks, network, missing FFmpeg
- [x] Persistent JSON settings, rotating log file
- [x] GIF creation for videos ≤ 10 seconds (local FFmpeg, palette-optimised)
- [x] Unit, integration (local HTTP server) and GUI smoke tests

## Phase 2 — Modern GUI & progress ✅
- [x] Sidebar navigation (Home / Downloads / History / Settings), stacked pages
- [x] Dark (default) and light QSS themes, typography, spacing system
- [x] Media preview card with async thumbnail loading
- [x] Per-download progress cards with state colours and subtle animations
- [x] Responsive layout behaviour on resize

## Phase 3 — Queue, concurrency, playlists, history ✅
- [x] `DownloadQueue` service with configurable concurrency (QThreadPool)
- [x] Retry, cancel and resume (`.part` continuation)
- [x] Playlist expansion with per-entry selection
- [x] SQLite download history with search and “open folder”
- [x] Subtitle downloads (language picker, embed or sidecar)
- [x] Clipboard URL detection
- [x] Advanced settings (filename template, rate limit, proxy, cookies-from-browser)

## Phase 4 — Dependencies, packaging, CI ✅
- [x] Dependency manager: detect / download FFmpeg and Deno into the tools dir (SHA-256 verified)
- [x] In-app yt-dlp updater (per-user wheel overlay, activated before yt-dlp is imported)
- [x] PyInstaller one-dir spec, Inno Setup installer, portable zip, app icon
- [x] Frozen-app self-test (`--self-test [--self-test-url URL]`)
- [x] GitHub Actions: lint + tests on Windows/Linux/macOS, tagged release builds
- [x] Installers for Windows x64/ARM64, macOS arm64/x64 (DMG) and Linux x64/arm64 (deb, AppImage)

## Phase 5 — Polish & release ✅
- [x] UI polish pass, keyboard shortcuts (F1 list), drag-and-drop links, accessible names
- [x] Performance: debounced site detection with background regex warm-up, thumbnail disk cache
- [x] User guide, screenshots, contributing guide, changelog
- [ ] v1.0.0 release: push tag `v1.0.0` to run the release workflow and review the draft release

## Ideas after 1.0
- Code-signed Windows builds (removes the SmartScreen warning)
- Scheduled downloads and a "watch this channel" mode
- Translations
