# SPDX-License-Identifier: GPL-2.0-or-later
"""Check field data: open a survey, see what is wrong in plain words, fix it, save it clean."""

from __future__ import annotations

from pathlib import Path

from qgis.core import QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import QAbstractTableModel, QModelIndex, Qt
from qgis.PyQt.QtGui import QFont
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .. import roles
from ..core import geopackage
from ..field import checks, consent, coords, survey
from . import brand
from .brand import tr

# What each check says: passed, one row, several rows, and why it couldn't be done.
WORDS = {
    checks.MISSING: ("Every row has a location.",
                     "1 row has no location.",
                     "{} rows have no location.", ""),
    checks.SWAPPED: ("No row has latitude and longitude swapped.",
                     "1 row has latitude and longitude swapped.",
                     "{} rows have latitude and longitude swapped.", ""),
    checks.DUPLICATE: ("No row was sent twice.",
                       "1 row was sent twice.",
                       "{} rows were sent twice.",
                       "Repeats weren't checked: there is no _uuid column."),
    checks.TEST: ("No test rows.",
                  "1 row looks like a test, not a real place.",
                  "{} rows look like tests, not real places.",
                  "Test rows weren't checked: there is no name column."),
    checks.OUTSIDE: ("Every point is inside the boundary.",
                     "1 point is outside the boundary.",
                     "{} points are outside the boundary.",
                     "Points weren't checked against a boundary. Choose one above."),
}
FIXES = {
    checks.SWAPPED: "Swap them back",
    checks.DUPLICATE: "Keep the first of each",
    checks.TEST: "Remove test rows",
}
SHORT = {
    checks.MISSING: "No location",
    checks.SWAPPED: "Swapped",
    checks.DUPLICATE: "Sent twice",
    checks.TEST: "Looks like a test",
    checks.OUTSIDE: "Outside the boundary",
}


class RowsModel(QAbstractTableModel):
    """The survey as a table: what is wrong first, then the survey's own columns."""

    def __init__(self, dialog):
        super().__init__(dialog)
        self.cleaner = None
        self.issues = {}
        self.columns = []

    def show(self, cleaner, issues: dict) -> None:
        self.beginResetModel()
        self.cleaner, self.issues = cleaner, issues
        if cleaner is not None:
            names = cleaner.survey.name_columns[:1]
            self.columns = names + [i for i in range(len(cleaner.survey.columns))
                                    if i not in names]
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):  # noqa: B008, N802
        return 0 if parent.isValid() or not self.cleaner else len(self.cleaner.survey.rows)

    def columnCount(self, parent=QModelIndex()):  # noqa: B008, N802
        return 0 if parent.isValid() or not self.cleaner else len(self.columns) + 2

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if role != Qt.ItemDataRole.DisplayRole or not self.cleaner:
            return None
        if orientation == Qt.Orientation.Vertical:
            return str(self.cleaner.survey.rows[section].number)
        if section < 2:
            return (tr("Check"), tr("Location"))[section]
        return self.cleaner.survey.columns[self.columns[section - 2]]

    def state(self, position: int) -> str:
        if position in self.cleaner.removed:
            return tr("Removed")
        return ", ".join(tr(SHORT[k]) for k in self.issues.get(position, [])) or tr("OK")

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        position = index.row()
        gone = position in self.cleaner.removed
        if role == Qt.ItemDataRole.FontRole and (gone or self.issues.get(position)):
            font = QFont()
            font.setStrikeOut(gone)
            font.setBold(not gone and index.column() == 0)
            return font
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return None
        row = self.cleaner.survey.rows[position]
        if index.column() == 0:
            return self.state(position)
        if index.column() == 1:
            return "" if row.lat is None or row.lon is None else f"{row.lat:.5f}, {row.lon:.5f}"
        value = row.values[self.columns[index.column() - 2]]
        return "" if value is None else str(value)


