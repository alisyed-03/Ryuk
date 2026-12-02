# PyInstaller spec for Ryuk (one-dir build).  Build with:  python scripts/build.py
# One-dir keeps Qt/PySide6 (LGPLv3) as separate, replaceable shared libraries
# and starts faster than one-file.
# ruff: noqa
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, copy_metadata

ROOT = Path(SPECPATH)
ASSETS = ROOT / "src" / "ryuk" / "assets"
ICON = ASSETS / {"win32": "ryuk.ico", "darwin": "ryuk.icns"}.get(sys.platform, "ryuk.png")
sys.path.insert(0, str(ROOT / "src"))
from ryuk import __version__  # noqa: E402

datas = []
datas += collect_data_files("ryuk", includes=["assets/*"])
datas += collect_data_files("yt_dlp_ejs")  # JS challenge solvers used with Deno
datas += copy_metadata("yt-dlp")  # lets the updater compare bundled vs. updated versions
datas += [(str(p), "licenses") for p in (ROOT / "LICENSE", ROOT / "THIRD_PARTY_NOTICES.md") if p.exists()]

binaries = []
bin_dir = ROOT / "bin"
if bin_dir.is_dir():  # populated by scripts/fetch_binaries.py
    binaries += [(str(p), "bin") for p in bin_dir.iterdir() if p.is_file() and not p.name.startswith(".")]

a = Analysis(
    [str(ROOT / "src" / "ryuk" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=["ryuk.app"],
    excludes=["tkinter", "unittest", "pydoc", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtPdf"],
    noarchive=False,
)
# Qt Quick/QML/PDF and their plugins are dragged in by optional Qt plugins
# but never used by this Widgets app; dropping them saves ~20 MB.
_UNUSED_QT = ("Qt6Quick", "Qt6Qml", "Qt6Pdf", "qpdf", "Qt6VirtualKeyboard", "qtvirtualkeyboard")
a.binaries = [b for b in a.binaries if not any(token in b[0] for token in _UNUSED_QT)]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Ryuk",
    icon=str(ICON),
    console=False,
    version=str(ROOT / "build" / "version_info.txt") if (ROOT / "build" / "version_info.txt").exists() else None,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Ryuk", upx=False)

if sys.platform == "darwin":
    # dist/Ryuk.app: binaries live in Contents/Frameworks (sys._MEIPASS), so the
    # bundled FFmpeg/Deno end up in Contents/Frameworks/bin.
    app = BUNDLE(
        coll,
        name="Ryuk.app",
        icon=str(ICON),
        bundle_identifier="io.github.alisyed03.ryuk",
        version=__version__,
        info_plist={
            "CFBundleName": "Ryuk",
            "CFBundleDisplayName": "Ryuk",
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "LSMinimumSystemVersion": "14.0",  # PySide6 6.12 wheels require macOS 14
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "MIT License",
            "LSApplicationCategoryType": "public.app-category.utilities",
        },
    )
