# SPDX-License-Identifier: GPL-2.0-or-later
"""Brand colours, icons, the wordmark and the translation helper.

The mark uses SVG clip paths, which Qt's SVG renderer ignores, so the icons are
PNGs rendered from the brand SVGs (scripts/build_brand.py draws them into docs/brand,
player/e2e/render-brand.mjs renders them).
Each size uses the detail level the brand rules give for it.
"""

from __future__ import annotations

from pathlib import Path

from qgis.PyQt.QtCore import QByteArray, QCoreApplication, QSize, Qt
from qgis.PyQt.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from qgis.PyQt.QtSvg import QSvgRenderer
from qgis.PyQt.QtWidgets import QApplication, QLabel

from ..constants import DESCRIPTION, PRODUCT_NAME, TRANSLATION_CONTEXT

ICONS = Path(__file__).resolve().parent.parent / "icons"

SKY = "#00AFF0"
GOLD = "#E3C15E"
LEAF = "#A7C77F"
CHARCOAL = "#343231"
SURFACE = "#FFFFFF"
SURFACE_ALT = "#F6F5F2"
INK_MUTED = "#67625E"
LINK = "#0077A8"
LINE = "#E2DFDA"

FONT_FAMILIES = ["Jost", "Futura", "Century Gothic", "Segoe UI", "sans-serif"]

INK_ON_DARK = "#F6F5F2"
MUTED_ON_DARK = "#C4BFBA"

# Rendered widths for each detail level, from the brand README.
SMALL = (16, 20, 24, 32, 40, 48)  # 32 px and below, with 2x copies
MEDIUM = (48, 64, 96, 128, 192)  # 48 to 96 px, with 2x copies
FULL = (128, 256)  # 128 px and up
WORDMARK = (160, 240, 320, 480, 640)  # the lockup: the mark as the D, the name and tagline
NAME = (120, 160, 240, 320)  # the lockup without its tagline, for narrow spaces


def tr(text: str) -> str:
    return QCoreApplication.translate(TRANSLATION_CONTEXT, text)


def is_dark() -> bool:
    """True when QGIS is using a dark theme, so brand ink must be reversed."""
    return QApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128


def ink() -> str:
    return INK_ON_DARK if is_dark() else CHARCOAL


def muted() -> str:
    return MUTED_ON_DARK if is_dark() else INK_MUTED


def _png(stem: str, width: int) -> Path:
    return ICONS / f"{stem}-{width}.png"


def _stem(name: str, dark: bool | None) -> str:
    dark = is_dark() if dark is None else dark
    return f"{name}-reversed" if dark else name


def icon(dark: bool | None = None) -> QIcon:
    """The toolbar and menu icon: the small mark, reversed on dark themes."""
    result = QIcon()
    for width in SMALL:
        result.addFile(str(_png(_stem("mark-small", dark), width)), QSize(width, width))
    return result


def _scaled(stem: str, sizes: tuple, width: int) -> QPixmap:
    """The sharpest rendered size for this width, allowing for high-DPI screens."""
    ratio = QApplication.instance().devicePixelRatio() if QApplication.instance() else 1.0
    wanted = width * max(1.0, ratio)
    best = next((s for s in sizes if s >= wanted), sizes[-1])
    pixmap = QPixmap(str(_png(stem, best)))
    pixmap = pixmap.scaledToWidth(round(width * ratio), Qt.TransformationMode.SmoothTransformation)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def mark_pixmap(width: int, dark: bool | None = None) -> QPixmap:
    """The mark at the detail level for its size: small, medium or full."""
    if width <= 32:
        return _scaled(_stem("mark-small", dark), SMALL, width)
    if width < 128:
        return _scaled(_stem("mark-medium", dark), MEDIUM, width)
    return _scaled(_stem("mark", dark), FULL, width)


def mark_label(width: int = 120, dark: bool | None = None) -> QLabel:
    label = QLabel()
    pixmap = mark_pixmap(width, dark)
    label.setPixmap(pixmap)
    label.setFixedSize(
        QSize(round(pixmap.width() / pixmap.devicePixelRatio()),
              round(pixmap.height() / pixmap.devicePixelRatio()))
    )
    label.setAccessibleName(PRODUCT_NAME)
    return label


class Wordmark(QLabel):
    """The logo lockup: the mark drawn as the D of DANAUS, with the tagline unless it
    would be too small to read. Reversed on dark themes."""

    def __init__(self, width: int = 160, parent=None, dark: bool | None = None,
                 tagline: bool = True):
        super().__init__(parent)
        if tagline:
            pixmap = _scaled(_stem("wordmark", dark), WORDMARK, width)
        else:
            pixmap = _scaled(_stem("name", dark), NAME, width)
        self.setPixmap(pixmap)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setAccessibleName(f"{PRODUCT_NAME}, {DESCRIPTION}")


def line_icon(name: str, size: int = 18) -> QIcon:
    """A Lucide icon drawn in the current theme's ink. Lucide icons don't clip."""
    path = ICONS / "lucide" / f"{name}.svg"
    if not path.exists():
        return QIcon()
    svg = path.read_text(encoding="utf-8").replace("currentColor", ink())
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(painter)
    painter.end()
    return QIcon(pixmap)


def brand_font(point_size: float, weight: int = 400) -> QFont:
    font = QFont()
    if hasattr(font, "setFamilies"):
        font.setFamilies(FONT_FAMILIES)
    else:  # Qt older than 5.13
        font.setFamily(FONT_FAMILIES[0])
    font.setPointSizeF(point_size)
    font.setWeight(QFont.Weight.Normal if weight < 500 else QFont.Weight.Medium)
    return font
