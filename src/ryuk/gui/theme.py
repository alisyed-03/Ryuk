"""Design tokens and Qt stylesheets for the dark (default) and light themes.

Every colour, radius and spacing value lives here so widgets never hardcode
styling. Widgets opt into styles through ``objectName`` and dynamic
properties (e.g. ``variant="primary"``, ``state="failed"``).
"""

from __future__ import annotations

from dataclasses import dataclass, fields

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

SPACING = 8  # base unit; layouts use multiples of this
RADIUS = 10
RADIUS_SMALL = 7

_FONT_CANDIDATES = (
    "Segoe UI Variable Text",
    "Segoe UI",
    "Inter",
    "SF Pro Text",
    "Helvetica Neue",
    "Cantarell",
    "Noto Sans",
    "DejaVu Sans",
)


@dataclass(frozen=True, slots=True)
class Theme:
    name: str
    bg: str
    sidebar: str
    surface: str
    surface_alt: str
    hover: str
    border: str
    text: str
    text_muted: str
    text_faint: str
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_text: str
    accent_soft: str
    success: str
    warning: str
    danger: str
    danger_soft: str
    input_bg: str
    selection: str


DARK = Theme(
    name="dark",
    bg="#0f1115",
    sidebar="#0b0d10",
    surface="#171a21",
    surface_alt="#1d212a",
    hover="#232833",
    border="#2a2f3b",
    text="#e9ebf1",
    text_muted="#9ba3b4",
    text_faint="#646c7d",
    accent="#7c5cff",
    accent_hover="#8d72ff",
    accent_pressed="#6a49f0",
    accent_text="#ffffff",
    accent_soft="#7c5cff26",
    success="#3ecf8e",
    warning="#f5a524",
    danger="#f2555a",
    danger_soft="#f2555a22",
    input_bg="#12151b",
    selection="#7c5cff66",
)

LIGHT = Theme(
    name="light",
    bg="#f5f6fa",
    sidebar="#eceef4",
    surface="#ffffff",
    surface_alt="#f7f8fb",
    hover="#eef0f6",
    border="#dfe3eb",
    text="#14161c",
    text_muted="#5b6374",
    text_faint="#8d94a3",
    accent="#6a4cf5",
    accent_hover="#7a5ff7",
    accent_pressed="#5a3be6",
    accent_text="#ffffff",
    accent_soft="#6a4cf51f",
    success="#1f9d68",
    warning="#c77d00",
    danger="#d93a40",
    danger_soft="#d93a401a",
    input_bg="#ffffff",
    selection="#6a4cf555",
)

THEMES: dict[str, Theme] = {DARK.name: DARK, LIGHT.name: LIGHT}


def get_theme(name: str) -> Theme:
    return THEMES.get(name, DARK)


def pick_font_family() -> str:
    families = set(QFontDatabase.families())
    return next((f for f in _FONT_CANDIDATES if f in families), QFont().defaultFamily())


def _rgba(color: str) -> str:
    """Qt stylesheets don't accept #RRGGBBAA, convert it to rgba()."""
    if len(color) == 9:
        c = QColor(color[:7])
        alpha = int(color[7:9], 16)
        return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"
    return color


