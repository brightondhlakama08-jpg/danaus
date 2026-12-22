# SPDX-License-Identifier: GPL-2.0-or-later
"""The theme picker: one-click apply, undo, trying themes, and exporting themed layers."""

import copy
import json
from pathlib import Path

import pytest
from qgis.core import QgsProject, QgsVectorLayer

import danaus
from danaus import roles
from danaus.core.model import Chapter, MapView
from danaus.export import layers as map_layers
from danaus.export import render
from danaus.export.exporter import ExportJob, ExportOptions
from danaus.themes import styles
from danaus.themes.package import bundled_themes
from danaus.ui.theme_panel import ThemePanel
from danaus.ui.theme_preview import ThemePreviewDialog

from .test_export import story, wait_for, wells  # noqa: F401 (fixtures)


def theme(theme_id):
    return next(t for t in bundled_themes() if t.id == theme_id)


def fill(layer):
    return layer.renderer().symbol().color().name().upper()


@pytest.fixture
def ward(project):
    layer = QgsVectorLayer("Polygon?crs=EPSG:4326", "Flood zone", "memory")
    project.addMapLayer(layer)
    return layer


@pytest.fixture
def plugin(qgis_iface, project, settings):
    settings.show_welcome = False
    item = danaus.classFactory(qgis_iface)
    item.initGui()
    item.action.setChecked(True)
    yield item
    item.unload()


# One click in the panel ------------------------------------------------------------------

def test_panel_shows_every_theme_and_marks_the_current_one(plugin):
    tiles = plugin.dock.theme.tiles.tiles
    assert list(tiles) == ["afina-classic", "have-your-say", "story-arc", "survey"]
    assert all(not t.icon().isNull() for t in tiles.values())
    assert [i for i, t in tiles.items() if t.isChecked()] == ["afina-classic"]
    assert tiles["afina-classic"].text().startswith("✓")
    assert "selected" in tiles["afina-classic"].accessibleName()


def test_one_click_changes_story_and_map_in_one_undo_step(plugin, ward, project):
    before = fill(ward)
    chapter = Chapter(title="Kept", body_html="<p>My words</p>")
    plugin.undo.edit("Add", lambda s: s.chapters.append(chapter))
    words = copy.deepcopy(plugin.controller.story.chapters)
    steps = plugin.undo.stack.count()

    plugin.dock.theme.tiles.tiles["survey"].click()
    assert plugin.controller.story.theme_id == "survey"
    assert fill(ward) == "#E9D3A6"
    assert plugin.controller.story.chapters == words
    assert plugin.undo.stack.count() == steps + 1
    assert "story and map use Survey" in plugin.dock.theme.status.text()
    assert not plugin.dock.theme.restore_button.isHidden()

    plugin.undo.stack.undo()
    assert plugin.controller.story.theme_id == "afina-classic"
    assert fill(ward) == before
    assert ward.styleManager().styles() == ["default"]  # nothing left behind
    assert plugin.dock.theme.tiles.tiles["afina-classic"].isChecked()
    assert plugin.dock.theme.restore_button.isHidden()

    plugin.undo.stack.redo()
    assert plugin.controller.story.theme_id == "survey" and fill(ward) == "#E9D3A6"
    assert plugin.dock.theme.tiles.tiles["survey"].isChecked()


def test_clicking_the_current_theme_styles_a_map_that_does_not_match(plugin, ward):
    assert "Click it to style your map" in plugin.dock.theme.status.text()
    plugin.dock.theme.tiles.tiles["afina-classic"].click()
    assert styles.applied_theme(ward) == "afina-classic"


def test_restore_puts_back_own_styles_but_keeps_the_story_theme(plugin, ward):
    before = fill(ward)
    plugin.apply_theme("survey")
    plugin.apply_theme("story-arc")
    plugin.restore_map_styles()
    assert fill(ward) == before and plugin.controller.story.theme_id == "story-arc"
    plugin.undo.stack.undo()
    assert fill(ward) == "#A9CC8E"


def test_undo_survives_a_layer_removed_meanwhile(plugin, ward, project):
    plugin.apply_theme("survey")
    project.removeMapLayer(ward.id())
    plugin.undo.stack.undo()
    assert plugin.controller.story.theme_id == "afina-classic"


