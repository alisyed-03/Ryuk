"""Render the Ryuk app icon to PNG and a multi-resolution ICO.

Usage: python scripts/make_icon.py   (writes src/ryuk/assets/ryuk.png / .ico / .icns)

The ICO is assembled by hand (PNG-compressed entries, supported since
Windows Vista) so no imaging library is required.
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)

ASSETS = Path(__file__).resolve().parents[1] / "src" / "ryuk" / "assets"
SIZES = (16, 24, 32, 48, 64, 128, 256)


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 256.0
    # Rounded square with a violet gradient.
    bg = QPainterPath()
    bg.addRoundedRect(QRectF(8 * s, 8 * s, 240 * s, 240 * s), 56 * s, 56 * s)
    grad = QLinearGradient(QPointF(0, 0), QPointF(size, size))
    grad.setColorAt(0.0, QColor("#9b7bff"))
    grad.setColorAt(1.0, QColor("#5a35e8"))
    p.fillPath(bg, grad)
    # Download arrow + tray in white.
    pen = QPen(QColor("#ffffff"))
    pen.setWidthF(max(1.5, 26 * s))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.drawLine(QPointF(128 * s, 58 * s), QPointF(128 * s, 150 * s))
    arrow = QPainterPath(QPointF(84 * s, 110 * s))
    arrow.lineTo(128 * s, 154 * s)
    arrow.lineTo(172 * s, 110 * s)
    p.drawPath(arrow)
    p.drawLine(QPointF(70 * s, 196 * s), QPointF(186 * s, 196 * s))
    p.end()
    return img


def png_bytes(img: QImage) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data.data())


def write_ico(path: Path, images: list[tuple[int, bytes]]) -> None:
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, blob in images:
        dim = 0 if size >= 256 else size  # 0 means 256 in the ICO format
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset)
        blobs += blob
        offset += len(blob)
    path.write_bytes(header + entries + blobs)


# PNG-backed ICNS element types: (type, pixel size).
ICNS_TYPES = (
    (b"icp4", 16),
    (b"icp5", 32),
    (b"icp6", 64),
    (b"ic07", 128),
    (b"ic08", 256),
    (b"ic09", 512),
    (b"ic10", 1024),
)


def write_icns(path: Path) -> None:
    """Minimal Apple ICNS: a header followed by PNG-encoded elements."""
    body = b""
    for kind, size in ICNS_TYPES:
        blob = png_bytes(render(size))
        body += kind + struct.pack(">I", 8 + len(blob)) + blob
    path.write_bytes(b"icns" + struct.pack(">I", 8 + len(body)) + body)


def main() -> int:
    QGuiApplication(sys.argv)
    ASSETS.mkdir(parents=True, exist_ok=True)
    render(512).save(str(ASSETS / "ryuk.png"))
    write_ico(ASSETS / "ryuk.ico", [(n, png_bytes(render(n))) for n in SIZES])
    write_icns(ASSETS / "ryuk.icns")
    print(f"Wrote ryuk.png, ryuk.ico and ryuk.icns to {ASSETS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
