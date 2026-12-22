# SPDX-License-Identifier: GPL-2.0-or-later
"""Theme thumbnails, and the Theme section of the Danaus panel.

One click on a thumbnail uses that theme for the story and restyles the map by
layer role. The story's words and the layers' data never change.
"""

from __future__ import annotations

from qgis.core import QgsProject
from qgis.PyQt.QtCore import QSize, Qt, pyqtSignal
from qgis.PyQt.QtGui import QIcon, QPixmap
from qgis.PyQt.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..flow import layouts
from ..themes import styles
from ..themes.library import ThemeLibrary
from . import brand
from .brand import tr

THUMB_RATIO = 400 / 640
TILE_STYLE = """
QToolButton {{ border: 1px solid {line}; border-radius: 6px; padding: 4px;
  background: transparent; color: {ink}; }}
QToolButton:hover {{ border: 1px solid {ink}; }}
QToolButton:checked {{ border: 2px solid {mark}; padding: 3px; font-weight: 600; }}
QToolButton:focus {{ border: 2px solid {ink}; padding: 3px; }}
"""


def thumbnail_icon(theme, width: int) -> QIcon:
    """The theme's picture, scaled once and smoothly, sharp on high-DPI screens."""
    pixmap = QPixmap(str(theme.thumbnail))
    if pixmap.isNull():
        return QIcon()
    return QIcon(pixmap.scaledToWidth(width * 2, Qt.TransformationMode.SmoothTransformation))


class ThemeTiles(QWidget):
    """Every theme in the library as a picture with its name. One can be current."""

    picked = pyqtSignal(str)  # theme id

    def __init__(self, library: ThemeLibrary, columns: int = 2, width: int = 124, parent=None):
        super().__init__(parent)
        self.library = library
        self.columns = columns
        self.thumb_width = width
        self.tiles = {}
        self.names = {}
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(6)
        self.setAccessibleName(tr("Themes"))
        self.setStyleSheet(TILE_STYLE.format(
            line="#6B6764" if brand.is_dark() else brand.LINE,
            ink=brand.ink(),
            mark=brand.SKY if brand.is_dark() else brand.LINK,
        ))
        self.reload()

    def reload(self) -> None:
        for tile in self.tiles.values():
            self.group.removeButton(tile)
            self.grid.removeWidget(tile)
            tile.deleteLater()
        self.tiles, self.names = {}, {}
        size = QSize(self.thumb_width, round(self.thumb_width * THUMB_RATIO))
        for i, theme in enumerate(self.library.all()):
            tile = QToolButton()
            tile.setCheckable(True)
            tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            tile.setIcon(thumbnail_icon(theme, self.thumb_width))
            tile.setIconSize(size)
            tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            tile.setToolTip(tr(theme.data.get("description", theme.name)))
            tile.clicked.connect(lambda _=False, tid=theme.id: self.picked.emit(tid))
            self.group.addButton(tile)
            self.grid.addWidget(tile, i // self.columns, i % self.columns)
            self.tiles[theme.id] = tile
            self.names[theme.id] = theme.name
        self.set_current("")

    def set_current(self, theme_id: str) -> None:
        # An exclusive group refuses to leave every tile unchecked.
        self.group.setExclusive(False)
        for tid, tile in self.tiles.items():
            name, current = self.names[tid], tid == theme_id
            tile.setChecked(current)
            # A tick as well as a border, so the choice never rests on colour alone.
            text = f"✓ {name}" if current else name
            tile.setText(tile.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, self.thumb_width))
            tile.setAccessibleName(
                tr("{}, selected").format(name) if current else name)
        self.group.setExclusive(True)


