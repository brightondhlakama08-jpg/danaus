# SPDX-License-Identifier: GPL-2.0-or-later
"""Small text helpers shared by the windows that talk to AFINA."""

from __future__ import annotations

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QLabel

from . import brand
from .brand import tr


def plain(text: str = "", bold: bool = False, muted: bool = False) -> QLabel:
    """A wrapped label that never reads its text as HTML: much of it comes from other people."""
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    if bold:
        label.setStyleSheet("font-weight: bold;")
    elif muted:
        label.setStyleSheet(f"color: {brand.muted()};")
    return label


def size_text(count: int) -> str:
    if count < 1024 * 1024:
        return tr("{} KB").format(max(1, round(count / 1024)))
    return tr("{} MB").format(f"{count / 1024 / 1024:.1f}")
