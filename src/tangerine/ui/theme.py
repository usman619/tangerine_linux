import atexit
import os
import shutil
import tempfile
from dataclasses import dataclass

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPainter

FONT_FAMILIES = ["Inter", "Cantarell", "Ubuntu", "Noto Sans", "DejaVu Sans", "sans-serif"]


@dataclass(frozen=True)
class DesignTokens:
    # Surfaces (dark glass)
    BG_BASE: str = "#0B0D13"
    BG_SURFACE: str = "#12151E"
    BG_ELEVATED: str = "#1A1E2B"
    BG_HOVER: str = "#232838"
    BG_GLASS: str = "rgba(22, 26, 38, 215)"

    # Borders
    BORDER_SUBTLE: str = "#262B3D"
    BORDER_STRONG: str = "#3B425B"
    BORDER_FOCUS: str = "#FF7E14"

    # Text
    TEXT_PRIMARY: str = "#F3F4F6"
    TEXT_SECONDARY: str = "#A6ADBB"
    TEXT_MUTED: str = "#6B7280"

    # Brand & wheel accents
    ACCENT_CONVERT: str = "#FF7E14"   # tangerine
    ACCENT_TOOLS: str = "#0EA5E9"     # sky
    ACCENT_ACTIONS: str = "#8B5CF6"   # violet
    SUCCESS: str = "#10B981"
    WARNING: str = "#F59E0B"
    DANGER: str = "#EF4444"
    INFO: str = "#0EA5E9"

    SPACE_1: int = 4
    SPACE_2: int = 8
    SPACE_3: int = 12
    SPACE_4: int = 16
    SPACE_6: int = 24
    RADIUS_SM: int = 6
    RADIUS_MD: int = 10
    RADIUS_LG: int = 14


TOKENS = DesignTokens()

MODE_COLORS = {
    "CONVERT": QColor(TOKENS.ACCENT_CONVERT),
    "TOOLS": QColor(TOKENS.ACCENT_TOOLS),
    "ACTIONS": QColor(TOKENS.ACCENT_ACTIONS),
}
MODE_TITLES = {"CONVERT": "Convert", "TOOLS": "Tools", "ACTIONS": "Actions"}


def mode_color(mode: str) -> QColor:
    return QColor(MODE_COLORS.get(mode, MODE_COLORS["CONVERT"]))


def ui_font(point_size: float = 10, weight: QFont.Weight = QFont.Weight.Normal,
            letter_spacing: float = 0.0) -> QFont:
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setPointSizeF(point_size)
    f.setWeight(weight)
    if letter_spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, letter_spacing)
    return f


_ASSET_DIR: str | None = None


