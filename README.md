# Ryuk

A modern, open-source desktop media downloader powered by [yt-dlp](https://github.com/yt-dlp/yt-dlp).
Paste a link from any site yt-dlp supports and download video or audio. No terminal and no Python install needed.

> **Status:** Phase 1 (functional MVP) is complete. See [docs/ROADMAP.md](docs/ROADMAP.md).

## Features (so far)

- Paste a link, and Ryuk detects the site and fetches the title, uploader, length and available resolutions
- Video as **MP4 / MKV / WebM** with quality presets (Best, 4K, 1440p, 1080p, 720p, 480p, 360p)
- Audio as **MP3 / M4A / Opus / WAV / FLAC**, or keep the original stream
- **GIF maker:** automatically turns videos of 10 seconds or less into a high-quality GIF, locally with FFmpeg
- Live progress with percentage, size, speed and time left
- Cancel at any time and resume later from the partial file
- Plain-language error messages (unsupported site, DRM, geo-blocked, sign-in required, offline…)
- Settings and window layout are remembered

## Running from source

Requires Python 3.10+ and FFmpeg on your `PATH` (or in a `bin/` folder at the repo root).

```bash
pip install -e ".[dev]"
```

```bash
ryuk
```

or `python -m ryuk`. Set `RYUK_DEBUG=1` for verbose logs.

## Tests

```bash
pytest
```

The integration and GUI tests generate media with FFmpeg and serve it from a local HTTP server, so the whole
download pipeline (yt-dlp extraction → download → FFmpeg merge/convert → GIF) is exercised without internet access.

## Architecture

The GUI (PySide6), the download core (pure Python, no Qt) and the configuration are kept in separate layers. yt-dlp is used only
through its public embedding API. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Legal

Ryuk is a front-end for yt-dlp and does not circumvent DRM. Only download media you have the right to download, and
respect each site's terms of service.

Licensed under the MIT License. Third-party components keep their own licences (yt-dlp: Unlicense, Qt/PySide6: LGPLv3,
FFmpeg: LGPL/GPL, Deno: MIT).
