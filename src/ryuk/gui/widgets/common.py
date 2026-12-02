"""Small building blocks used across pages."""

from __future__ import annotations

from typing import ClassVar

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
)
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QWidget,
)

from ryuk.gui.icons import icon
from ryuk.gui.theme import RADIUS_SMALL, current_theme, repolish


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")

    def set_state(self, state: str) -> None:
        if self.property("state") != state:
            self.setProperty("state", state)
            repolish(self)


def label(text: str = "", object_name: str = "", wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if object_name:
        lbl.setObjectName(object_name)
    lbl.setWordWrap(wrap)
    return lbl


class ElidedLabel(QLabel):
    """A single-line label that elides with "…" instead of growing the layout."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:
        self._full = text
        self.setToolTip(text if len(text) > 40 else "")
        self._update()

    def full_text(self) -> str:
        return self._full

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update()

    def _update(self) -> None:
        elided = self.fontMetrics().elidedText(
            self._full, Qt.TextElideMode.ElideRight, max(self.width(), 10)
        )
        super().setText(elided)

    def minimumSizeHint(self) -> QSize:
        return QSize(20, super().minimumSizeHint().height())


def icon_button(
    name: str, tooltip: str, variant: str = "ghost", size: int = 18, text: str = ""
) -> QPushButton:
    btn = QPushButton(text)
    btn.setProperty("variant", variant)
    btn.setProperty("iconName", name)
    btn.setToolTip(tooltip)
    btn.setAccessibleName(tooltip)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setIconSize(QSize(size, size))
    refresh_icon(btn)
    return btn


def refresh_icon(widget: QPushButton | QToolButton, color: str | None = None) -> None:
    name = widget.property("iconName")
    if not name:
        return
    t = current_theme()
    if color is None:
        variant = widget.property("variant")
        color = t.accent_text if variant in ("primary", "hero") else t.text_muted
    widget.setIcon(icon(str(name), color, widget.iconSize().width()))


class Thumbnail(QLabel):
    """Rounded image with a placeholder icon while loading or when missing."""

    def __init__(self, width: int, height: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("thumbnail")
        self.setFixedSize(width, height)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._placeholder = "film"
        self.clear_image()

    def set_placeholder(self, name: str) -> None:
        self._placeholder = name
        if self.property("hasImage") is not True:
            self.clear_image()

    def clear_image(self) -> None:
        self.setProperty("hasImage", False)
        size = min(self.width(), self.height()) // 3
        self.setPixmap(
            icon(self._placeholder, current_theme().text_faint, max(size, 16)).pixmap(size, size)
        )

    def set_image(self, pixmap: QPixmap) -> None:
        if pixmap.isNull():
            self.clear_image()
            return
        ratio = self.devicePixelRatioF()
        w, h = int(self.width() * ratio), int(self.height() * ratio)
        scaled = pixmap.scaled(
            w,
            h,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        x, y = (scaled.width() - w) // 2, (scaled.height() - h) // 2
        cropped = scaled.copy(x, y, w, h)
        rounded = QPixmap(w, h)
        rounded.fill(Qt.GlobalColor.transparent)
        painter = QPainter(rounded)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w, h), RADIUS_SMALL * ratio, RADIUS_SMALL * ratio)
        painter.setClipPath(path)
        painter.drawPixmap(0, 0, cropped)
        painter.end()
        rounded.setDevicePixelRatio(ratio)
        self.setProperty("hasImage", True)
        self.setPixmap(rounded)


class AnimatedProgressBar(QProgressBar):
    """Progress bar whose value glides to the target (subtle, 250 ms)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setRange(0, 1000)
        self.setTextVisible(False)
        self._anim = QPropertyAnimation(self, b"value", self)
        self._anim.setDuration(250)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def animate_to(self, value: int) -> None:
        if self.maximum() == 0:
            self.setRange(0, 1000)
        value = max(0, min(1000, value))
        if value < self.value() or not self.isVisible():
            self._anim.stop()
            self.setValue(value)
            return
        self._anim.stop()
        self._anim.setStartValue(self.value())
        self._anim.setEndValue(value)
        self._anim.start()

    def set_busy(self, busy: bool) -> None:
        self._anim.stop()
        self.setRange(0, 0 if busy else 1000)

    def set_state(self, state: str) -> None:
        if self.property("state") != state:
            self.setProperty("state", state)
            repolish(self)


def fade_in(widget: QWidget, duration: int = 220) -> None:
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    # Remove the effect afterwards: graphics effects disable some optimisations.
    anim.finished.connect(lambda: widget.setGraphicsEffect(None))  # type: ignore[arg-type]
    anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)


class StatusPill(QLabel):
    LABELS: ClassVar[dict[str, str]] = {
        "queued": "Queued",
        "starting": "Starting",
        "downloading": "Downloading",
        "processing": "Processing",
        "completed": "Completed",
        "cancelled": "Cancelled",
        "failed": "Failed",
    }

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("statusPill")

    def set_status(self, status: str) -> None:
        self.setText(self.LABELS.get(status, status.title()))
        if self.property("state") != status:
            self.setProperty("state", status)
            repolish(self)


class Spinner(QWidget):
    """Lightweight rotating arc used while fetching metadata."""

    def __init__(self, size: int = 18, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._anim = QPropertyAnimation(self, b"angle", self)
        self._anim.setStartValue(0)
        self._anim.setEndValue(360)
        self._anim.setDuration(900)
        self._anim.setLoopCount(-1)
        self.hide()

    def _get_angle(self) -> int:
        return self._angle

    def _set_angle(self, value: int) -> None:
        self._angle = value
        self.update()

    angle = Property(int, _get_angle, _set_angle)

    def start(self) -> None:
        self.show()
        self._anim.start()

    def stop(self) -> None:
        self._anim.stop()
        self.hide()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = painter.pen()
        pen.setWidthF(2.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setColor(QColor(current_theme().accent))
        painter.setPen(pen)
        r = QRectF(2, 2, self.width() - 4, self.height() - 4)
        painter.drawArc(r, -self._angle * 16, 270 * 16)


def hbox(
    *widgets: QWidget, spacing: int = 8, margins: tuple[int, int, int, int] = (0, 0, 0, 0)
) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    layout.setContentsMargins(*margins)
    for w in widgets:
        layout.addWidget(w)
    return layout


def bold(widget: QWidget, weight: QFont.Weight = QFont.Weight.DemiBold) -> None:
    f = widget.font()
    f.setWeight(weight)
    widget.setFont(f)