class ThemePanel(QWidget):
    themeChosen = pyqtSignal(str)  # noqa: N815 (theme id)
    previewRequested = pyqtSignal()  # noqa: N815
    restoreRequested = pyqtSignal()  # noqa: N815
    builderRequested = pyqtSignal()  # noqa: N815
    storeRequested = pyqtSignal()  # noqa: N815
    layoutChosen = pyqtSignal(str)  # noqa: N815 (layout id, or "" for the theme's own)

    def __init__(self, project: QgsProject | None = None, library=None, parent=None):
        super().__init__(parent)
        self.project = project or QgsProject.instance()
        self.library = library or ThemeLibrary()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.toggle = QToolButton()
        self.toggle.setText(tr("Theme"))
        self.toggle.setCheckable(True)
        self.toggle.setChecked(True)
        self.toggle.setAccessibleName(tr("Show or hide themes"))
        layout.addWidget(self.toggle)

        self.body = QWidget()
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        self.tiles = ThemeTiles(self.library)
        self.tiles.picked.connect(self.themeChosen)
        body.addWidget(self.tiles)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color: {brand.muted()};")
        body.addWidget(self.status)
        row = QHBoxLayout()
        self.preview_button = QPushButton(tr("Preview themes…"))
        self.preview_button.setToolTip(tr("Try themes on your story before you choose one"))
        self.preview_button.clicked.connect(self.previewRequested)
        self.restore_button = QPushButton(tr("Restore my styles"))
        self.restore_button.setToolTip(
            tr("Give your layers back the styles they had before you used a theme"))
        self.restore_button.clicked.connect(self.restoreRequested)
        row.addWidget(self.preview_button)
        row.addWidget(self.restore_button)
        body.addLayout(row)
        self.builder_button = QPushButton(tr("Make a theme…"))
        self.builder_button.setToolTip(
            tr("Choose your own colours, fonts and layout, or add a theme file"))
        self.builder_button.clicked.connect(self.builderRequested)
        make = QHBoxLayout()
        make.addWidget(self.builder_button)
        self.store_button = QPushButton(tr("More themes…"))
        self.store_button.setToolTip(tr("Premium themes from AFINA"))
        self.store_button.clicked.connect(self.storeRequested)
        make.addWidget(self.store_button)
        body.addLayout(make)
        self.layout_label = QLabel(tr("Story layout"))
        self.layout_choice = QComboBox()
        self.layout_choice.setAccessibleName(tr("Story layout"))
        self.layout_label.setBuddy(self.layout_choice)
        self.layout_choice.addItem("", "")
        for key in layouts.LAYOUTS:
            self.layout_choice.addItem(tr(layouts.NAMES[key]), key)
            self.layout_choice.setItemData(
                self.layout_choice.count() - 1, tr(layouts.ABOUT[key]),
                Qt.ItemDataRole.ToolTipRole)
        self.layout_choice.activated.connect(
            lambda _: self.layoutChosen.emit(self.layout_choice.currentData()))
        body.addWidget(self.layout_label)
        body.addWidget(self.layout_choice)
        self.layout_note = QLabel()
        self.layout_note.setWordWrap(True)
        self.layout_note.setStyleSheet(f"color: {brand.muted()};")
        body.addWidget(self.layout_note)
        self.suggest_button = QPushButton()
        self.suggest_button.clicked.connect(
            lambda: self.layoutChosen.emit(self.suggested))
        self.suggested = ""
        body.addWidget(self.suggest_button)
        layout.addWidget(self.body)
        self.toggle.toggled.connect(self.body.setVisible)

    def show_story(self, story) -> None:
        """Tick the story's theme and say, in words, whether the map uses it too."""
        theme = self.library.get(story.theme_id, story.theme_version)
        self.tiles.set_current(theme.id)
        used = {styles.applied_theme(lyr) for lyr in self.project.mapLayers().values()} - {""}
        self.restore_button.setVisible(bool(used))
        if theme.id != story.theme_id:
            text = tr("This story's theme isn't installed here, so it shows in {}.").format(
                theme.name)
        elif used == {theme.id}:
            text = tr("Your story and map use {}.").format(theme.name)
        else:
            text = tr("Your story uses {}. Click it to style your map to match.").format(
                theme.name)
        self.status.setText(text)
        self._show_layout(theme, story)

    def _show_layout(self, theme, story) -> None:
        """The layout in use, what it needs, and a better one if the data suggests it."""
        chosen = story.theme_overrides.get("layout", "")
        self.layout_choice.setItemText(
            0, tr("The theme's own ({})").format(tr(layouts.NAMES[theme.layout])))
        self.layout_choice.setCurrentIndex(max(0, self.layout_choice.findData(chosen)))
        current = chosen if chosen in layouts.LAYOUTS else theme.layout
        note = tr(layouts.problem(current, self.project, story)) or tr(layouts.ABOUT[current])
        idea = layouts.suggest(self.project, story)
        offer = idea is not None and idea.layout != current
        if offer:
            note = f"{note}\n{tr(idea.reason)}"
        self.layout_note.setText(note)
        self.suggested = idea.layout if offer else ""
        self.suggest_button.setVisible(offer and idea.ready)
        if offer:
            self.suggest_button.setText(tr("Use {}").format(tr(layouts.NAMES[idea.layout])))