def _asset(icon: str, color: str, size: int = 16, stroke: float = 2.6) -> str:
    """Render a glyph to a PNG that QSS can reference (combo arrows, checkmarks)."""
    global _ASSET_DIR
    if _ASSET_DIR is None:
        _ASSET_DIR = tempfile.mkdtemp(prefix="tangerine-ui-")
        atexit.register(shutil.rmtree, _ASSET_DIR, True)
    path = os.path.join(_ASSET_DIR, f"{icon.replace(' ', '_')}_{color.lstrip('#')}.png")
    if not os.path.exists(path):
        from tangerine.ui.icons import VectorIconEngine

        img = QImage(size * 2, size * 2, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        VectorIconEngine.draw(p, icon, QPointF(size, size), size * 1.7, QColor(color), stroke)
        p.end()
        img.save(path, "PNG")
    return path.replace(os.sep, "/")


def get_app_stylesheet(accent: str = TOKENS.ACCENT_CONVERT) -> str:
    t = TOKENS
    chevron = _asset("CHEVRON DOWN", t.TEXT_SECONDARY)
    tick = _asset("TICK", "#FFFFFF", stroke=3.0)
    families = ", ".join(f"'{f}'" if " " in f else f for f in FONT_FAMILIES)
    return f"""
    QDialog, QWidget#Surface {{
        background-color: {t.BG_SURFACE};
        color: {t.TEXT_PRIMARY};
        font-family: {families};
        font-size: 13px;
    }}
    QWidget {{ color: {t.TEXT_PRIMARY}; }}
    QFrame#Card {{
        background-color: {t.BG_ELEVATED};
        border: 1px solid {t.BORDER_SUBTLE};
        border-radius: {t.RADIUS_MD}px;
    }}
    QFrame#Section {{
        background-color: {t.BG_ELEVATED};
        border: 1px solid {t.BORDER_SUBTLE};
        border-radius: {t.RADIUS_MD}px;
    }}
    QFrame#Divider {{ background: {t.BORDER_SUBTLE}; max-height: 1px; min-height: 1px; border: none; }}
    QLabel {{ color: {t.TEXT_PRIMARY}; background: transparent; }}
    QLabel#MutedLabel {{ color: {t.TEXT_SECONDARY}; font-size: 12px; }}
    QLabel#HintLabel {{ color: {t.TEXT_MUTED}; font-size: 11px; }}
    QLabel#HeadingLabel {{ font-size: 15px; font-weight: 600; }}
    QLabel#TitleLabel {{ font-size: 17px; font-weight: 700; }}
    QLabel#SectionTitle {{
        color: {t.TEXT_MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px;
    }}
    QLabel#ValueLabel {{ color: {accent}; font-weight: 600; }}
    QLabel#Kbd {{
        background: {t.BG_BASE}; border: 1px solid {t.BORDER_STRONG}; border-bottom-width: 2px;
        border-radius: 5px; padding: 1px 7px; font-size: 11px; font-weight: 700;
        color: {t.TEXT_PRIMARY};
    }}
    QLabel#Badge {{
        border-radius: 9px; padding: 1px 8px; font-size: 11px; font-weight: 700;
    }}

    QPushButton {{
        background-color: {t.BG_ELEVATED};
        color: {t.TEXT_PRIMARY};
        border: 1px solid {t.BORDER_SUBTLE};
        border-radius: {t.RADIUS_SM}px;
        padding: 6px 14px;
        font-weight: 500;
    }}
    QPushButton:hover {{ background-color: {t.BG_HOVER}; border-color: {t.BORDER_STRONG}; }}
    QPushButton:pressed {{ background-color: #161924; }}
    QPushButton:disabled {{ color: {t.TEXT_MUTED}; border-color: {t.BORDER_SUBTLE}; }}
    QPushButton:focus {{ border-color: {accent}; }}
    QPushButton#PrimaryButton {{
        background-color: {accent}; color: #FFFFFF; border: 1px solid {accent}; font-weight: 600;
    }}
    QPushButton#PrimaryButton:hover {{ background-color: {QColor(accent).lighter(112).name()}; }}
    QPushButton#PrimaryButton:pressed {{ background-color: {QColor(accent).darker(115).name()}; }}
    QPushButton#GhostButton {{ background: transparent; border: none; color: {t.TEXT_SECONDARY}; padding: 4px 8px; }}
    QPushButton#GhostButton:hover {{ color: {t.TEXT_PRIMARY}; background: {t.BG_HOVER}; }}
    QPushButton#Segment {{
        background: {t.BG_BASE}; border: 1px solid {t.BORDER_SUBTLE}; border-radius: 0px;
        padding: 6px 12px; color: {t.TEXT_SECONDARY};
    }}
    QPushButton#Segment:hover {{ color: {t.TEXT_PRIMARY}; }}
    QPushButton#Segment:checked {{
        background: {QColor(accent).darker(160).name()}; color: #FFFFFF; border-color: {accent};
    }}
    QPushButton#Chip {{
        background: {t.BG_BASE}; border: 1px solid {t.BORDER_SUBTLE}; border-radius: 13px;
        padding: 4px 12px; color: {t.TEXT_SECONDARY}; font-size: 12px;
    }}
    QPushButton#Chip:hover {{ color: {t.TEXT_PRIMARY}; border-color: {t.BORDER_STRONG}; }}
    QPushButton#Chip:checked {{ color: #FFFFFF; border-color: {accent}; background: {QColor(accent).darker(170).name()}; }}

    QProgressBar {{
        border: none; border-radius: 3px; background-color: {t.BG_BASE};
        max-height: 6px; min-height: 6px; text-align: center; color: transparent;
    }}
    QProgressBar::chunk {{ background-color: {accent}; border-radius: 3px; }}

    QSlider::groove:horizontal {{ height: 6px; background: {t.BG_BASE}; border-radius: 3px; }}
    QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 3px; }}
    QSlider::handle:horizontal {{
        background: #FFFFFF; border: 2px solid {accent}; width: 14px; height: 14px;
        margin: -6px 0; border-radius: 9px;
    }}

    QSpinBox, QDoubleSpinBox, QComboBox, QLineEdit {{
        background-color: {t.BG_BASE}; color: {t.TEXT_PRIMARY};
        border: 1px solid {t.BORDER_SUBTLE}; border-radius: {t.RADIUS_SM}px;
        padding: 5px 8px; selection-background-color: {accent};
    }}
    QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QLineEdit:focus {{ border-color: {accent}; }}
    QComboBox::drop-down {{ border: none; width: 24px; }}
    QComboBox::down-arrow {{ image: url({chevron}); width: 12px; height: 12px; }}
    QComboBox QAbstractItemView {{
        background: {t.BG_ELEVATED}; border: 1px solid {t.BORDER_STRONG};
        selection-background-color: {accent}; outline: none; padding: 4px;
    }}

    QCheckBox, QRadioButton {{ spacing: 8px; color: {t.TEXT_PRIMARY}; background: transparent; }}
    QCheckBox::indicator {{
        width: 16px; height: 16px; border-radius: 4px;
        border: 1px solid {t.BORDER_STRONG}; background: {t.BG_BASE};
    }}
    QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent}; image: url({tick}); }}
    QRadioButton::indicator {{
        width: 14px; height: 14px; border-radius: 8px;
        border: 1px solid {t.BORDER_STRONG}; background: {t.BG_BASE};
    }}
    QRadioButton::indicator:checked {{ background: {accent}; border: 1px solid {accent}; }}

    QListWidget {{
        background: transparent; border: none; outline: none;
    }}
    QListWidget::item {{ border-radius: 8px; padding: 4px; color: {t.TEXT_PRIMARY}; }}
    QListWidget::item:hover {{ background: {t.BG_HOVER}; }}
    QListWidget::item:selected {{ background: {QColor(accent).darker(170).name()}; }}

    QMenu {{
        background-color: {t.BG_SURFACE}; color: {t.TEXT_PRIMARY};
        border: 1px solid {t.BORDER_SUBTLE}; border-radius: {t.RADIUS_SM}px; padding: 4px;
    }}
    QMenu::item {{ padding: 6px 22px 6px 10px; border-radius: 4px; }}
    QMenu::item:selected {{ background-color: {accent}; color: #FFFFFF; }}
    QMenu::item:disabled {{ color: {t.TEXT_MUTED}; }}
    QMenu::separator {{ height: 1px; background: {t.BORDER_SUBTLE}; margin: 4px 6px; }}
    QMenu::icon {{ padding-left: 6px; }}

    QToolTip {{
        background: {t.BG_ELEVATED}; color: {t.TEXT_PRIMARY};
        border: 1px solid {t.BORDER_STRONG}; padding: 4px 8px; border-radius: 4px;
    }}
    QScrollArea {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {t.BORDER_STRONG}; min-height: 24px; border-radius: 4px; }}
    QScrollBar::handle:vertical:hover {{ background: {t.TEXT_MUTED}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    """
