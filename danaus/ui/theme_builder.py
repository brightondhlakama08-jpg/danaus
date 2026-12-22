# SPDX-License-Identifier: GPL-2.0-or-later
"""The theme builder: make a theme by changing one you already have.

Changes show at once on a small sample map, with the same checks a story gets before
publishing. Nothing in the project changes until you save the theme and use it.
"""

from __future__ import annotations

import copy
from pathlib import Path

from qgis.gui import QgsColorButton
from qgis.PyQt.QtCore import QSize, Qt, QTimer
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import roles
from ..flow import layouts
from ..themes import author, checks, design, fonts
from ..themes.library import ThemeLibrary
from ..themes.package import EXTENSION, ThemeError, pack
from . import brand
from .brand import tr
from .compare_dialog import CompareDialog, picture
from .theme_ai_dialog import ThemeAiDialog

SOUND_SUFFIXES = (".mp3", ".m4a", ".ogg")
ROLE_PARTS = {  # what can be changed for each kind of layer
    roles.BOUNDARY: ("stroke", "stroke_width"),
    roles.ZONE: ("fill", "stroke", "stroke_width"),
    roles.POINTS: ("fill", "marker_size"),
    roles.ROUTE: ("stroke", "stroke_width"),
    roles.LINES: ("stroke", "stroke_width"),
}
TRANSITIONS = {"fade": "Fade", "slide": "Slide", "none": "No effect"}
SPACING = {"comfortable": "Roomy", "compact": "Compact"}


