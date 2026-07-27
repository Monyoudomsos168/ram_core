"""Colour tokens and the application stylesheet.

The two data-series colours were validated as a categorical pair against this
file's ``SURFACE`` on the all-pairs gate (CVD ΔE 26.8, normal-vision ΔE 31.8,
both ≥ 3:1 contrast). Charts are small multiples, so each plot uses a single
hue and the card title carries identity — no legend, no cycled hues.

The status colours are a reserved set, never used for a data series, and always
shipped alongside an icon or a word so colour never carries meaning on its own.
"""

from __future__ import annotations

# --- surfaces ---------------------------------------------------------------
BG = "#0A0D13"          # page plane
SURFACE = "#141A24"     # cards, chart surface
SURFACE_ALT = "#1C2432"  # inputs, hover
SURFACE_HI = "#232C3C"  # pressed / selected
BORDER = "#262F3F"
BORDER_SOFT = "#1E2633"
GRID = "#1F2734"        # chart gridlines, hairline

# --- ink --------------------------------------------------------------------
TEXT = "#E9EEF7"
TEXT_2 = "#98A3B7"
TEXT_MUTED = "#667287"

# --- data series (validated pair) -------------------------------------------
SERIES_1 = "#3987e5"    # every small-multiple chart; primary action
SERIES_2 = "#d95926"    # the one overlaid comparison series

# --- status (reserved; always paired with an icon or label) -----------------
GOOD = "#0ca30c"
WARNING = "#fab219"
SERIOUS = "#ec835a"
CRITICAL = "#d03b3b"

ACCENT = SERIES_1
ACCENT_HOVER = "#4d95ea"
ACCENT_PRESSED = "#2f74c9"
DANGER = CRITICAL
DANGER_HOVER = "#dc5050"
DANGER_PRESSED = "#b73232"

FONT_FAMILY = '"Segoe UI", system-ui, -apple-system, sans-serif'
MONO_FAMILY = '"Cascadia Mono", "Consolas", "Courier New", monospace'


def temperature_status(celsius: float) -> tuple[str, str]:
    """Map a temperature to a (colour, word) pair.

    Returning the word too is the point: the colour never carries the meaning
    by itself.
    """
    if celsius >= 95:
        return CRITICAL, "Critical"
    if celsius >= 85:
        return SERIOUS, "Hot"
    if celsius >= 75:
        return WARNING, "Warm"
    return GOOD, "Normal"


def load_status(percent: float) -> tuple[str, str]:
    """Colour + word for a 0-100 utilisation figure."""
    if percent >= 95:
        return CRITICAL, "Saturated"
    if percent >= 80:
        return WARNING, "Heavy"
    if percent >= 40:
        return SERIES_1, "Active"
    return TEXT_2, "Light"


STYLESHEET = f"""
* {{
    font-family: {FONT_FAMILY};
    font-size: 13px;
    color: {TEXT};
}}

QWidget#Root, QMainWindow {{
    background: {BG};
}}

/* ----------------------------------------------------------- nav rail --- */
QWidget#NavRail {{
    background: {SURFACE};
    border-right: 1px solid {BORDER};
}}
QLabel#BrandName {{
    font-size: 17px;
    font-weight: 600;
    letter-spacing: 0.5px;
}}
QLabel#BrandVersion {{
    font-size: 11px;
    color: {TEXT_MUTED};
}}

/* -------------------------------------------------------------- cards --- */
QFrame#Card {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QFrame#CardFlat {{
    background: transparent;
    border: none;
}}
QLabel#CardTitle {{
    font-size: 13px;
    font-weight: 600;
    color: {TEXT};
}}
QLabel#CardSubtitle {{
    font-size: 11px;
    color: {TEXT_MUTED};
}}
QLabel#TileLabel {{
    font-size: 11px;
    color: {TEXT_2};
}}
QLabel#TileValue {{
    font-size: 26px;
    font-weight: 600;
    color: {TEXT};
}}
QLabel#TileUnit {{
    font-size: 12px;
    color: {TEXT_MUTED};
}}
QLabel#HeroValue {{
    font-size: 48px;
    font-weight: 600;
    color: {TEXT};
}}
QLabel#SectionTitle {{
    font-size: 15px;
    font-weight: 600;
}}
QLabel#SectionHint, QLabel#FieldHint {{
    font-size: 11px;
    color: {TEXT_MUTED};
}}
QLabel#PageTitle {{
    font-size: 22px;
    font-weight: 600;
}}
QLabel#PageSubtitle {{
    font-size: 12px;
    color: {TEXT_2};
}}
QLabel#Muted {{
    color: {TEXT_MUTED};
}}

/* ------------------------------------------------------------ buttons --- */
QPushButton {{
    background: {SURFACE_ALT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 7px 14px;
    color: {TEXT};
}}
QPushButton:hover {{ background: {SURFACE_HI}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: {TEXT_MUTED}; background: {SURFACE}; }}

QPushButton#PrimaryButton {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
    color: #ffffff;
    font-weight: 600;
    padding: 10px 22px;
    font-size: 14px;
}}
QPushButton#PrimaryButton:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#PrimaryButton:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton#PrimaryButton:disabled {{
    background: {SURFACE_ALT}; border-color: {BORDER}; color: {TEXT_MUTED};
}}

QPushButton#DangerButton {{
    background: {DANGER};
    border: 1px solid {DANGER};
    color: #ffffff;
    font-weight: 600;
    padding: 10px 22px;
    font-size: 14px;
}}
QPushButton#DangerButton:hover {{ background: {DANGER_HOVER}; border-color: {DANGER_HOVER}; }}
QPushButton#DangerButton:pressed {{ background: {DANGER_PRESSED}; }}

/* ------------------------------------------------------------- inputs --- */
QSpinBox, QDoubleSpinBox, QLineEdit, QComboBox {{
    background: {SURFACE_ALT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 8px;
    selection-background-color: {ACCENT};
}}
QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus, QComboBox:focus {{
    border-color: {ACCENT};
}}
QSpinBox:disabled, QDoubleSpinBox:disabled, QLineEdit:disabled, QComboBox:disabled {{
    color: {TEXT_MUTED};
}}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 16px;
    background: transparent;
    border: none;
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_ALT};
    border: 1px solid {BORDER};
    selection-background-color: {ACCENT};
    outline: none;
}}

QSlider::groove:horizontal {{
    height: 4px;
    background: {SURFACE_HI};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {ACCENT};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {TEXT};
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}}
QSlider::handle:horizontal:disabled {{ background: {TEXT_MUTED}; }}
QSlider::sub-page:horizontal:disabled {{ background: {BORDER}; }}

/* -------------------------------------------------------------- lists --- */
QPlainTextEdit#LogView {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 8px;
    font-family: {MONO_FAMILY};
    font-size: 12px;
    selection-background-color: {ACCENT};
}}

QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{
    background: transparent; width: 10px; margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {SURFACE_HI}; border-radius: 5px; min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: {BORDER}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{
    background: {SURFACE_HI}; border-radius: 5px; min-width: 30px;
}}

QToolTip {{
    background: {SURFACE_ALT};
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 5px 7px;
    border-radius: 5px;
}}

QCheckBox::indicator {{
    width: 16px; height: 16px;
    border: 1px solid {BORDER};
    border-radius: 4px;
    background: {SURFACE_ALT};
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
}}

QDialog {{ background: {BG}; }}
"""