def stylesheet(t: Theme, check_icon: str = "", chevron_icon: str = "") -> str:
    c = {f.name: _rgba(getattr(t, f.name)) for f in fields(t) if f.name != "name"}
    r, rs = RADIUS, RADIUS_SMALL
    check = f"image: url({check_icon});" if check_icon else ""
    chevron = f"image: url({chevron_icon}); width: 14px; height: 14px;" if chevron_icon else ""
    return f"""
* {{ outline: none; }}
QWidget {{ color: {c["text"]}; font-size: 10pt; }}
QMainWindow, #appRoot, QStackedWidget > QWidget, QScrollArea, #scrollContent {{ background: {c["bg"]}; }}
QToolTip {{ background: {c["surface_alt"]}; color: {c["text"]}; border: 1px solid {c["border"]};
    border-radius: {rs}px; padding: 6px 8px; }}

/* ---------- sidebar ---------- */
#sidebar {{ background: {c["sidebar"]}; border-right: 1px solid {c["border"]}; }}
#brand {{ font-size: 17pt; font-weight: 700; color: {c["text"]}; letter-spacing: 0.5px; }}
#brandAccent {{ background: {c["accent"]}; border-radius: 4px; }}
#navButton {{ text-align: left; padding: 10px 14px; border: none; border-radius: {rs}px;
    color: {c["text_muted"]}; font-weight: 500; background: transparent; }}
#navButton:hover {{ background: {c["hover"]}; color: {c["text"]}; }}
#navButton:checked {{ background: {c["accent_soft"]}; color: {c["text"]}; font-weight: 600; }}
#navBadge {{ background: {c["accent"]}; color: {c["accent_text"]}; border-radius: 8px;
    padding: 0 6px; font-size: 8pt; font-weight: 700; min-height: 18px; }}
#versionLabel {{ color: {c["text_faint"]}; font-size: 8.5pt; }}

/* ---------- typography ---------- */
#pageTitle {{ font-size: 20pt; font-weight: 700; }}
#pageSubtitle, #muted {{ color: {c["text_muted"]}; }}
#faint {{ color: {c["text_faint"]}; font-size: 9pt; }}
#sectionTitle {{ font-size: 11pt; font-weight: 600; }}
#mediaTitle {{ font-size: 13.5pt; font-weight: 650; }}
#errorText {{ color: {c["danger"]}; }}
#successText {{ color: {c["success"]}; }}

/* ---------- cards ---------- */
#card {{ background: {c["surface"]}; border: 1px solid {c["border"]}; border-radius: {r}px; }}
#card[state="failed"] {{ border-color: {c["danger"]}; }}
#card[state="completed"] {{ border-color: {c["border"]}; }}
#banner {{ background: {c["accent_soft"]}; border: 1px solid {c["accent"]}; border-radius: {r}px; }}
#errorBanner {{ background: {c["danger_soft"]}; border: 1px solid {c["danger"]}; border-radius: {r}px; }}
#thumbnail {{ background: {c["surface_alt"]}; border-radius: {rs}px; color: {c["text_faint"]}; }}
#chip {{ background: {c["surface_alt"]}; border: 1px solid {c["border"]}; border-radius: 8px;
    padding: 2px 10px; color: {c["text_muted"]}; font-size: 9pt; }}
#statusPill {{ border-radius: 8px; padding: 2px 10px; font-size: 8.5pt; font-weight: 600;
    background: {c["surface_alt"]}; color: {c["text_muted"]}; }}
#statusPill[state="downloading"], #statusPill[state="starting"], #statusPill[state="processing"] {{
    background: {c["accent_soft"]}; color: {c["accent_hover"]}; }}
#statusPill[state="completed"] {{ color: {c["success"]}; }}
#statusPill[state="failed"] {{ background: {c["danger_soft"]}; color: {c["danger"]}; }}

/* ---------- inputs ---------- */
QLineEdit, QComboBox, QSpinBox {{ background: {c["input_bg"]}; border: 1px solid {c["border"]};
    border-radius: {rs}px; padding: 7px 10px; selection-background-color: {c["selection"]};
    min-height: 20px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {c["accent"]}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: {c["text_faint"]}; }}
#urlInput {{ font-size: 11.5pt; padding: 11px 14px; border-radius: {r}px; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ {chevron} margin-right: 10px; }}
QComboBox QAbstractItemView {{ background: {c["surface_alt"]}; border: 1px solid {c["border"]};
    border-radius: {rs}px; padding: 4px; selection-background-color: {c["accent_soft"]};
    selection-color: {c["text"]}; outline: none; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}

QCheckBox {{ spacing: 8px; color: {c["text"]}; }}
QCheckBox:disabled {{ color: {c["text_faint"]}; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {c["border"]};
    background: {c["input_bg"]}; }}
QCheckBox::indicator:checked {{ background: {c["accent"]}; border-color: {c["accent"]};
    {check} }}
QCheckBox::indicator:disabled {{ background: {c["surface_alt"]}; }}

/* ---------- buttons ---------- */
QPushButton, QToolButton {{ background: {c["surface_alt"]}; border: 1px solid {c["border"]};
    border-radius: {rs}px; padding: 8px 14px; font-weight: 500; }}
QPushButton:hover, QToolButton:hover {{ background: {c["hover"]}; }}
QPushButton:pressed {{ background: {c["border"]}; }}
QPushButton:disabled {{ color: {c["text_faint"]}; background: {c["surface"]}; }}
QPushButton[variant="primary"] {{ background: {c["accent"]}; color: {c["accent_text"]}; border: none;
    font-weight: 600; }}
QPushButton[variant="primary"]:hover {{ background: {c["accent_hover"]}; }}
QPushButton[variant="primary"]:pressed {{ background: {c["accent_pressed"]}; }}
QPushButton[variant="primary"]:disabled {{ background: {c["surface_alt"]}; color: {c["text_faint"]}; }}
QPushButton[variant="hero"] {{ background: {c["accent"]}; color: {c["accent_text"]}; border: none;
    font-weight: 650; font-size: 11.5pt; padding: 12px 22px; border-radius: {r}px; }}
QPushButton[variant="hero"]:hover {{ background: {c["accent_hover"]}; }}
QPushButton[variant="hero"]:pressed {{ background: {c["accent_pressed"]}; }}
QPushButton[variant="hero"]:disabled {{ background: {c["surface_alt"]}; color: {c["text_faint"]}; }}
QPushButton[variant="ghost"], QToolButton[variant="ghost"] {{ background: transparent; border: none;
    color: {c["text_muted"]}; padding: 6px 8px; }}
QPushButton[variant="ghost"]:hover, QToolButton[variant="ghost"]:hover {{ background: {c["hover"]};
    color: {c["text"]}; }}
QPushButton[variant="danger"] {{ color: {c["danger"]}; }}

/* ---------- progress ---------- */
QProgressBar {{ background: {c["surface_alt"]}; border: none; border-radius: 3px; max-height: 6px;
    min-height: 6px; }}
QProgressBar::chunk {{ background: {c["accent"]}; border-radius: 3px; }}
QProgressBar[state="completed"]::chunk {{ background: {c["success"]}; }}
QProgressBar[state="failed"]::chunk {{ background: {c["danger"]}; }}
QProgressBar[state="cancelled"]::chunk {{ background: {c["text_faint"]}; }}

/* ---------- lists / scroll ---------- */
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c["border"]}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {c["text_faint"]}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    height: 0; background: none; }}
QListWidget {{ background: {c["surface"]}; border: 1px solid {c["border"]}; border-radius: {r}px;
    padding: 4px; }}
QListWidget::item {{ padding: 6px; border-radius: {rs}px; }}
QListWidget::item:hover {{ background: {c["hover"]}; }}
QListWidget::item:selected {{ background: {c["accent_soft"]}; color: {c["text"]}; }}

QDialog {{ background: {c["bg"]}; }}
QMenu {{ background: {c["surface_alt"]}; border: 1px solid {c["border"]}; border-radius: {rs}px; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 5px; }}
QMenu::item:selected {{ background: {c["accent_soft"]}; }}
QMessageBox {{ background: {c["bg"]}; }}
"""


