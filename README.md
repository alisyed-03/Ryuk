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
- **GIF maker:** turn a video, or up to 10 seconds of a longer one, into a high-quality GIF on your computer with FFmpeg.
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

Download the file for your system from the [Releases page](https://github.com/alisyed-03/Ryuk/releases). Every
package includes FFmpeg and Deno, so there is nothing else to install.

| System | Download | Notes |
|--------|----------|-------|
| Windows 10/11 (Intel/AMD) | `Ryuk-<version>-windows-x64-setup.exe` | Installs for your user only; no admin rights needed. |
| Windows 11 on ARM (Snapdragon etc.) | `Ryuk-<version>-windows-arm64-setup.exe` | Native ARM64 build. |
| Windows, no install | `Ryuk-<version>-windows-<arch>-portable.zip` | Unzip anywhere and run `Ryuk.exe`. |
| macOS 14+ (Apple Silicon) | `Ryuk-<version>-macos-arm64.dmg` | Open it and drag Ryuk to Applications. |
| macOS 14+ (Intel) | `Ryuk-<version>-macos-x64.dmg` | |
| Ubuntu/Debian (x64 or ARM64) | `ryuk_<version>_amd64.deb` / `_arm64.deb` | Install with `sudo apt install ./ryuk_<version>_amd64.deb`, then run `ryuk` or use the app menu. |
| Any Linux (x64 or ARM64) | `Ryuk-<version>-linux-<arch>.AppImage` | Portable: `chmod +x` it and run. |

`SHA256SUMS.txt` on the release page lists every file's checksum.

**First launch of an unsigned app.** The builds aren't code-signed yet:

- **Windows:** SmartScreen may warn. Choose **More info → Run anyway**.
- **macOS:** open Ryuk once. When macOS says it can't verify the developer, click **Done**, then go to
  **System Settings → Privacy & Security**, scroll down and click **Open Anyway** next to Ryuk, and confirm. On
  macOS 14 you can instead right-click Ryuk in Applications and choose **Open**. If macOS still refuses, run
  `xattr -dr com.apple.quarantine /Applications/Ryuk.app` in Terminal.
- **Linux:** install the `.deb` (`sudo apt install ./ryuk_*.deb`), or make the AppImage executable
  (`chmod +x Ryuk-*.AppImage`) and run it. If the AppImage complains about FUSE, run it with
  `--appimage-extract-and-run` (or install the `fuse` package).

**Requirements:**

- **Linux:** glibc 2.34+ on x64 (Ubuntu 22.04+, Debian 12+) and 2.39+ on ARM64 (Ubuntu 24.04+). These limits come
  from Qt.
- **Windows on ARM:** the bundled Deno is the x64 build, because Deno has no Windows ARM64 release. Windows 11 runs it
  under emulation.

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

This fetches FFmpeg and Deno for the current OS and CPU and checks their hashes. It builds the app with PyInstaller,
then packages it with that platform's own tools:

| Platform | Package | Tool needed |
|----------|---------|-------------|
| Windows | setup `.exe` and portable `.zip` | [Inno Setup 6.3+](https://jrsoftware.org/isinfo.php) |
| macOS | `.dmg` | built in (`hdiutil`) |
| Linux | `.deb` and `.AppImage` | `dpkg-deb`, and [appimagetool](https://github.com/AppImage/appimagetool) on the `PATH` or in `APPIMAGETOOL` |

Each platform builds its own packages; there is no cross-compiling. Smoke-test a package with a real download:

```bash
python scripts/smoke_test.py dist/Ryuk/Ryuk --bundled-root dist/Ryuk
```

Pushing a `v*` tag runs the [release workflow](.github/workflows/release.yml). It builds all six targets: Windows
x64/ARM64, macOS Apple Silicon/Intel and Linux x64/ARM64. It smoke-tests each app folder and each installed package
(installer, DMG, deb, AppImage), then attaches everything to a draft GitHub Release with `SHA256SUMS.txt`.

## Tests

```bash
pytest
```

Around 220 unit, integration and GUI tests. The integration and GUI tests generate media with FFmpeg and serve it from
a local HTTP server, so the whole pipeline runs without internet access: extraction → download → merge/convert → GIF,
plus the queue, history and update installer. CI runs them on Windows (x64 and ARM64), macOS, and Linux (x64 and
ARM64). It also downloads the real FFmpeg and Deno builds on every platform Ryuk ships for.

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
