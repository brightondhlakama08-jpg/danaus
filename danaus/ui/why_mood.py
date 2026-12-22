# SPDX-License-Identifier: GPL-2.0-or-later
"""Why this mood? Every driver with its value and unit, and the override.

Also the dialog that chooses which layers and metrics drive the moods.
"""

from __future__ import annotations

from qgis.core import QgsProject, QgsRasterLayer, QgsVectorLayer
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.model import Driver
from ..emotion import metrics, scoring
from . import brand
from .brand import tr

BASIS_TEXT = {
    scoring.BASIS_STORY: "compared with this story",
    scoring.BASIS_RANGE: "against a set range",
    "": "not scored",
}
EFFECT_TEXT = {"tense": "higher means more tense", "hopeful": "higher means more hopeful"}


def _number(value) -> str:
    return "" if value is None else f"{value:g}"


def _table(headers: list, rows: list, name: str) -> QTableWidget:
    table = QTableWidget(len(rows), len(headers))
    table.setHorizontalHeaderLabels([tr(h) for h in headers])
    table.setAccessibleName(name)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.verticalHeader().hide()
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            table.setItem(r, c, QTableWidgetItem(str(text)))
    table.resizeColumnsToContents()
    table.horizontalHeader().setStretchLastSection(True)
    return table


class WhyMoodDialog(QDialog):
    def __init__(self, chapter, story, parent=None):
        super().__init__(parent)
        self.chapter = chapter
        self.setWindowTitle(tr("Why this mood?"))
        self.resize(620, 460)
        layout = QVBoxLayout(self)
        mood = chapter.mood

        tabs = QTabWidget()
        layout.addWidget(tabs)
        tab = QWidget()
        column = QVBoxLayout(tab)
        if mood.name:
            summary = tr("{title}: {mood}").format(title=chapter.title, mood=tr(mood.name))
            if mood.valence is not None:
                summary += " " + tr("(pleasant {:+.2f}, intensity {:.2f})").format(
                    mood.valence, mood.arousal
                )
        else:
            summary = tr(
                "{title} has no mood, because no driver gave a usable number. "
                "Moods are never guessed."
            ).format(title=chapter.title)
        heading = QLabel(summary)
        heading.setWordWrap(True)
        column.addWidget(heading)
        column.addWidget(
            _table(
                ["Driver", "Value", "Unit", "Source", "Effect", "Score", "Scored"],
                [
                    (
                        r.label,
                        _number(r.value),
                        r.unit,
                        r.source,
                        tr(EFFECT_TEXT.get(r.effect, r.effect)),
                        _number(r.score),
                        tr(BASIS_TEXT.get(r.basis, r.basis)),
                    )
                    for r in mood.drivers
                ],
                tr("Drivers for this chapter"),
            )
        )
        honesty = QLabel(tr("A mood only shapes tone and look. It never changes a number."))
        honesty.setWordWrap(True)
        honesty.setStyleSheet(f"color: {brand.muted()};")
        column.addWidget(honesty)
        if story.emotion_mode == "facts":
            facts = QLabel(
                tr("This story is in facts mode: a neutral tone, with no colour grade or music.")
            )
            facts.setWordWrap(True)
            column.addWidget(facts)

        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Mood")))
        self.mood_choice = QComboBox()
        self.mood_choice.addItem(tr("Worked out from the data"), "")
        for name in scoring.load_moods()["moods"]:
            self.mood_choice.addItem(tr(name), name)
        if mood.locked:
            self.mood_choice.setCurrentIndex(max(0, self.mood_choice.findData(mood.name)))
        row.addWidget(self.mood_choice, 1)
        column.addLayout(row)
        tabs.addTab(tab, tr("This chapter"))

        tabs.addTab(
            _table(
                ["Chapter", "Mood", "Pleasant", "Intensity", "Locked"],
                [
                    (
                        c.title,
                        tr(c.mood.name) if c.mood.name else tr("no mood"),
                        _number(c.mood.valence),
                        _number(c.mood.arousal),
                        tr("yes") if c.mood.locked else "",
                    )
                    for c in story.chapters
                ],
                tr("Emotional arc as a table"),
            ),
            tr("All chapters"),
        )

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _save(self) -> None:
        choice = self.mood_choice.currentData()
        mood = self.chapter.mood
        mood.locked = bool(choice)
        if choice:
            mood.name = choice
        self.accept()


