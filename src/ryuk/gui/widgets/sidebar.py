"""Left navigation sidebar."""

from __future__ import annotations

from importlib import resources

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ryuk import __app_name__, __version__
from ryuk.gui.icons import icon
from ryuk.gui.theme import current_theme


class NavButton(QPushButton):
    def __init__(self, text: str, icon_name: str, parent: QWidget | None = None) -> None:
        super().__init__(f"  {text}", parent)
        self.setObjectName("navButton")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(18, 18))
        self.icon_name = icon_name
        self.badge = QLabel(self)
        self.badge.setObjectName("navBadge")
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge.hide()
        self.toggled.connect(lambda _c: self.refresh_icon())
        self.refresh_icon()

    def refresh_icon(self) -> None:
        t = current_theme()
        self.setIcon(icon(self.icon_name, t.accent if self.isChecked() else t.text_muted, 18))

    def set_badge(self, count: int) -> None:
        self.badge.setVisible(count > 0)
        self.badge.setText(str(count))
        self.badge.adjustSize()
        self._place_badge()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_badge()

    def _place_badge(self) -> None:
        w = max(self.badge.sizeHint().width(), 18)
        self.badge.setGeometry(self.width() - w - 10, (self.height() - 18) // 2, w, 18)


class Sidebar(QFrame):
    page_selected = Signal(int)

    PAGES = (
        ("Home", "home"),
        ("Downloads", "download"),
        ("History", "history"),
        ("Settings", "settings"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(210)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 22, 14, 16)
        layout.setSpacing(4)

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(6, 0, 0, 18)
        accent = QLabel()
        accent.setObjectName("brandLogo")
        logo = QPixmap(str(resources.files("ryuk") / "assets" / "ryuk.png"))
        if not logo.isNull():
            ratio = self.devicePixelRatioF() or 1.0
            logo = logo.scaled(
                int(32 * ratio),
                int(32 * ratio),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo.setDevicePixelRatio(ratio)
            accent.setPixmap(logo)
        accent.setFixedSize(32, 32)
        brand = QLabel(__app_name__)
        brand.setObjectName("brand")
        brand_row.addWidget(accent)
        brand_row.addSpacing(8)
        brand_row.addWidget(brand)
        brand_row.addStretch(1)
        layout.addLayout(brand_row)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[NavButton] = []
        for index, (text, icon_name) in enumerate(self.PAGES):
            btn = NavButton(text, icon_name)
            btn.setShortcut(f"Ctrl+{index + 1}")
            btn.setToolTip(f"{text} (Ctrl+{index + 1})")
            self.group.addButton(btn, index)
            self.buttons.append(btn)
            layout.addWidget(btn)
        self.group.idClicked.connect(self.page_selected.emit)
        self.buttons[0].setChecked(True)

        layout.addStretch(1)
        version = QLabel(f"v{__version__} · powered by yt-dlp")
        version.setObjectName("versionLabel")
        version.setContentsMargins(8, 0, 0, 0)
        layout.addWidget(version)

    def select(self, index: int) -> None:
        self.buttons[index].setChecked(True)

    def set_downloads_badge(self, count: int) -> None:
        self.buttons[1].set_badge(count)

    def refresh_icons(self) -> None:
        for btn in self.buttons:
            btn.refresh_icon()
