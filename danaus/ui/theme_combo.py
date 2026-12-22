# SPDX-License-Identifier: GPL-2.0-or-later
"""A theme chooser for forms, and the one place a story's theme is set."""

from __future__ import annotations

from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtWidgets import QComboBox

from ..themes.library import ThemeLibrary
from .brand import tr
from .theme_panel import thumbnail_icon


def theme_combo(current_id: str, library: ThemeLibrary | None = None) -> QComboBox:
    library = library or ThemeLibrary()
    combo = QComboBox()
    combo.setIconSize(QSize(48, 30))
    for theme in library.all():
        label = theme.name if theme.source == "bundled" else tr("{name} (installed)").format(
            name=theme.name)
        combo.addItem(thumbnail_icon(theme, 48), label, theme.id)
    combo.setCurrentIndex(max(0, combo.findData(current_id)))
    combo.setAccessibleName(tr("Theme"))
    return combo


def choose(story, theme_id: str, library: ThemeLibrary | None = None) -> None:
    """Point the story at a theme. Colour and motion changes belong to the theme they were
    made for, but a layout the author picked suits the story, so it stays."""
    theme = (library or ThemeLibrary()).get(theme_id)
    if theme.id != story.theme_id:
        kept = story.theme_overrides.get("layout")
        story.theme_overrides = {"layout": kept} if kept else {}
    story.theme_id, story.theme_version = theme.id, theme.version


def choose_layout(story, layout: str) -> None:
    """Set the story's layout. An empty name goes back to the theme's own."""
    overrides = {k: v for k, v in story.theme_overrides.items() if k != "layout"}
    if layout:
        overrides["layout"] = layout
    story.theme_overrides = overrides
