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
    QRadialGradient,
)

ASSETS = Path(__file__).resolve().parents[1] / "src" / "ryuk" / "assets"
SIZES = (16, 24, 32, 48, 64, 128, 256)


# Palette inspired by Ryuk (Death Note): midnight indigo, electric-blue spikes,
# bone-white, yellow eyes with red pupils and a crimson belt.
INDIGO_DARK = "#0b0d1f"
INDIGO = "#232a5c"
SPIKE_LIGHT = "#5b9bff"
SPIKE_DARK = "#1d3a9e"
BONE = "#e4eaf4"
OUTLINE = "#05060f"
EYE = "#ffd21f"
PUPIL = "#e1251b"
CRIMSON = "#d1322a"


def _spikes(s: float) -> QPainterPath:
    """Jagged crown of spikes across the top half (shared silhouette, no face)."""
    pts = [
        (0, 150), (0, 70), (34, 104), (30, 30), (70, 86), (84, 6), (108, 78),
        (128, 0), (148, 78), (172, 6), (186, 86), (226, 30), (222, 104), (256, 70),
        (256, 150), (200, 128), (128, 140), (56, 128),
    ]  # fmt: skip
    path = QPainterPath(QPointF(pts[0][0] * s, pts[0][1] * s))
    for x, y in pts[1:]:
        path.lineTo(x * s, y * s)
    path.closeSubpath()
    return path


def _eye(p: QPainter, cx: float, cy: float, s: float, mirror: bool) -> None:
    """Narrow, upturned almond: yellow with a red pupil and a dark rim."""
    sign = -1 if mirror else 1
    eye = QPainterPath(QPointF(cx - sign * 26 * s, cy + 8 * s))
    eye.quadTo(cx - sign * 2 * s, cy - 18 * s, cx + sign * 26 * s, cy - 8 * s)
    eye.quadTo(cx + sign * 8 * s, cy + 16 * s, cx - sign * 26 * s, cy + 8 * s)
    rim = QPen(QColor(OUTLINE))
    rim.setWidthF(7 * s)
    rim.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(rim)
    p.setBrush(QColor(EYE))
    p.drawPath(eye)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(PUPIL))
    p.drawEllipse(QPointF(cx + sign * 3 * s, cy - 1 * s), 6.5 * s, 6.5 * s)


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 256.0
    small = size <= 32

    # Rounded square, midnight-indigo radial glow.
    bg = QPainterPath()
    bg.addRoundedRect(QRectF(8 * s, 8 * s, 240 * s, 240 * s), 56 * s, 56 * s)
    glow = QRadialGradient(QPointF(128 * s, 150 * s), 170 * s)
    glow.setColorAt(0.0, QColor(INDIGO))
    glow.setColorAt(1.0, QColor(INDIGO_DARK))
    p.fillPath(bg, glow)

    # Blue spikes, clipped to the rounded square.
    p.save()
    p.setClipPath(bg)
    spikes = QLinearGradient(QPointF(0, 0), QPointF(0, 150 * s))
    spikes.setColorAt(0.0, QColor(SPIKE_LIGHT))
    spikes.setColorAt(1.0, QColor(SPIKE_DARK))
    p.fillPath(_spikes(s), spikes)
    p.restore()

    if not small:  # eyes are noise at favicon sizes
        _eye(p, 72 * s, 112 * s, s, mirror=False)
        _eye(p, 184 * s, 112 * s, s, mirror=True)

    # Bone-white download arrow with a dark outline for contrast on the spikes.
    shaft_top = 70 if small else 92
    for color, width in ((OUTLINE, 40), (BONE, 24)):
        pen = QPen(QColor(color))
        pen.setWidthF(max(1.5, width * s))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(QPointF(128 * s, shaft_top * s), QPointF(128 * s, 168 * s))
        head = QPainterPath(QPointF(90 * s, 132 * s))
        head.lineTo(128 * s, 170 * s)
        head.lineTo(166 * s, 132 * s)
        p.drawPath(head)

    # Crimson tray, like Ryuk's belt.
    pen = QPen(QColor(CRIMSON))
    pen.setWidthF(max(1.5, 18 * s))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.drawLine(QPointF(80 * s, 206 * s), QPointF(176 * s, 206 * s))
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