def test_story_with_a_theme_that_is_not_installed_says_so(qgis_parent, project, sample_story):
    panel = ThemePanel(project)
    sample_story.theme_id = "fireside"
    panel.show_story(sample_story)
    assert "isn't installed" in panel.status.text() and "AFINA Classic" in panel.status.text()


# Roles and colours follow the theme --------------------------------------------------------

def test_changing_a_role_restyles_a_themed_layer_and_survives_restore(plugin, ward):
    plugin.apply_theme("survey")
    combo = plugin.dock.roles.combos[ward.id()]
    combo.setCurrentIndex(combo.findData(roles.BOUNDARY))
    plugin.dock.roles._set(ward, combo)
    assert fill(ward) == "#F3F2EF"
    plugin.restore_map_styles()
    assert roles.role_of(ward) == roles.BOUNDARY  # not the role saved with the old style
    plugin.apply_theme("survey")
    assert roles.role_of(ward) == roles.BOUNDARY and fill(ward) == "#F3F2EF"


def test_colour_by_uses_the_theme_palette_and_goes_back(plugin, wells):  # noqa: F811
    panel = plugin.dock.roles
    plugin.apply_theme("survey")
    panel.colour_by.setCurrentIndex(panel.colour_by.findData("status"))
    panel._colour()
    colours = [c.symbol().color().name().upper() for c in wells.renderer().categories()]
    assert set(colours) <= {c.upper() for c in theme("survey").palette} | {roles.OTHER_COLOUR}
    panel.colour_by.setCurrentIndex(0)
    panel._colour()
    assert fill(wells) == "#FFFFFF"  # Survey's plain marker


# Trying a theme changes nothing --------------------------------------------------------------

def test_styled_copies_leave_the_project_alone(project, ward):
    roles.set_role(ward, roles.ZONE)
    before = fill(ward)
    copies = styles.styled_copies(theme("survey"), [ward])
    assert fill(copies[ward.id()]) == "#E9D3A6"
    assert fill(ward) == before and ward.styleManager().styles() == ["default"]
    settings = render.settings_for(
        MapView(0, 0, 1, 1, "EPSG:4326", 1000, 0, [ward.id()]), project, "",
        styles.style_overrides(copies))
    assert "233,211,166" in settings.layerStyleOverrides()[ward.id()]


def test_preview_export_draws_the_theme_and_leaves_layers_alone(
    story, project, wells, tmp_path  # noqa: F811
):
    roles.set_role(wells, roles.POINTS)
    before = wells.styleManager().styles()

    def pictures(try_theme):
        done = []
        job = ExportJob(story, ExportOptions(str(tmp_path / "p.html"), force=True,
                                             try_theme=try_theme), project)
        job.finished.connect(done.append)
        job.start()
        assert wait_for(lambda: done)
        return dict(job.maps)

    assert pictures(None) != pictures(theme("survey"))
    assert wells.styleManager().styles() == before


def test_preview_dialog_without_web_engine_shows_the_map(
    qgis_parent, story, project, wells, monkeypatch  # noqa: F811
):
    from danaus.ui import theme_preview

    opened = []
    monkeypatch.setattr(theme_preview.QDesktopServices, "openUrl",
                        lambda url: opened.append(url.toLocalFile()))
    roles.set_role(wells, roles.POINTS)
    dialog = ThemePreviewDialog(
        story, MapView(), qgis_parent, project, web_view=lambda _crash: None)
    assert wait_for(lambda: "afina-classic" in dialog.pictures)
    dialog.tiles.tiles["story-arc"].click()
    dialog.tiles.tiles["survey"].click()  # the first click's result must not arrive late
    assert wait_for(lambda: "survey" in dialog.pictures)
    assert "story-arc" not in dialog.pictures and not dialog.picture.full.isNull()
    assert dialog.theme_id == "survey"
    dialog.open_in_browser()
    assert wait_for(lambda: opened)
    text = Path(opened[0]).read_text(encoding="utf-8")
    assert '"id":"survey"' in text
    assert story.theme_id == "afina-classic"  # trying isn't choosing
    dialog.reject()
    assert dialog.folder.exists()  # the browser may still need it


