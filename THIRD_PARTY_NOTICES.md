# Third-party notices

Ryuk is distributed under the MIT License (see `LICENSE`). Release builds bundle
or download the following components, each under its own licence.

| Component | Licence | Source | Notes |
|-----------|---------|--------|-------|
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | The Unlicense (public domain) | https://github.com/yt-dlp/yt-dlp | Used unmodified via its Python API. Updated copies are fetched from PyPI. |
| [yt-dlp-ejs](https://github.com/yt-dlp/ejs) | Unlicense / MIT (see package) | https://pypi.org/project/yt-dlp-ejs/ | JavaScript challenge solvers used by yt-dlp. |
| [Qt 6](https://www.qt.io/) via [PySide6](https://doc.qt.io/qtforpython/) | LGPL-3.0 | https://code.qt.io/ | Shipped as unmodified shared libraries in a one-folder layout, so users can replace them. |
| [FFmpeg](https://ffmpeg.org/), Windows and Linux builds | LGPL-2.1-or-later (LGPL build) | https://github.com/FFmpeg-Builds/FFmpeg-Builds / https://ffmpeg.org/download.html | Separate executables (`bin/ffmpeg`, `bin/ffprobe`), unmodified LGPL static builds. Build scripts and source references: the FFmpeg-Builds repository. |
| [FFmpeg](https://ffmpeg.org/), macOS builds | GPL-3.0-or-later (includes x264/x265) | https://ffmpeg.martin-riedl.de/ (build script: https://git.martin-riedl.de/ffmpeg/build-script) | Separate, unmodified executables, run as independent programs. They are not linked into Ryuk. Source for FFmpeg and each library is available from the build server and the projects' sites. |
| [AppImage runtime](https://github.com/AppImage/type2-runtime) | MIT | https://github.com/AppImage/type2-runtime | Linux AppImage only. |
| [Deno](https://deno.com/) | MIT | https://github.com/denoland/deno | Separate executable (`bin/deno`), from the official PyPI wheel. |
| [platformdirs](https://github.com/tox-dev/platformdirs) | MIT | PyPI | |
| [certifi](https://github.com/certifi/python-certifi) | MPL-2.0 | PyPI | Unmodified CA bundle. |
| requests, urllib3, websockets, brotli, mutagen, pycryptodomex | Apache-2.0 / MIT / BSD / GPL-2.0+ (mutagen) / BSD & public domain | PyPI | Optional yt-dlp dependencies from the `yt-dlp[default]` extra. mutagen (GPL-2.0-or-later) is used by yt-dlp for embedding thumbnails in audio files. |
| Python | PSF License | https://www.python.org/ | Embedded interpreter (PyInstaller). |

Because release bundles include mutagen (GPL-2.0-or-later), the bundle as a
whole is distributed under terms compatible with the GPL. Ryuk's own MIT-licensed
source is available in this repository, and every bundled component's source is
available from the links above.

Ryuk does not include or enable DRM circumvention. Only download media you have
the right to download.
