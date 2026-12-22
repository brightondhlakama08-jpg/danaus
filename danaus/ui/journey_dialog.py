# SPDX-License-Identifier: GPL-2.0-or-later
"""Make a route from points: choose the layer and its times, and see what comes out."""

from __future__ import annotations

from pathlib import Path

from qgis.core import QgsProject, QgsVectorLayer
from qgis.gui import QgsFileWidget
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout,
)

from .. import roles
from ..flow import journeys
from . import brand
from .brand import tr


class JourneyDialog(QDialog):
    def __init__(self, parent=None, project: QgsProject | None = None):
        super().__init__(parent)
        self.project = project or QgsProject.instance()
        self.found = []  # the journeys these settings give
        self.groups = {}
        self.jumps = 0  # points left out as GPS errors
        self.setWindowTitle(tr("Make a route from points"))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        intro = QLabel(tr("Joins points in time order into a route, and finds where the "
                          "journey stopped. Your points aren't changed."))
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self.layer = QComboBox()
        for layer in self.project.mapLayers().values():
            if isinstance(layer, QgsVectorLayer) and roles._geometry(layer) == "point":
                self.layer.addItem(layer.name(), layer.id())
        self.time = QComboBox()
        self.track = QComboBox()
        self.place = QComboBox()
        form.addRow(tr("Points"), self.layer)
        form.addRow(tr("Time"), self.time)
        form.addRow(tr("One route for each"), self.track)
        form.addRow(tr("Name stops by"), self.place)

        self.person = QCheckBox(tr("These points follow a person"))
        self.person.setChecked(True)
        self.person.setToolTip(tr("Hides the start and end, which can lead to someone's home, "
                                  "and leaves out who it was."))
        self.hide_m = self._spin(50, 5000, 200, tr(" m"))
        form.addRow(self.person)
        form.addRow(tr("Hide around the start and end"), self.hide_m)
        self.gap = self._spin(0, 10080, 0, tr(" min"))
        self.gap.setSpecialValueText(tr("Never split"))
        form.addRow(tr("Split after no points for"), self.gap)
        self.stop_min = self._spin(1, 1440, 30, tr(" min"))
        self.radius = self._spin(10, 10000, 100, tr(" m"))
        form.addRow(tr("A stop lasts at least"), self.stop_min)
        form.addRow(tr("A stop stays within"), self.radius)

        self.colour = QComboBox()
        for label, key in ((tr("The theme's route style"), ""),
                           (tr("Time, light to dark"), "time"),
                           (tr("Speed, light to dark"), "speed")):
            self.colour.addItem(label, key)
        form.addRow(tr("Colour the route by"), self.colour)
        self.file = QgsFileWidget()
        self.file.setStorageMode(QgsFileWidget.StorageMode.SaveFile)
        self.file.setFilter(tr("GeoPackage (*.gpkg)"))
        self.file.setConfirmOverwrite(False)  # routes are added; nothing is replaced
        if self.project.homePath():
            self.file.setFilePath(str(Path(self.project.homePath()) / "journeys.gpkg"))
        form.addRow(tr("Save to"), self.file)
        self.add_chapters = QCheckBox(tr("Add a chapter for each stop"))
        self.add_chapters.setChecked(True)
        form.addRow(self.add_chapters)
        layout.addLayout(form)

        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setAccessibleName(tr("What you'll get"))
        layout.addWidget(self.summary)
        note = QLabel(tr("Hiding only changes the new route. Turn off the points layer in your "
                         "chapters, or it will still show every place."))
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {brand.muted()};")
        self.note = note
        layout.addWidget(note)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText(tr("Make the route"))
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.layer.currentIndexChanged.connect(self._layer_changed)
        for combo in (self.time, self.track, self.place):
            combo.activated.connect(self._read)
        self.person.toggled.connect(self._refresh)
        for spin in (self.hide_m, self.gap, self.stop_min, self.radius):
            spin.valueChanged.connect(self._refresh)
        self._layer_changed()

    def _spin(self, low: float, high: float, value: float, suffix: str) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setDecimals(0)
        spin.setRange(low, high)
        spin.setValue(value)
        spin.setSuffix(suffix)
        spin.setKeyboardTracking(False)
        return spin

    def points(self) -> QgsVectorLayer | None:
        return self.project.mapLayer(self.layer.currentData() or "")

    def options(self) -> journeys.Options:
        return journeys.Options(
            gap_min=self.gap.value(), stop_radius_m=self.radius.value(),
            stop_min=self.stop_min.value(),
            hide_m=self.hide_m.value() if self.person.isChecked() else 0)

    def _layer_changed(self, *args) -> None:
        layer = self.points()
        for combo in (self.time, self.track, self.place):
            combo.clear()
        self.track.addItem(tr("All points together"), "")
        self.place.addItem(tr("Number them"), "")
        if layer is not None:
            for name in journeys.time_fields(layer):
                self.time.addItem(name, name)
            for field in layer.fields():
                self.track.addItem(field.name(), field.name())
                self.place.addItem(field.name(), field.name())
        self._read()

    def _read(self, *args) -> None:
        layer = self.points()
        self.groups, self.jumps = {}, 0
        if layer is not None and self.time.currentData():
            self.groups = journeys.read_fixes(
                layer, self.time.currentData(), self.track.currentData() or "",
                self.place.currentData() or "", self.project)
            self.groups, self.jumps = journeys.leave_out_jumps(self.groups)
        self.gap.blockSignals(True)
        self.gap.setValue(journeys.suggest_gap(self.groups))
        self.gap.blockSignals(False)
        self._refresh()

    def _refresh(self, *args) -> None:
        self.hide_m.setEnabled(self.person.isChecked())
        self.note.setVisible(self.person.isChecked())
        self.found = journeys.build(self.groups, self.options())
        self.ok.setEnabled(bool(self.found))
        if self.points() is None:
            text = tr("Add a layer of points first.")
        elif not self.time.currentData():
            text = tr("This layer has no field with dates or times.")
        elif not self.groups:
            text = tr("There aren't two points with a place and a time to join.")
        elif not self.found:
            text = tr("Hiding the start and end leaves no route to show.")
        else:
            km = sum(journeys.length_km(p) for j in self.found for p in j.parts)
            text = tr("You'll get: {journeys} journeys, {stops} stops, {km} km.").format(
                journeys=len(self.found), stops=sum(len(j.stops) for j in self.found),
                km=f"{km:.1f}")
            if self.jumps:
                text += " " + tr("{} points were left out: nobody could have got there in the "
                                 "time, so they are probably GPS errors.").format(self.jumps)
        self.summary.setText(text)

    def _accept(self) -> None:
        path = self.file.filePath().strip()
        if path and not path.lower().endswith(".gpkg"):
            self.file.setFilePath(path + ".gpkg")
        if path and not Path(path).parent.is_dir():
            QMessageBox.warning(self, self.windowTitle(), tr("That folder doesn't exist."))
            return
        self.accept()

    def make_layer(self) -> QgsVectorLayer:
        """The route layer, saved if a file was chosen. Raises OSError."""
        name = tr("{} route").format(self.points().name())
        return journeys.route_layer(
            self.found, name, self.file.filePath().strip(), self.options().hide_m)
