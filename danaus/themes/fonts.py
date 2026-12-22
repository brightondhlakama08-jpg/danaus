# SPDX-License-Identifier: GPL-2.0-or-later
"""Make a theme's own fonts available to QGIS, for print layouts and theme pictures."""

from __future__ import annotations

from qgis.PyQt.QtGui import QFontDatabase

_loaded = {}  # path: font id, so each file is loaded once


def load(theme) -> None:
    """Register the fonts inside a theme. The player embeds them itself, so web is unaffected."""
    for font in theme.data["tokens"]["fonts"].values():
        name = font.get("file")
        path = str(theme.path(name)) if name else ""
        if path and path not in _loaded and theme.path(name).suffix.lower() != ".woff2":
            _loaded[path] = QFontDatabase.addApplicationFont(path)
