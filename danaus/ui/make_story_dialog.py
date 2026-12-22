# SPDX-License-Identifier: GPL-2.0-or-later
"""First step of Make my story: which layers matter, and what drives the mood."""

from __future__ import annotations

from qgis.core import QgsProject
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QVBoxLayout,
)

from ..flow import propose
from . import brand
from .brand import tr
from .why_mood import EFFECT_TEXT


class MakeStoryDialog(QDialog):
    def __init__(self, parent=None, project=None, visible_ids=None, keep_chapters=0):
        super().__init__(parent)
        self.project = project or QgsProject.instance()
        self.setWindowTitle(tr("Make my story"))
        self.resize(460, 520)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("Which layers matter to this story?")))
        self.layers = QListWidget()
        self.layers.setAccessibleName(tr("Layers"))
        visible = set(visible_ids if visible_ids is not None else self.project.mapLayers())
        for layer_id, layer in self.project.mapLayers().items():
            item = QListWidgetItem(layer.name())
            item.setData(Qt.ItemDataRole.UserRole, layer_id)
            item.setCheckState(
                Qt.CheckState.Checked if layer_id in visible else Qt.CheckState.Unchecked
            )
            self.layers.addItem(item)
        self.layers.itemChanged.connect(self._refresh_drivers)
        layout.addWidget(self.layers, 1)

        bookmarks = len(self.project.bookmarkManager().bookmarks())
        if keep_chapters:
            source = tr("Your {} chapters stay as they are.").format(keep_chapters)
        elif bookmarks:
            source = tr("Chapters will come from your {} spatial bookmarks.").format(bookmarks)
        else:
            source = tr("Chapters will come from selected features, map themes or the map extent.")
        note = QLabel(source)
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {brand.muted()};")
        layout.addWidget(note)

        layout.addWidget(QLabel(tr("Suggested mood drivers. Untick any that seem wrong:")))
        self.drivers = QListWidget()
        self.drivers.setAccessibleName(tr("Suggested mood drivers"))
        self.drivers.setMaximumHeight(120)
        layout.addWidget(self.drivers)
        self.driver_objects = []

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Make my story"))
        buttons.accepted.connect(self._go)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._refresh_drivers()

    def chosen_layers(self) -> list:
        return [
            self.layers.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.layers.count())
            if self.layers.item(i).checkState() == Qt.CheckState.Checked
        ]

    def _refresh_drivers(self, *args) -> None:
        self.driver_objects = propose.suggest_drivers(self.project, self.chosen_layers())
        self.drivers.clear()
        for driver in self.driver_objects:
            item = QListWidgetItem(f"{driver.label}: {tr(EFFECT_TEXT[driver.effect])}")
            item.setCheckState(Qt.CheckState.Checked)
            self.drivers.addItem(item)

    def chosen_drivers(self) -> list:
        return [
            driver
            for i, driver in enumerate(self.driver_objects)
            if self.drivers.item(i).checkState() == Qt.CheckState.Checked
        ]

    def _go(self) -> None:
        if not self.chosen_layers():
            QMessageBox.information(self, self.windowTitle(), tr("Choose at least one layer."))
            return
        self.accept()
