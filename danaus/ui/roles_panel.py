# SPDX-License-Identifier: GPL-2.0-or-later
"""The Layer roles section of the Danaus panel, with Colour points by.

Names and order match the Danaus training workbook, Module 2.
"""

from __future__ import annotations

import contextlib

from qgis.core import QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QGridLayout,
    QLabel,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import roles
from ..themes import styles
from ..themes.library import ThemeLibrary
from . import brand
from .brand import tr

ROLE_LABELS = {
    roles.BOUNDARY: "Boundary",
    roles.ZONE: "Zone",
    roles.POINTS: "Points",
    roles.ROUTE: "Route",
    roles.LINES: "Lines",
    roles.BACKGROUND: "Background",
}


class RolesPanel(QWidget):
    roleChanged = pyqtSignal(str, str)  # noqa: N815 (layer id, role)

    def __init__(self, project: QgsProject | None = None, parent=None, library=None):
        super().__init__(parent)
        self.project = project or QgsProject.instance()
        self.library = library or ThemeLibrary()
        self.combos = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.toggle = QToolButton()
        self.toggle.setText(tr("Layer roles"))
        self.toggle.setCheckable(True)
        self.toggle.setChecked(True)
        self.toggle.setToolButtonStyle(self.toggle.toolButtonStyle())
        self.toggle.setAccessibleName(tr("Show or hide layer roles"))
        self.toggle.toggled.connect(self._set_open)
        layout.addWidget(self.toggle)

        self.body = QWidget()
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        self.grid = QGridLayout()
        self.grid.setColumnStretch(0, 1)
        body.addLayout(self.grid)
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet(
            "background: #FBE7DF; color: #343231; border-radius: 4px; padding: 6px;"
        )
        self.warning.hide()
        body.addWidget(self.warning)
        self.colour_label = QLabel(tr("Colour points by"))
        self.colour_by = QComboBox()
        self.colour_by.setAccessibleName(tr("Colour points by"))
        self.colour_label.setBuddy(self.colour_by)
        self.colour_by.activated.connect(self._colour)
        body.addWidget(self.colour_label)
        body.addWidget(self.colour_by)
        self.empty = QLabel(tr("Add layers to your project to give them roles."))
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet(f"color: {brand.muted()};")
        body.addWidget(self.empty)
        layout.addWidget(self.body)

        # legendLayersAdded comes after QGIS puts the layer in the layer list; layersAdded
        # comes before, so a new layer would go unnoticed.
        self.project.legendLayersAdded.connect(self.refresh)
        self.project.layersRemoved.connect(self.refresh)
        self.project.readProject.connect(self.refresh)
        self.project.cleared.connect(self.refresh)
        self.refresh()

    def disconnect_project(self) -> None:
        for signal in (self.project.legendLayersAdded, self.project.layersRemoved,
                       self.project.readProject, self.project.cleared):
            with contextlib.suppress(TypeError):
                signal.disconnect(self.refresh)

    def _set_open(self, open_: bool) -> None:
        self.body.setVisible(open_)

    def _layers(self) -> list:
        tree = self.project.layerTreeRoot()
        return [node.layer() for node in tree.findLayers() if node.layer() is not None]

    def refresh(self, *args) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.combos = {}
        layers = self._layers()
        roles.assign_missing(layers)
        for row, layer in enumerate(layers):
            name = QLabel(layer.name())
            combo = QComboBox()
            combo.setAccessibleName(tr("Role for {}").format(layer.name()))
            for role in roles.ROLES:
                combo.addItem(tr(ROLE_LABELS[role]), role)
            combo.setCurrentIndex(max(0, combo.findData(roles.role_of(layer))))
            combo.activated.connect(lambda _=0, lyr=layer, c=combo: self._set(lyr, c))
            name.setBuddy(combo)
            self.grid.addWidget(name, row, 0)
            self.grid.addWidget(combo, row, 1)
            self.combos[layer.id()] = combo
        self.empty.setVisible(not layers)
        self._refresh_colour()
        self._refresh_warning()

    def _set(self, layer, combo) -> None:
        roles.set_role(layer, combo.currentData())
        theme = self._theme_of(layer)
        if theme is not None:  # a themed layer follows its new role straight away
            styles.apply_theme(theme, [layer])
        self.project.setDirty(True)
        self.roleChanged.emit(layer.id(), combo.currentData())
        self._refresh_colour()
        self._refresh_warning()

    def _theme_of(self, layer):
        """The theme this layer is styled by, or None if it still has its own style."""
        theme_id = styles.applied_theme(layer)
        return self.library.get(theme_id) if theme_id else None

    def points_layer(self) -> QgsVectorLayer | None:
        return next(
            (lyr for lyr in self._layers()
             if isinstance(lyr, QgsVectorLayer) and roles.role_of(lyr) == roles.POINTS),
            None,
        )

    def _refresh_colour(self) -> None:
        layer = self.points_layer()
        self.colour_by.clear()
        self.colour_by.addItem(tr("One colour"), "")
        if layer is not None:
            for field in layer.fields():
                if not field.name().startswith("_"):
                    self.colour_by.addItem(field.name(), field.name())
            renderer = layer.renderer()
            current = renderer.classAttribute() if hasattr(renderer, "classAttribute") else ""
            self.colour_by.setCurrentIndex(max(0, self.colour_by.findData(current)))
        for widget in (self.colour_label, self.colour_by):
            widget.setVisible(layer is not None)

    def _colour(self) -> None:
        layer = self.points_layer()
        field = self.colour_by.currentData()
        if layer is None:
            return
        theme = self._theme_of(layer)
        if not field:
            styles.one_colour(theme, layer)
        elif theme is None:
            roles.colour_points_by(layer, field)
        else:
            base = styles.symbol_for(roles._geometry(layer), theme.role(roles.POINTS)["web"])
            roles.colour_points_by(layer, field, theme.palette, base=base)
        self.project.setDirty(True)

    def _refresh_warning(self) -> None:
        messages = [roles.sensitive_warning(lyr) for lyr in self._layers()]
        messages = [m for m in messages if m]
        self.warning.setText(tr(messages[0]) if messages else "")
        self.warning.setVisible(bool(messages))