class FieldDataDialog(QDialog):
    def __init__(self, parent=None, project: QgsProject | None = None):
        super().__init__(parent)
        self.project = project or QgsProject.instance()
        self.cleaner = None
        self.saved = None  # the clean layer, once it is saved
        self.fix_buttons = {}
        self.show_buttons = {}
        self.setWindowTitle(tr("Check field data"))
        self.resize(900, 680)
        layout = QVBoxLayout(self)
        intro = QLabel(tr("Opens a survey from KoboToolbox or ODK (CSV), or from QField "
                          "(GeoPackage). Your original file is never changed."))
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        row = QHBoxLayout()
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.path.setPlaceholderText(tr("No survey chosen"))
        self.path.setAccessibleName(tr("Survey file"))
        self.browse = QPushButton(tr("Browse…"))
        self.browse.clicked.connect(self._browse)
        row.addWidget(self.path, 1)
        row.addWidget(self.browse)
        form.addRow(tr("Survey"), row)
        self.table = QComboBox()
        self.table_label = QLabel(tr("Layer"))
        self.table.activated.connect(self._table_chosen)
        form.addRow(self.table_label, self.table)
        self.location = QComboBox()
        self.location_label = QLabel(tr("Location question"))
        self.location.activated.connect(self._location_chosen)
        form.addRow(self.location_label, self.location)
        self.boundary = QComboBox()
        self.boundary.addItem(tr("Don't check"), "")
        areas = [lyr for lyr in self.project.mapLayers().values()
                 if isinstance(lyr, QgsVectorLayer) and roles._geometry(lyr) == "polygon"]
        for layer in sorted(areas, key=lambda x: (roles.role_of(x) != roles.BOUNDARY, x.name())):
            self.boundary.addItem(layer.name(), layer.id())
            if self.boundary.currentIndex() == 0 and (
                    roles.role_of(layer) or roles.suggest_role(layer)) == roles.BOUNDARY:
                self.boundary.setCurrentIndex(self.boundary.count() - 1)
        self.boundary.setToolTip(tr("A layer of areas in this project, such as wards"))
        self.boundary.activated.connect(self._boundary_chosen)
        form.addRow(tr("Boundary"), self.boundary)
        layout.addLayout(form)

        self.report = QWidget()
        self.lines = QGridLayout(self.report)
        self.lines.setContentsMargins(0, 6, 0, 6)
        self.lines.setColumnStretch(0, 1)
        layout.addWidget(self.report)
        self.photos = QLabel()
        self.photos.setWordWrap(True)
        layout.addWidget(self.photos)

        self.model = RowsModel(self)
        self.rows = QTableView()
        self.rows.setModel(self.model)
        self.rows.setAccessibleName(tr("Survey rows"))
        self.rows.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.rows.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.rows.setTabKeyNavigation(False)
        self.rows.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.rows.selectionModel().currentRowChanged.connect(self._row_chosen)
        self.model.modelReset.connect(self._row_chosen)
        layout.addWidget(self.rows, 1)
        layout.addWidget(self._build_editor())

        bottom = QHBoxLayout()
        self.undo_button = QPushButton(tr("Undo"))
        self.undo_button.clicked.connect(self._undo)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setAccessibleName(tr("Status"))
        self.save_button = QPushButton(tr("Save clean layer…"))
        self.save_button.clicked.connect(self._save)
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.reject)
        for button in (self.undo_button, self.save_button, close, self.browse):
            button.setAutoDefault(False)  # Enter in a coordinate box mustn't press these
        bottom.addWidget(self.undo_button)
        bottom.addWidget(self.status, 1)
        bottom.addWidget(self.save_button)
        bottom.addWidget(close)
        layout.addLayout(bottom)
        self._show_choices()
        self.refresh()

    def _build_editor(self) -> QWidget:
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        self.row_title = QLabel()
        self.row_title.setStyleSheet("font-weight: bold;")
        self.row_title.setWordWrap(True)
        column.addWidget(self.row_title)
        row = QHBoxLayout()
        self.lat = QLineEdit()
        self.lat.setPlaceholderText("S 18° 30.000")
        self.lon = QLineEdit()
        self.lon.setPlaceholderText("E 31° 15.000")
        for label, edit in ((tr("Latitude"), self.lat), (tr("Longitude"), self.lon)):
            name = QLabel(label)
            name.setBuddy(edit)
            row.addWidget(name)
            row.addWidget(edit, 1)
            edit.textEdited.connect(self._typed)
            edit.returnPressed.connect(self._place)
        self.place_button = QPushButton(tr("Use this location"))
        self.place_button.clicked.connect(self._place)
        self.keep_button = QPushButton(tr("It's right, keep it"))
        self.keep_button.clicked.connect(self._keep)
        self.remove_button = QPushButton(tr("Remove row"))
        self.remove_button.clicked.connect(self._remove)
        for button in (self.place_button, self.keep_button, self.remove_button):
            button.setAutoDefault(False)
            row.addWidget(button)
        column.addLayout(row)
        self.converted = QLabel()
        self.converted.setWordWrap(True)
        self.converted.setAccessibleName(tr("Converted location"))
        column.addWidget(self.converted)
        return box

    # Opening ---------------------------------------------------------------------------

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Choose a survey"), self.project.homePath(),
            tr("Surveys (*.csv *.gpkg);;All files (*)"))
        if path:
            self.open(path)

    def open(self, path: str, table: str = "") -> bool:
        """Read a survey and check it. Shows a sentence and returns False if it can't."""
        try:
            data = survey.read(path, table)
        except (survey.SurveyError, OSError) as exc:
            QMessageBox.warning(self, self.windowTitle(), tr(str(exc)))
            return False
        self.path.setText(path)
        self.table.clear()
        if path.lower().endswith(".gpkg"):
            self.table.addItems(survey.tables(path))
            self.table.setCurrentText(data.name)
        self.location.clear()
        self.location.addItems([place.name for place in data.locations])
        self.cleaner = checks.Cleaner(data, self._boundary_layer())
        self._show_choices()
        self.refresh()
        self.rows.resizeColumnsToContents()
        self._jump_to_first()
        return True

    def _show_choices(self) -> None:
        """Only ask which layer or location when there is more than one."""
        for combo, label in ((self.table, self.table_label),
                             (self.location, self.location_label)):
            combo.setVisible(combo.count() > 1)
            label.setVisible(combo.count() > 1)

    def _discard(self) -> bool:
        """Ask before throwing away fixes."""
        if self.cleaner is None or not self.cleaner.can_undo or self.saved is not None:
            return True
        answer = QMessageBox.question(
            self, self.windowTitle(), tr("Your fixes aren't saved. Leave them behind?"))
        return answer == QMessageBox.StandardButton.Yes

    def _table_chosen(self, *args) -> None:
        if self._discard():
            self.open(self.path.text(), self.table.currentText())
        else:
            self.table.setCurrentText(self.cleaner.survey.name)

    def _location_chosen(self, index: int) -> None:
        if not self._discard():
            self.location.setCurrentIndex(self.cleaner.survey.location)
            return
        data = survey.read(self.path.text())
        data.use_location(index)
        self.cleaner = checks.Cleaner(data, self._boundary_layer())
        self.refresh()
        self._jump_to_first()

    def _boundary_layer(self) -> QgsVectorLayer | None:
        return self.project.mapLayer(self.boundary.currentData() or "")

    def _boundary_chosen(self, *args) -> None:
        if self.cleaner is not None:
            self.cleaner.set_boundary(self._boundary_layer())
            self.refresh()

    # Showing ---------------------------------------------------------------------------

    def refresh(self) -> None:
        position = self.position()
        while self.lines.count():
            old = self.lines.takeAt(0).widget()
            if old is not None:
                old.hide()
                old.deleteLater()
        self.fix_buttons, self.show_buttons = {}, {}
        findings = self.cleaner.findings() if self.cleaner else []
        issues = {}
        for line, finding in enumerate(findings):
            for i in finding.rows:
                issues.setdefault(i, []).append(finding.kind)
            self._line(line, finding)
        self.model.show(self.cleaner, issues)
        if position >= 0:
            self._select(position)
        self._show_photos()
        ready = self.cleaner is not None
        self.report.setVisible(ready)
        self.undo_button.setEnabled(ready and self.cleaner.can_undo)
        self.save_button.setEnabled(ready and bool(self.cleaner.active()))
        self._show_status(findings)
        self._row_chosen()

    def _line(self, line: int, finding) -> None:
        good, one, many, unchecked = WORDS[finding.kind]
        count = len(finding.rows)
        if not finding.checked:
            text, sign = tr(unchecked), "–"
        elif not count:
            text, sign = tr(good), "✓"
        else:
            text, sign = (tr(one) if count == 1 else tr(many).format(count)), "!"
            text += " " + self._numbers(finding.rows)
        label = QLabel(f"{sign} {text}")
        label.setWordWrap(True)
        label.setAccessibleName(
            (tr("Passed: {}") if finding.ok else tr("Needs a look: {}")).format(text)
            if finding.checked else text)
        label.setStyleSheet("font-weight: bold;" if count else f"color: {brand.muted()};")
        self.lines.addWidget(label, line, 0)
        if not count:
            return
        show = QPushButton(tr("Show"))
        show.setAccessibleName(tr("Show: {}").format(text))
        show.clicked.connect(lambda _=False, rows=finding.rows: self._show_next(rows))
        show.setAutoDefault(False)
        self.lines.addWidget(show, line, 1)
        self.show_buttons[finding.kind] = show
        if finding.kind in FIXES:
            fix = QPushButton(tr(FIXES[finding.kind]))
            fix.setAutoDefault(False)
            fix.clicked.connect(lambda _=False, kind=finding.kind: self._fix(kind))
            self.lines.addWidget(fix, line, 2)
            self.fix_buttons[finding.kind] = fix

    def _numbers(self, positions: list) -> str:
        numbers = [str(self.cleaner.survey.rows[i].number) for i in positions]
        shown = ", ".join(numbers[:8])
        if len(numbers) > 8:
            shown = tr("{} and {} more").format(shown, len(numbers) - 8)
        return (tr("Row {}.") if len(numbers) == 1 else tr("Rows {}.")).format(shown)

    def _refused(self) -> tuple:
        """Every row counts here: a photo refused in a repeated row is still refused."""
        data = self.cleaner.survey
        return consent.refused_names(data.columns, [r.values for r in data.rows])

    def _show_photos(self) -> None:
        parts = []
        if self.cleaner is not None:
            no, blank = self._refused()
            if no:
                parts.append((tr("1 photo is marked no for consent, so it can't be published: {}.")
                              if len(no) == 1 else
                              tr("{count} photos are marked no for consent, so they can't be "
                                 "published: {names}.")).format(
                                     ", ".join(no[:5]), count=len(no), names=", ".join(no[:5])))
            if blank:
                parts.append(tr("Photos with no consent answer: {}. Ask before you publish "
                                "them.").format(", ".join(blank[:5])))
        self.photos.setText("\n".join(parts))
        self.photos.setVisible(bool(parts))

    def _show_status(self, findings: list) -> None:
        if self.cleaner is None:
            self.status.setText("")
            return
        left = sum(len(f.rows) for f in findings)
        rows, gone = len(self.cleaner.active()), len(self.cleaner.removed)
        text = tr("{} rows ready to save.").format(rows)
        if gone:
            text += " " + tr("{} removed.").format(gone)
        if left:
            text += " " + tr("{} things still need a look.").format(left)
        self.status.setText(text)

    # Rows ------------------------------------------------------------------------------

    def position(self) -> int:
        index = self.rows.currentIndex()
        return index.row() if self.cleaner is not None and index.isValid() else -1

    def _select(self, position: int) -> None:
        index = self.model.index(position, 0)
        self.rows.setCurrentIndex(index)
        self.rows.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _show_next(self, positions: list) -> None:
        """Jump to the next of these rows, starting again after the last."""
        self._select(next((i for i in positions if i > self.position()), positions[0]))
        row = self.cleaner.survey.rows[self.position()]
        (self.lat if not coords.usable(row.lat, row.lon) else self.rows).setFocus()

    def _jump_to_first(self) -> None:
        rows = [i for f in self.cleaner.findings() for i in f.rows]
        self._select(rows[0] if rows else 0)

    def _row_chosen(self, *args) -> None:
        position = self.position()
        chosen = position >= 0
        gone = chosen and position in self.cleaner.removed
        issues = self.model.issues.get(position, []) if chosen else []
        for widget in (self.lat, self.lon, self.place_button, self.remove_button):
            widget.setEnabled(chosen and not gone)
        self.keep_button.setEnabled(bool(issues) and checks.MISSING not in issues)
        if not chosen:
            self.row_title.setText(tr("Choose a row to fix its location."))
            self.lat.clear()
            self.lon.clear()
            self.converted.clear()
            self.place_button.setEnabled(False)
            return
        data = self.cleaner.survey
        row = data.rows[position]
        self.row_title.setText(tr("Row {number}: {name} ({state})").format(
            number=row.number, name=data.label(row) or tr("no name"),
            state=self.model.state(position)))
        self.lat.setText("" if row.lat is None else f"{row.lat:.6f}")
        self.lon.setText("" if row.lon is None else f"{row.lon:.6f}")
        self._convert()

    def _typed(self, text: str) -> None:
        """A whole location pasted into one box fills both."""
        pair = coords.split_pair(text)
        if pair:
            self.lat.setText(pair[0])
            self.lon.setText(pair[1])
        self._convert()

    def _convert(self) -> tuple | None:
        """Show what was typed as decimal degrees. Returns (latitude, longitude) if it reads."""
        self.place_button.setEnabled(False)
        if not self.lat.text().strip() and not self.lon.text().strip():
            self.converted.setText(tr("Type it as the form has it, such as S 18° 30.000 and "
                                      "E 31° 15.000, or in decimal degrees."))
            return None
        try:
            lat = coords.parse(self.lat.text(), coords.LATITUDE)
        except ValueError as exc:
            self.converted.setText(tr("Latitude: {}").format(tr(str(exc))))
            return None
        try:
            lon = coords.parse(self.lon.text(), coords.LONGITUDE)
        except ValueError as exc:
            self.converted.setText(tr("Longitude: {}").format(tr(str(exc))))
            return None
        text = tr("In decimal degrees: {lat}, {lon}.").format(lat=f"{lat:.6f}", lon=f"{lon:.6f}")
        where = self.cleaner.inside(lat, lon)
        if where is not None:
            text += " " + (tr("Inside the boundary.") if where else
                           tr("Outside the boundary. Check S or N, and E or W."))
        self.converted.setText(text)
        position = self.position()
        self.place_button.setEnabled(position >= 0 and position not in self.cleaner.removed)
        return lat, lon

    # Fixing ----------------------------------------------------------------------------

    def _changed(self) -> None:
        self.saved = None
        self.refresh()

    def _fix(self, kind: str) -> None:
        self.cleaner.fix(kind)
        self._changed()

    def _place(self) -> None:
        found = self._convert()
        if found and self.place_button.isEnabled():
            position = self.position()
            self.cleaner.set_location(position, *found)
            self._changed()
            missing = next(f.rows for f in self.cleaner.findings() if f.kind == checks.MISSING)
            if missing:  # straight on to the next paper form
                self._show_next(missing)

    def _keep(self) -> None:
        self.cleaner.keep(self.position())
        self._changed()

    def _remove(self) -> None:
        self.cleaner.remove(self.position())
        self._changed()

    def _undo(self) -> None:
        self.cleaner.undo()
        self._changed()

    # Saving ----------------------------------------------------------------------------

    def _save(self) -> None:
        missing = sum(not coords.usable(r.lat, r.lon) for r in self.cleaner.clean_rows())
        if missing:
            answer = QMessageBox.question(
                self, self.windowTitle(),
                tr("{} rows still have no location. They will be in the table but not on the "
                   "map. Save anyway?").format(missing))
            if answer != QMessageBox.StandardButton.Yes:
                return
        home = self.project.homePath() or str(Path(self.path.text()).parent)
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save the clean layer"), str(Path(home) / "clean_data.gpkg"),
            tr("GeoPackage (*.gpkg)"),
            options=QFileDialog.Option.DontConfirmOverwrite)  # layers are added, not replaced
        if path and self.save_to(path):
            self.accept()

    def save_to(self, path: str) -> bool:
        """Add the clean rows to a GeoPackage, and remember which photos were refused."""
        if not path.lower().endswith(".gpkg"):
            path += ".gpkg"
        data = self.cleaner.survey
        if Path(path).resolve() == Path(data.path).resolve():
            QMessageBox.warning(self, self.windowTitle(), tr(
                "This is the original survey. Choose another file, so it stays as it was."))
            return False
        try:
            layer = survey.to_layer(data, self.cleaner.clean_rows(), data.name)
            self.saved = geopackage.save(layer, data.name, path)
        except OSError as exc:
            QMessageBox.warning(self, self.windowTitle(), tr(str(exc)))
            return False
        roles.set_role(self.saved, roles.POINTS)
        no, _blank = self._refused()
        consent.remember(no, data.path, self.project)
        return True

    def reject(self) -> None:
        if self._discard():
            super().reject()
