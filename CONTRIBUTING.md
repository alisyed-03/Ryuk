# Contributing to Ryuk

Thanks for helping. Bug reports, fixes, translations and design improvements are all welcome.

## Reporting a bug

Please include:

- your OS, the Ryuk version (Settings → About) and the yt-dlp version (Settings → Components);
- the link, if you can share it, and the options you chose;
- the log file (Settings → About → Open log folder). Starting Ryuk with `--debug` gives more detail.

If a single site stopped working, first update yt-dlp from Settings → Components. Most site breakages are fixed
upstream in [yt-dlp](https://github.com/yt-dlp/yt-dlp/issues), not in Ryuk.

Ryuk will not add DRM circumvention, and issues asking for it will be closed.

## Development setup

```bash
pip install -e ".[dev]"
```

You need FFmpeg on your `PATH` for the integration and GUI tests. On Linux, Qt also needs `libegl1 libgl1
libxkbcommon0 libfontconfig1 libdbus-1-3`.

## Checks

CI runs these on every pull request. Please run them before you push:

```bash
ruff check .
```

```bash
ruff format --check .
```

```bash
mypy
```

```bash
pytest
```

GUI tests run offscreen (`QT_QPA_PLATFORM=offscreen` is set automatically). Network tests against real PyPI are
opt-in: `RYUK_NETWORK_TESTS=1 pytest tests/integration/test_updates.py`.

## Code guidelines

- **Layering:** `ryuk.core` and `ryuk.config` must never import PySide6. Qt code lives in `ryuk.gui`. See
  [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- **yt-dlp:** use only its public embedding API (`YoutubeDL` params, hooks, post-processors). Don't patch extractors.
- **Threads:** do blocking work in a `QRunnable` on the thread pool and report back with Qt signals only. Use a fresh
  `YoutubeDL` instance per job.
- **Errors:** turn exceptions into `RyukError` subclasses with a plain-language `user_message`. Never show a
  traceback in the UI.
- **Security:** no `shell=True`, no user input in command strings, http(s) URLs only, verify the SHA-256 of
  anything downloaded, and never store credentials.
- **Types and style:** full type hints, `ruff format`, line length 100.
- **Tests:** add a unit test for logic and an integration or GUI test for user-visible flows. Integration tests use
  the local media server in `tests/integration/conftest.py`, never real websites.

## UI changes

Use the design tokens in `ryuk/gui/theme.py` and the icons in `ryuk/gui/icons.py`. Check both themes and a narrow
window. To regenerate the README screenshots:

```bash
python scripts/screenshots.py
```

## Releasing (maintainers)

1. Update `src/ryuk/__init__.py` (`__version__`) and `CHANGELOG.md`.
2. Commit, then tag `vX.Y.Z` and push the tag.
3. The release workflow builds and self-tests the Windows app and uploads the installer and zip to a **draft**
   release. Review it and publish.

## Licence

By contributing you agree that your contributions are licensed under the MIT License.