def apply_theme(app: QApplication, name: str) -> Theme:
    theme = get_theme(name)
    font = QFont(pick_font_family())
    font.setPointSizeF(10)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    app.setFont(font)
    app.setStyle("Fusion")  # consistent base look on every OS

    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: theme.bg,
        QPalette.ColorRole.WindowText: theme.text,
        QPalette.ColorRole.Base: theme.input_bg,
        QPalette.ColorRole.AlternateBase: theme.surface_alt,
        QPalette.ColorRole.Text: theme.text,
        QPalette.ColorRole.Button: theme.surface_alt,
        QPalette.ColorRole.ButtonText: theme.text,
        QPalette.ColorRole.Highlight: theme.accent,
        QPalette.ColorRole.HighlightedText: theme.accent_text,
        QPalette.ColorRole.ToolTipBase: theme.surface_alt,
        QPalette.ColorRole.ToolTipText: theme.text,
        QPalette.ColorRole.PlaceholderText: theme.text_faint,
        QPalette.ColorRole.Link: theme.accent,
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color[:7]))
    palette.setColor(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(theme.text_faint)
    )
    palette.setColor(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(theme.text_faint)
    )
    app.setPalette(palette)
    from ryuk.gui.icons import icon_file

    check = icon_file("check", theme.accent_text).as_posix()
    chevron = icon_file("chevron-down", theme.text_muted).as_posix()
    app.setStyleSheet(stylesheet(theme, check, chevron))
    app.setProperty("ryukTheme", theme.name)
    return theme


def current_theme() -> Theme:
    app = QApplication.instance()
    name = app.property("ryukTheme") if app is not None else None
    return get_theme(str(name) if name else "dark")


def repolish(widget: object) -> None:
    """Re-apply the stylesheet after changing a dynamic property."""
    style = widget.style()  # type: ignore[attr-defined]
    style.unpolish(widget)
    style.polish(widget)