class ThemeBuilder(QDialog):
    """Accepted when a theme was saved; self.saved is that theme."""

    def __init__(self, library: ThemeLibrary, theme_id: str, parent=None, ai_dialog=ThemeAiDialog):
        super().__init__(parent)
        self.library = library
        self.ai_dialog = ai_dialog
        self.saved = None
        self.data = {}
        self.sources = {}  # name in the package: the file to copy
        self.loading = False
        self.setWindowTitle(tr("Theme builder"))
        self.resize(900, 620)
        self.redraw = QTimer(self)
        self.redraw.setSingleShot(True)
        self.redraw.setInterval(250)
        self.redraw.timeout.connect(self._draw)

        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.start = QComboBox()
        self._fill_start()
        self.start.setAccessibleName(tr("Start from"))
        self.start.activated.connect(lambda _: self.load(self.start.currentData()))
        self.name = QLineEdit()
        self.name.setMaxLength(40)
        self.name.setAccessibleName(tr("Theme name"))
        self.name.textEdited.connect(lambda text: self._set(("name",), text))
        for text, widget in ((tr("Start from"), self.start), (tr("Name"), self.name)):
            label = QLabel(text)
            label.setBuddy(widget)
            top.addWidget(label)
            top.addWidget(widget, 1)
        layout.addLayout(top)
        ask = QHBoxLayout()
        self.describe_button = QPushButton(tr("Describe a theme…"))
        self.describe_button.setToolTip(tr("Claude suggests a design from your words"))
        self.describe_button.clicked.connect(lambda: self.ask(False))
        self.logo_button = QPushButton(tr("Start from a logo…"))
        self.logo_button.setToolTip(tr("Take colours from a logo, with or without Claude"))
        self.logo_button.clicked.connect(lambda: self.ask(True))
        ask.addWidget(self.describe_button)
        ask.addWidget(self.logo_button)
        ask.addStretch(1)
        layout.addLayout(ask)

        middle = QHBoxLayout()
        self.tabs = QTabWidget()
        self.tabs.addTab(self._scroll(self._look_tab()), tr("Look"))
        self.tabs.addTab(self._scroll(self._map_tab()), tr("Map"))
        self.tabs.addTab(self._scroll(self._layout_tab()), tr("Layout"))
        self.tabs.addTab(self._scroll(self._motion_tab()), tr("Motion and sound"))
        middle.addWidget(self.tabs, 1)
        side = QVBoxLayout()
        self.preview = QLabel()
        self.preview.setFixedSize(QSize(400, 250))
        self.preview.setAccessibleName(tr("Your theme on a sample map"))
        side.addWidget(self.preview)
        self.check_lines = {}
        for check_id in (checks.CONTRAST, checks.PALETTE):
            line = QHBoxLayout()
            label = QLabel()
            label.setWordWrap(True)
            fix = QPushButton(tr("Fix it"))
            fix.clicked.connect(lambda _=False, name=check_id: self.fix(name))
            line.addWidget(label, 1)
            line.addWidget(fix)
            side.addLayout(line)
            self.check_lines[check_id] = (label, fix)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setAccessibleName(tr("Status"))
        side.addWidget(self.status)
        side.addStretch(1)
        middle.addLayout(side)
        layout.addLayout(middle, 1)

        row = QHBoxLayout()
        self.import_button = QPushButton(tr("Import…"))
        self.import_button.setToolTip(tr("Add a theme file someone gave you"))
        self.import_button.clicked.connect(self.choose_import)
        self.export_button = QPushButton(tr("Export…"))
        self.export_button.setToolTip(tr("Save this theme as a file to share"))
        self.export_button.clicked.connect(self.choose_export)
        self.delete_button = QPushButton(tr("Delete…"))
        self.delete_button.clicked.connect(self.delete)
        for button in (self.import_button, self.export_button, self.delete_button):
            row.addWidget(button)
        row.addStretch(1)
        self.save_button = QPushButton(tr("Save and use"))
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self.save)
        cancel = QPushButton(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        row.addWidget(self.save_button)
        row.addWidget(cancel)
        layout.addLayout(row)
        self.load(theme_id)

    # Building the tabs ---------------------------------------------------

    @staticmethod
    def _scroll(widget: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(widget)
        return area

    def _colour(self, name: str, on_change) -> QgsColorButton:
        button = QgsColorButton()
        button.setAllowOpacity(False)
        button.setColorDialogTitle(name)
        button.setAccessibleName(name)
        button.setMinimumWidth(90)
        button.colorChanged.connect(
            lambda colour: None if self.loading else on_change(colour.name().upper()))
        return button

    def _note(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {brand.muted()};")
        return label

    def _look_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.colours = {}
        for key, name in design.COLOUR_NAMES.items():
            button = self._colour(
                tr(name), lambda c, k=key: self._set(("tokens", "colors", k), c))
            self.colours[key] = button
            form.addRow(tr(name), button)
        self.fonts = {}
        for slot, name in (("heading", tr("Heading font")), ("body", tr("Text font"))):
            combo = QComboBox()
            combo.activated.connect(lambda _, s=slot: self._font_chosen(s))
            self.fonts[slot] = combo
            form.addRow(name, combo)
        self.radius = QSpinBox()
        self.radius.setRange(0, 32)
        self.radius.setSuffix(" px")
        self.radius.valueChanged.connect(lambda v: self._set(("tokens", "radius_px"), v))
        form.addRow(tr("Rounded corners"), self.radius)
        self.density = QComboBox()
        for key, name in SPACING.items():
            self.density.addItem(tr(name), key)
        self.density.activated.connect(
            lambda _: self._set(("tokens", "density"), self.density.currentData()))
        form.addRow(tr("Spacing"), self.density)
        form.addRow(self._note(tr("Mood colours, for chapters with a mood")))
        self.moods = {}
        for key, name in design.MOOD_NAMES.items():
            button = self._colour(tr(name), lambda c, k=key: self._mood_chosen(k, c))
            self.moods[key] = button
            form.addRow(tr(name), button)
        return page

    def _map_tab(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        match = QPushButton(tr("Match the map to the look"))
        match.setToolTip(tr("Set the layer and mood colours from the colours in the Look tab"))
        match.clicked.connect(lambda: self.replace(design.match_map(self.data)))
        column.addWidget(match, 0, Qt.AlignmentFlag.AlignLeft)
        grid = QGridLayout()
        for n, text in enumerate((tr("Fill"), tr("Line"), tr("Width or size"))):
            grid.addWidget(QLabel(text), 0, n + 1)
        self.role_widgets = {}
        for row, (role, parts) in enumerate(ROLE_PARTS.items(), 1):
            grid.addWidget(QLabel(tr(role)), row, 0)
            for part in parts:
                path = ("map", "roles", role, "web", part)
                if part in ("fill", "stroke"):
                    kind = tr("Fill") if part == "fill" else tr("Line")
                    widget = self._colour(
                        f"{tr(role)}: {kind}", lambda c, p=path: self._set(p, c))
                    grid.addWidget(widget, row, 1 if part == "fill" else 2)
                else:
                    widget = QDoubleSpinBox()
                    widget.setRange(0.5, 30)
                    widget.setSingleStep(0.5)
                    widget.setDecimals(1)
                    widget.setSuffix(" px")
                    widget.setAccessibleName(f"{tr(role)}: {tr('Width or size')}")
                    widget.valueChanged.connect(lambda v, p=path: self._set(p, v))
                    grid.addWidget(widget, row, 3)
                self.role_widgets[role, part] = widget
        column.addLayout(grid)
        column.addWidget(self._note(
            tr("Colours for points coloured by a field. If the field says how good something "
               "is, the first three mean good, fair and poor.")))
        self.palette_grid = QGridLayout()
        self.palette_buttons = []
        for n in range(8):
            button = self._colour(
                tr("Map colour {}").format(n + 1), lambda c, i=n: self._palette_chosen(i, c))
            self.palette_grid.addWidget(button, n // 4, n % 4)
            self.palette_buttons.append(button)
        column.addLayout(self.palette_grid)
        row = QHBoxLayout()
        self.more_button = QPushButton(tr("Add a colour"))
        self.more_button.clicked.connect(self._add_colour)
        self.fewer_button = QPushButton(tr("Remove the last"))
        self.fewer_button.clicked.connect(self._remove_colour)
        row.addWidget(self.more_button)
        row.addWidget(self.fewer_button)
        row.addStretch(1)
        column.addLayout(row)
        column.addStretch(1)
        return page

    def _layout_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.layout_choice = QComboBox()
        for key in layouts.LAYOUTS:
            self.layout_choice.addItem(tr(layouts.NAMES[key]), key)
        self.layout_choice.activated.connect(self._layout_chosen)
        form.addRow(tr("Story layout"), self.layout_choice)
        self.layout_note = self._note("")
        form.addRow(self.layout_note)
        form.addRow(self._note(
            tr("Each story can still use another layout. PDF reports use this theme's colours "
               "and fonts on A4 pages.")))
        return page

    def _motion_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.flight = QDoubleSpinBox()
        self.flight.setRange(0, 8)
        self.flight.setSingleStep(0.2)
        self.flight.setDecimals(1)
        self.flight.setSuffix(tr(" seconds"))
        self.flight.valueChanged.connect(
            lambda v: self._set(("motion", "fly_to_ms"), round(v * 1000)))
        form.addRow(tr("Moving between maps"), self.flight)
        form.addRow(self._note(tr("For interactive maps. A chapter's mood makes this a little "
                                  "slower or faster.")))
        self.transition = QComboBox()
        for key, name in TRANSITIONS.items():
            self.transition.addItem(tr(name), key)
        self.transition.activated.connect(
            lambda _: self._set(("motion", "transition"), self.transition.currentData()))
        form.addRow(tr("Changing map pictures"), self.transition)
        self.route_draw = QCheckBox(tr("Draw routes as the reader scrolls"))
        self.route_draw.toggled.connect(lambda on: self._set(("motion", "route_draw"), on))
        form.addRow(self.route_draw)
        form.addRow(self._note(tr("Readers who turn off motion always get still maps.")))
        row = QHBoxLayout()
        self.sound_name = QLabel()
        self.sound_button = QPushButton(tr("Choose…"))
        self.sound_button.setAccessibleName(tr("Choose a background sound"))
        self.sound_button.clicked.connect(self.choose_sound)
        self.no_sound_button = QPushButton(tr("Remove"))
        self.no_sound_button.setAccessibleName(tr("Remove the background sound"))
        self.no_sound_button.clicked.connect(lambda: self._set_sound(""))
        row.addWidget(self.sound_name, 1)
        row.addWidget(self.sound_button)
        row.addWidget(self.no_sound_button)
        form.addRow(tr("Background sound"), row)
        self.volume = QSpinBox()
        self.volume.setRange(0, 100)
        self.volume.setSuffix(" %")
        self.volume.valueChanged.connect(
            lambda v: self._set(("sound", "ambient_volume"), v / 100))
        form.addRow(tr("Volume"), self.volume)
        form.addRow(self._note(
            tr("It plays in chapters that have no ambience of their own, and only after a reader "
               "turns sound on. Use sounds you have the right to share.")))
        return page

    # The theme being made ------------------------------------------------

    def _fill_start(self, current: str = "") -> None:
        self.start.clear()
        for theme in self.library.all():
            self.start.addItem(theme.name, theme.id)
        self.start.setCurrentIndex(max(0, self.start.findData(current)))

    def load(self, theme_id: str) -> None:
        """Start again from a theme. One of your own is edited; any other is copied."""
        self.base = self.library.get(theme_id)
        self.start.setCurrentIndex(max(0, self.start.findData(self.base.id)))
        fonts.load(self.library.default())  # Jost, which any theme here can use
        fonts.load(self.base)
        data = copy.deepcopy(self.base.data)
        self.sources = {n: self.base.path(n) for n in author.carried_files(data)}
        if self.base.source == "bundled":
            data["name"] = tr("My {}").format(self.base.name)[:40]
            data["description"] = tr("Made from {}.").format(self.base.name)
            data["tier"] = "organisation"
            data["version"] = "1.0.0"
            for key in ("author", "good_for"):
                data.pop(key, None)
        self.delete_button.setVisible(self.base.source == "installed")
        self.replace(data)
        self.status.setText("")

    def replace(self, data: dict) -> None:
        """Show a whole theme in the form."""
        self.data = data
        self.data.setdefault("sound", {})
        self.loading = True
        try:
            self._show()
        finally:
            self.loading = False
        self._draw()

    def _show(self) -> None:
        data, tokens = self.data, self.data["tokens"]
        self.name.setText(data["name"])
        for key, button in self.colours.items():
            button.setColor(QColor(tokens["colors"].get(key, tokens["colors"]["accent"])))
        for slot, combo in self.fonts.items():
            family = tokens["fonts"][slot]["family"]
            combo.clear()
            combo.addItems(list(design.FONTS))
            if combo.findText(family) < 0:  # a font this theme brought with it
                combo.addItem(family)
            combo.setCurrentIndex(combo.findText(family))
        self.radius.setValue(round(tokens.get("radius_px", 8)))
        self.density.setCurrentIndex(
            max(0, self.density.findData(tokens.get("density", "comfortable"))))
        for key, button in self.moods.items():
            accent = data.get("moods", {}).get(key, {}).get("accent", tokens["colors"]["accent"])
            button.setColor(QColor(accent))
        for (role, part), widget in self.role_widgets.items():
            value = data["map"]["roles"][role]["web"].get(part)
            if part in ("fill", "stroke"):
                widget.setColor(QColor(value or "#FFFFFF"))
            else:
                widget.setValue(value if value is not None else 1)
        self._show_palette()
        self.layout_choice.setCurrentIndex(self.layout_choice.findData(data["layout"]))
        self.layout_note.setText(tr(layouts.ABOUT[data["layout"]]))
        motion, sound = data["motion"], data["sound"]
        self.flight.setValue(motion.get("fly_to_ms", 1800) / 1000)
        self.transition.setCurrentIndex(
            max(0, self.transition.findData(motion.get("transition", "fade"))))
        self.route_draw.setChecked(bool(motion.get("route_draw", False)))
        ambient = sound.get("ambient")
        self.sound_name.setText(Path(ambient).name if ambient else tr("None"))
        self.no_sound_button.setEnabled(bool(ambient))
        self.volume.setValue(round(sound.get("ambient_volume", 0.3) * 100))
        self.volume.setEnabled(bool(ambient))

    def _palette(self) -> list:
        return self.data["map"].setdefault("categorical_palette", list(self.base.palette))

    def _show_palette(self) -> None:
        colours = self._palette()
        for n, button in enumerate(self.palette_buttons):
            button.setVisible(n < len(colours))
            if n < len(colours):
                button.setColor(QColor(colours[n]))
        self.more_button.setEnabled(len(colours) < 8)
        self.fewer_button.setEnabled(len(colours) > 3)

    # Edits ---------------------------------------------------------------

    def _set(self, path: tuple, value) -> None:
        if self.loading:
            return
        place = self.data
        for key in path[:-1]:
            place = place.setdefault(key, {})
        place[path[-1]] = value
        if path == ("tokens", "colors", "background"):
            self.data["tokens"]["dark"] = design.is_dark(value)
        self.redraw.start()

    def _font_chosen(self, slot: str) -> None:
        family = self.fonts[slot].currentText()
        if family in design.FONTS:
            font = dict(design.FONTS[family])
        else:  # the font the starting theme brought
            font = next(dict(f) for f in self.base.data["tokens"]["fonts"].values()
                        if f["family"] == family)
        self.data["tokens"]["fonts"][slot] = font
        self.redraw.start()

    def _mood_chosen(self, mood: str, colour: str) -> None:
        self.data.setdefault("moods", {})[mood] = {
            **self.data["moods"].get(mood, {}), "accent": colour,
            "tint": design.mix(colour, self.data["tokens"]["colors"]["background"], 0.86)}

    def _palette_chosen(self, index: int, colour: str) -> None:
        self._palette()[index] = colour
        self.redraw.start()

    def _add_colour(self) -> None:
        colours = self._palette()
        spare = next((c for c in ("#0090C8", "#7A5A9E", "#E3B23C", "#6E9A44", "#B7441D",
                                  "#343231", "#D37FAD", "#009E73") if c not in colours), "#808080")
        data = copy.deepcopy(self.data)
        data["map"]["categorical_palette"] = [*colours, spare]
        self.replace(data)

    def _remove_colour(self) -> None:
        data = copy.deepcopy(self.data)
        data["map"]["categorical_palette"] = self._palette()[:-1]
        self.replace(data)

    def _layout_chosen(self, _index: int) -> None:
        layout = self.layout_choice.currentData()
        self.layout_note.setText(tr(layouts.ABOUT[layout]))
        self._set(("layout",), layout)

    def choose_sound(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Choose a background sound"), "", tr("Sounds (*.mp3 *.m4a *.ogg)"))
        if path:
            self._set_sound(path)

    def _set_sound(self, path: str) -> None:
        old = self.data["sound"].get("ambient")
        self.sources.pop(old, None)
        name = None
        if path:
            suffix = Path(path).suffix.lower()
            if suffix not in SOUND_SUFFIXES:
                self.status.setText(tr("Use an MP3, M4A or OGG file."))
                return
            name = f"sounds/ambience{suffix}"
            self.sources[name] = Path(path)
        self.data["sound"]["ambient"] = name
        self.replace(self.data)

    # Preview and checks --------------------------------------------------

    def _draw(self) -> None:
        self.redraw.stop()
        self.preview.setPixmap(picture(self.data))
        for check in checks.theme_checks(self.data):
            label, fix = self.check_lines[check.id]
            text = check.sentence(tr)
            label.setText(f"✓ {text}" if check.ok else f"! {text}")
            label.setStyleSheet(f"color: {brand.muted()};" if check.ok else "font-weight: 600;")
            fix.setVisible(check.fixable)
            fix.setAccessibleName(tr("Fix it: {}").format(text))

    def fix(self, check_id: str) -> None:
        if check_id == checks.CONTRAST:
            self.replace(checks.fix_contrast(self.data))
        else:
            data = copy.deepcopy(self.data)
            data["map"]["categorical_palette"] = design.safe_palette(self._palette())
            self.replace(data)

    # Claude --------------------------------------------------------------

    def ask(self, from_logo: bool) -> None:
        dialog = self.ai_dialog(from_logo, self)
        found = []
        dialog.designReady.connect(found.append)
        dialog.exec()
        if found:
            self.offer(found[0])

    def offer(self, suggestion: dict) -> bool:
        """Show a suggestion beside the theme as it is. Only accepting it changes anything."""
        after = design.apply(self.data, suggestion)
        dialog = CompareDialog(self.data, after, suggestion.get("reason", ""), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False
        if design.JOST["file"] in author.carried_files(after):
            self.sources.setdefault(design.JOST["file"], self._jost())
        self.replace(after)
        return True

    # Files ---------------------------------------------------------------

    def _jost(self) -> Path:
        return self.library.default().path(design.JOST["file"])

    def _ready(self) -> tuple:
        """(theme data, files to copy) as they will be saved."""
        data = copy.deepcopy(self.data)
        data["name"] = " ".join(data["name"].split())
        if len(data["name"]) < 2:
            raise ThemeError(tr("Give your theme a name first."))
        same = self.base.source == "installed" and data["name"] == self.base.name
        if same:  # a new version, so stories made with the old one keep their look
            data["version"] = author.next_version(self.base.version)
        else:
            data["id"] = author.free_id(data["name"], {t.id for t in self.library.all()})
            data["version"] = "1.0.0"
        return data, {design.JOST["file"]: self._jost(), **self.sources}

    def save(self) -> None:
        try:
            data, sources = self._ready()
            self.saved = author.save(data, self.library, sources)
        except (ThemeError, OSError, RuntimeError) as exc:
            self.status.setText(tr(str(exc)))
            return
        self.accept()

    def choose_export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Export the theme"), author.theme_id_for(self.data["name"]) + EXTENSION,
            tr("Theme (*{})").format(EXTENSION))
        if path:
            self.export(path)

    def export(self, path: str) -> None:
        import shutil
        import tempfile

        target = Path(path if path.endswith(EXTENSION) else path + EXTENSION)
        work = Path(tempfile.mkdtemp(prefix="danaus-builder-"))
        try:
            data, sources = self._ready()
            author.write(data, work / "theme", sources)
            pack(work / "theme", work / "theme.zip")
            shutil.move(str(work / "theme.zip"), str(target))
            self.status.setText(tr("Exported to {}.").format(target.name))
        except (ThemeError, OSError, RuntimeError) as exc:
            self.status.setText(tr(str(exc)))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def choose_import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Import a theme"), "", tr("Theme (*{})").format(EXTENSION))
        if path:
            self.import_theme(path)

    def import_theme(self, path: str) -> None:
        try:
            theme = self.library.install(Path(path))
        except (ThemeError, OSError) as exc:
            self.status.setText(tr(str(exc)))
            return
        self._fill_start(theme.id)
        self.load(theme.id)
        self.status.setText(tr("{} is now in your themes.").format(theme.name))

    def delete(self) -> None:
        answer = QMessageBox.question(
            self, tr("Delete theme"),
            tr("Delete {} from this computer? Stories that use it will show in {} here. "
               "This can't be undone.").format(self.base.name, self.library.default().name))
        if answer != QMessageBox.StandardButton.Yes:
            return
        name = self.base.name
        self.library.remove(self.base.id)
        self._fill_start()
        self.load(self.library.default().id)
        self.status.setText(tr("{} is deleted.").format(name))
