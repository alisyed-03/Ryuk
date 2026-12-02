<p align="center">
  <img src="src/ryuk/assets/ryuk.png" width="96" alt="Ryuk icon">
</p>

<h1 align="center">Ryuk</h1>

<p align="center">
  A modern, open-source desktop media downloader powered by <a href="https://github.com/yt-dlp/yt-dlp">yt-dlp</a>.<br>
  Paste a link from any of 1,700+ supported sites and get video, audio or a GIF. No terminal, no Python, no setup.
</p>

<p align="center">
  <img src="docs/images/home-dark.png" width="820" alt="Ryuk home screen in dark mode">
</p>

## Features

**Downloading**
- Paste (or drag in) a link. Ryuk detects the site and shows the title, channel, length, thumbnail and available resolutions.
- Video as **MP4, MKV or WebM** from 360p up to **4K**, or the best available.
- Audio as **MP3, M4A, Opus, WAV or FLAC**, or the original stream without re-encoding.
- **GIF maker:** videos of 10 seconds or less can also be turned into a high-quality GIF on your computer with FFmpeg.
- **Playlists and channels:** pick exactly which items to download; files are numbered in their own folder.
- **Subtitles:** pick a language and embed it in the video or save it alongside.
- Embedded metadata and optional cover art.

**Queue and history**
- Download several items at once (1–10 at a time) with live speed, size and time left.
- Cancel, retry and **resume** interrupted downloads from the partial file.
- Searchable history: open the file, show it in its folder, copy the link or download again.

**Comfort**
- Notices links you copy and offers to fetch them (never automatically).
- Dark mode by default and a light mode, with a responsive layout that adapts to narrow windows.
- Keyboard shortcuts throughout (press **F1** in the app).
- Plain-language error messages for unsupported sites, DRM, geo-blocks, sign-in walls, private videos and network problems.

**Stays working**
- **Update yt-dlp from inside the app**, so you get fixes for sites that changed without reinstalling Ryuk.
- Finds FFmpeg and Deno automatically and can install them for you, checking each download's SHA-256.
- Optional speed limit, proxy and "use sign-in from my browser" for media you can already watch.

| Downloads | History | Light mode |
|---|---|---|
| ![Downloads](docs/images/downloads-dark.png) | ![History](docs/images/history-dark.png) | ![Light mode](docs/images/home-light.png) |

## Install

### Windows

Download the latest release from the [Releases page](https://github.com/alisyed-03/Ryuk/releases):

- **`Ryuk-Setup-<version>.exe`**: installer. It installs for your user only, needs no admin rights, and adds Start-menu and optional desktop shortcuts.
- **`Ryuk-<version>-windows-x64.zip`**: portable. Unzip it anywhere and run `Ryuk.exe`.

Both include FFmpeg and Deno, so there is nothing else to install. Windows SmartScreen may warn about an unsigned app
the first time; choose **More info → Run anyway**.

### macOS and Linux

Run from source (below). On macOS, install FFmpeg with `brew install ffmpeg`. On Linux, install `ffmpeg` with your
package manager, or let Ryuk install it from **Settings → Components**.

## Using Ryuk

1. Copy a link and press **Paste** (or **Ctrl+Shift+V**), or type it and press **Enter**.
2. Choose **Video** or **Audio**, a format, a quality and where to save.
3. Press **Download** (**Ctrl+Enter**). Watch progress on the **Downloads** page.

See the [user guide](docs/USER_GUIDE.md) for playlists, GIFs, subtitles, updating yt-dlp and troubleshooting.

## Running from source

Requires Python 3.10+.

```bash
git clone https://github.com/alisyed-03/Ryuk.git
```

```bash
cd Ryuk
```

```bash
pip install -e ".[dev]"
```

```bash
ryuk
```

You can also run `python -m ryuk`. FFmpeg is found on your `PATH`, in a `bin/` folder at the repository root, or in
Ryuk's own tools folder (Settings → Components installs it there). Use `ryuk --debug` for verbose logs.

## Building

```bash
pip install -e ".[build]"
```

```bash
python scripts/build.py
```

This fetches FFmpeg (LGPL build) and Deno and checks their hashes, builds `dist/Ryuk/` with PyInstaller and zips it.
On Windows, `iscc /DAppVersion=<version> installer/ryuk.iss` then builds the installer. Check a build with:

```bash
dist/Ryuk/Ryuk --self-test
```

Pushing a `v*` tag runs the [release workflow](.github/workflows/release.yml). It builds and self-tests the Windows app,
including a real download through the bundled FFmpeg, then attaches the installer and portable zip to a draft
GitHub Release.

## Tests

```bash
pytest
```

Around 220 unit, integration and GUI tests. The integration and GUI tests generate media with FFmpeg and serve it from
a local HTTP server, so the whole pipeline runs without internet access: extraction → download → merge/convert → GIF,
plus the queue, history and update installer. CI runs them on Windows, macOS and Linux.

## Architecture

PySide6 GUI → Qt-free core (yt-dlp's public embedding API, queue, history, updater) → yt-dlp, FFmpeg and Deno.
Long-running work runs on a `QThreadPool`, and results come back to the UI only through Qt signals. Details are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Contributing

Bug reports and pull requests are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) first.

## Legal

Ryuk is a front-end for yt-dlp. It does **not** circumvent DRM, and DRM-protected media is reported as unsupported.
Only download media you have the right to download, and respect each site's terms of service.

Ryuk is released under the [MIT License](LICENSE). Bundled components keep their own licences; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