def test_preview_dialog_with_a_web_view_loads_the_page_once(
    qgis_parent, story, project, wells  # noqa: F811
):
    from qgis.PyQt.QtWidgets import QWidget

    class FakeWeb(QWidget):
        def __init__(self):
            super().__init__()
            self.loaded = []

        def load(self, url):
            self.loaded.append(url.fileName())

    web = FakeWeb()
    dialog = ThemePreviewDialog(story, MapView(), qgis_parent, project, web_view=lambda _crash: web)
    assert wait_for(lambda: web.loaded)
    dialog.show_theme("survey")
    assert wait_for(lambda: len(web.loaded) == 2)
    dialog.show_theme("afina-classic")  # kept from the first time, so it shows at once
    assert web.loaded == ["afina-classic.html", "survey.html", "afina-classic.html"]
    dialog.reject()
    assert not dialog.folder.exists()


def test_preview_falls_back_to_the_map_when_the_web_engine_crashes(
    qgis_parent, story, project, wells  # noqa: F811
):
    from qgis.PyQt.QtWidgets import QWidget

    class CrashingWeb(QWidget):
        def __init__(self, on_crash):
            super().__init__()
            self.on_crash = on_crash

        def load(self, url):
            self.on_crash()
            self.on_crash()  # Chromium tries twice

    dialog = ThemePreviewDialog(story, MapView(), qgis_parent, project, web_view=CrashingWeb)
    assert wait_for(lambda: "afina-classic" in dialog.pictures)
    assert dialog.web is None and dialog.stack.currentWidget() is dialog.picture
    assert dialog.browser_button.isEnabled() and "browser" in dialog.status.text()
    dialog.show_theme("survey")  # later themes go straight to the picture
    assert wait_for(lambda: "survey" in dialog.pictures)
    dialog.reject()


def test_preview_dialog_works_before_there_is_a_story(qgis_parent, project, ward):
    from danaus.core.model import Story

    view = MapView(0, 0, 1, 1, "EPSG:4326", 1000, 0, [ward.id()])
    dialog = ThemePreviewDialog(Story(), view, qgis_parent, project, web_view=lambda _crash: None)
    assert wait_for(lambda: dialog.pictures)
    assert not dialog.browser_button.isEnabled()
    assert "at least one chapter" in dialog.status.text()
    dialog.reject()


# Themed layers in the interactive map ---------------------------------------------------

def test_interactive_map_keeps_theme_sizes_hollow_outlines_and_dots(project):
    def style(geometry, role):
        layer = QgsVectorLayer(f"{geometry}?crs=EPSG:4326", "x", "memory")
        roles.set_role(layer, role)
        styles.apply_theme(theme("afina-classic"), [layer])
        found, _ = map_layers.style_for(layer)
        json.dumps(found)
        return found

    point = style("Point", roles.POINTS)[0]["paint"]
    assert point["circle-radius"] == pytest.approx(4.5, abs=0.05)  # theme.json: 9 px across
    assert point["circle-stroke-width"] == pytest.approx(1.5, abs=0.05)
    outline = style("Polygon", roles.BOUNDARY)
    assert outline[0]["paint"]["fill-opacity"] == 0
    assert outline[1]["paint"]["line-width"] == pytest.approx(2, abs=0.05)
    route = style("LineString", roles.ROUTE)[0]
    assert route["paint"]["line-width"] == pytest.approx(3, abs=0.05)
    assert route["paint"]["line-dasharray"] == pytest.approx([0.1, 8], abs=0.05)
    assert route["layout"]["line-cap"] == "round"


def test_project_theme_state_is_saved_with_the_project(project, ward, tmp_path):
    roles.set_role(ward, roles.ZONE)
    styles.apply_theme(theme("survey"), [ward])
    path = str(tmp_path / "p.qgz")
    assert project.write(path)
    again = QgsProject()
    assert again.read(path)
    layer = again.mapLayer(ward.id())
    assert styles.applied_theme(layer) == "survey"
    assert styles.restore_original(layer)