class DriverEditor(QDialog):
    """Add or change one driver."""

    def __init__(self, driver: Driver, parent=None, project=None):
        super().__init__(parent)
        self.driver = driver
        self.project = project or QgsProject.instance()
        self.setWindowTitle(tr("Mood driver"))
        self.setMinimumWidth(460)
        form = QFormLayout(self)

        self.label = QLineEdit(driver.label)
        self.label.setPlaceholderText(tr("For example: Flood risk"))
        form.addRow(tr("Name"), self.label)
        self.metric = QComboBox()
        for key, (text, _, _) in metrics.METRICS.items():
            self.metric.addItem(tr(text), key)
        self.metric.setCurrentIndex(max(0, self.metric.findData(driver.metric)))
        self.metric.currentIndexChanged.connect(self._metric_changed)
        form.addRow(tr("Measure"), self.metric)
        self.layer = QComboBox()
        self.layer.currentIndexChanged.connect(self._layer_changed)
        form.addRow(tr("Layer"), self.layer)
        self.layer_after = QComboBox()
        self.after_label = QLabel(tr("Later layer"))
        form.addRow(self.after_label, self.layer_after)
        self.field = QComboBox()
        self.field_label = QLabel(tr("Field"))
        form.addRow(self.field_label, self.field)
        self.unit = QLineEdit(driver.unit)
        form.addRow(tr("Unit"), self.unit)
        self.effect = QComboBox()
        for key, text in EFFECT_TEXT.items():
            self.effect.addItem(tr(text), key)
        self.effect.setCurrentIndex(max(0, self.effect.findData(driver.effect)))
        form.addRow(tr("Direction"), self.effect)
        self.weight = QDoubleSpinBox()
        self.weight.setRange(0.1, 10)
        self.weight.setValue(driver.weight)
        form.addRow(tr("Weight"), self.weight)

        self.use_range = QCheckBox(tr("Score against a set range"))
        self.use_range.setChecked(driver.range_min is not None)
        self.use_range.setToolTip(
            tr("Without a range, a chapter is only compared with the others in this story.")
        )
        form.addRow(self.use_range)
        self.low = QDoubleSpinBox()
        self.high = QDoubleSpinBox()
        for box, value in ((self.low, driver.range_min), (self.high, driver.range_max)):
            box.setRange(-1e9, 1e9)
            box.setDecimals(3)
            box.setValue(value or 0)
        form.addRow(tr("Lowest"), self.low)
        form.addRow(tr("Highest"), self.high)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self._metric_changed()

    def _fill_layers(self) -> None:
        wants_raster = metrics.METRICS[self.metric.currentData()][2] == "raster"
        wants_any = metrics.METRICS[self.metric.currentData()][2] == "two layers"
        self.layer.blockSignals(True)
        self.layer.clear()
        self.layer_after.clear()
        for layer in self.project.mapLayers().values():
            is_raster = isinstance(layer, QgsRasterLayer)
            is_vector = isinstance(layer, QgsVectorLayer)
            if wants_any or (wants_raster and is_raster) or (not wants_raster and is_vector):
                self.layer.addItem(layer.name(), layer.id())
                self.layer_after.addItem(layer.name(), layer.id())
        self.layer.setCurrentIndex(max(0, self.layer.findData(self.driver.layer_id)))
        after = self.driver.params.get("layer_after", "")
        self.layer_after.setCurrentIndex(max(0, self.layer_after.findData(after)))
        self.layer.blockSignals(False)

    def _metric_changed(self) -> None:
        key = self.metric.currentData()
        self._fill_layers()
        needs_field = key == metrics.FIELD_MEAN
        for widget in (self.field, self.field_label):
            widget.setVisible(needs_field)
        for widget in (self.layer_after, self.after_label):
            widget.setVisible(key == metrics.CHANGE)
        default_unit = metrics.METRICS[key][1]
        if default_unit:
            self.unit.setText(default_unit)
        self._layer_changed()

    def _layer_changed(self) -> None:
        self.field.clear()
        layer = self.project.mapLayer(self.layer.currentData() or "")
        if isinstance(layer, QgsVectorLayer):
            self.field.addItems([f.name() for f in layer.fields() if f.isNumeric()])
            self.field.setCurrentText(self.driver.field_name)

    def _save(self) -> None:
        if not self.layer.currentData():
            QMessageBox.warning(self, self.windowTitle(), tr("Choose a layer first."))
            return
        if self.use_range.isChecked() and self.high.value() <= self.low.value():
            QMessageBox.warning(
                self, self.windowTitle(), tr("The highest value must be above the lowest.")
            )
            return
        d = self.driver
        d.metric = self.metric.currentData()
        d.label = self.label.text().strip() or self.layer.currentText()
        d.layer_id = self.layer.currentData()
        d.field_name = self.field.currentText()
        d.unit = self.unit.text().strip()
        d.effect = self.effect.currentData()
        d.weight = self.weight.value()
        d.range_min = self.low.value() if self.use_range.isChecked() else None
        d.range_max = self.high.value() if self.use_range.isChecked() else None
        if d.metric == metrics.CHANGE:
            d.params["layer_after"] = self.layer_after.currentData()
        self.accept()


class DriversDialog(QDialog):
    """The list of drivers for the whole story."""

    def __init__(self, story, parent=None, project=None):
        super().__init__(parent)
        self.story = story
        self.project = project
        self.setWindowTitle(tr("Mood drivers"))
        self.resize(460, 340)
        layout = QVBoxLayout(self)
        note = QLabel(
            tr("Drivers are the numbers behind each chapter's mood, measured inside its map view.")
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.list = QListWidget()
        self.list.setAccessibleName(tr("Mood drivers"))
        layout.addWidget(self.list, 1)
        row = QHBoxLayout()
        for text, slot in (
            (tr("Add…"), self._add),
            (tr("Edit…"), self._edit),
            (tr("Remove"), self._remove),
        ):
            button = QPushButton(text)
            button.clicked.connect(slot)
            row.addWidget(button)
        layout.addLayout(row)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._refresh()

    def _refresh(self) -> None:
        self.list.clear()
        for driver in self.story.drivers:
            effect = tr(EFFECT_TEXT.get(driver.effect, ""))
            self.list.addItem(QListWidgetItem(f"{driver.label}: {effect}"))

    def _add(self) -> None:
        driver = Driver()
        if DriverEditor(driver, self, self.project).exec() == QDialog.DialogCode.Accepted:
            self.story.drivers.append(driver)
            self._refresh()

    def _edit(self) -> None:
        row = self.list.currentRow()
        if row >= 0:
            DriverEditor(self.story.drivers[row], self, self.project).exec()
            self._refresh()

    def _remove(self) -> None:
        row = self.list.currentRow()
        if row >= 0:
            del self.story.drivers[row]
            self._refresh()
