# SPDX-License-Identifier: GPL-2.0-or-later
"""Capture, chapter actions, undo and templates, through the real plugin object."""

import pytest
from qgis.core import QgsProject, QgsRectangle, QgsVectorLayer

from danaus.core import capture, storage, templates
from danaus.core.model import EMOTION_FACTS, EMOTION_FULL, Chapter


@pytest.fixture
def layers(project):
    a = QgsVectorLayer("Point?crs=EPSG:4326", "boreholes", "memory")
    b = QgsVectorLayer("Polygon?crs=EPSG:4326", "wards", "memory")
    project.addMapLayers([a, b])
    return a, b


@pytest.fixture
def plugin(qgis_iface, project, settings):
    import danaus

    settings.show_welcome = False
    item = danaus.classFactory(qgis_iface)
    item.initGui()
    item.action.setChecked(True)
    yield item
    item.unload()


def set_canvas(canvas, layers):
    canvas.setLayers(list(layers))
    canvas.setDestinationCrs(layers[0].crs())
    canvas.setExtent(QgsRectangle(30.9, -17.9, 31.1, -17.7))


def test_capture_reads_the_canvas(qgis_canvas, layers):
    set_canvas(qgis_canvas, layers)
    qgis_canvas.setRotation(15)
    view = capture.capture_view(qgis_canvas, "Wet season")
    assert view.is_set and view.crs == "EPSG:4326"
    assert view.layers == [layers[0].id(), layers[1].id()]
    assert view.rotation == 15 and view.theme == "Wet season"
    assert view.scale > 0
    qgis_canvas.setRotation(0)


def test_apply_view_restores_extent_visibility_and_reports_missing(qgis_canvas, layers, project):
    a, b = layers
    set_canvas(qgis_canvas, layers)
    view = capture.capture_view(qgis_canvas)
    view.layers = [a.id(), "gone-layer"]
    qgis_canvas.setExtent(QgsRectangle(0, 0, 1, 1))
    missing = capture.apply_view(view, qgis_canvas, project)
    assert missing == ["gone-layer"]
    root = project.layerTreeRoot()
    assert root.findLayer(a.id()).isVisible()
    assert not root.findLayer(b.id()).isVisible()
    assert qgis_canvas.extent().contains(QgsRectangle(30.95, -17.85, 31.05, -17.75))


def test_add_chapter_captures_the_map_and_saves(plugin, qgis_canvas, layers, project):
    set_canvas(qgis_canvas, layers)
    plugin.iface.mapCanvas = lambda: qgis_canvas
    plugin.add_chapter()
    saved = storage.load_from_project(project)
    assert len(saved.chapters) == 1
    assert saved.chapters[0].view.is_set
    assert saved.chapters[0].view.layers == [layers[0].id(), layers[1].id()]
    assert plugin.dock.chapter_list.count() == 1


def test_undo_covers_add_duplicate_move_delete(plugin, qgis_canvas, layers, project):
    set_canvas(qgis_canvas, layers)
    plugin.iface.mapCanvas = lambda: qgis_canvas
    plugin.add_chapter()
    plugin.add_chapter()
    story = plugin.controller.story
    first, second = [c.id for c in story.chapters]

    plugin.move_chapter(first, 1)
    assert [c.id for c in plugin.controller.story.chapters] == [second, first]
    plugin.undo.stack.undo()
    assert [c.id for c in plugin.controller.story.chapters] == [first, second]

    plugin.duplicate_chapter(first)
    assert len(plugin.controller.story.chapters) == 3
    assert plugin.controller.story.chapters[1].title.endswith("(copy)")
    plugin.undo.stack.undo()

    plugin.delete_chapter(first)
    assert [c.id for c in plugin.controller.story.chapters] == [second]
    plugin.undo.stack.undo()
    assert [c.id for c in plugin.controller.story.chapters] == [first, second]
    assert [c.id for c in storage.load_from_project(project).chapters] == [first, second]
    plugin.undo.stack.redo()
    assert [c.id for c in storage.load_from_project(project).chapters] == [second]


def test_move_past_the_ends_does_nothing(plugin, qgis_canvas, layers):
    set_canvas(qgis_canvas, layers)
    plugin.iface.mapCanvas = lambda: qgis_canvas
    plugin.add_chapter()
    only = plugin.controller.story.chapters[0].id
    plugin.move_chapter(only, -1)
    plugin.move_chapter(only, 1)
    assert plugin.undo.stack.count() == 1  # just the add


def test_recapture_keeps_text_and_changes_the_view(plugin, qgis_canvas, layers):
    set_canvas(qgis_canvas, layers)
    plugin.iface.mapCanvas = lambda: qgis_canvas
    plugin.add_chapter()
    chapter_id = plugin.controller.story.chapters[0].id
    plugin.controller.story.chapters[0].body_html = "<p>Keep me</p>"
    qgis_canvas.setExtent(QgsRectangle(10, 10, 11, 11))
    plugin.recapture(chapter_id)
    chapter = plugin.controller.story.chapters[0]
    assert chapter.body_html == "<p>Keep me</p>"
    assert 8 < chapter.view.xmin < 11  # the canvas widens the extent to fit its shape


def test_reorder_rejects_unknown_ids(plugin, qgis_canvas, layers):
    set_canvas(qgis_canvas, layers)
    plugin.iface.mapCanvas = lambda: qgis_canvas
    plugin.add_chapter()
    plugin._reorder(["nope"])
    assert len(plugin.controller.story.chapters) == 1


@pytest.mark.parametrize("template_id", [t.id for t in templates.TEMPLATES])
def test_templates_round_trip(template_id):
    story = templates.new_story(template_id, "Test")
    assert story.chapters and story.ai_instructions and story.template == template_id
    assert storage.loads(storage.dumps(story)) == story


def test_esia_template_defaults_to_facts_and_has_a_comment_chapter():
    story = templates.new_story("esia")
    assert story.emotion_mode == EMOTION_FACTS
    assert [c.title for c in story.chapters if c.comments_enabled] == ["Have your say"]
    assert templates.new_story("nature").emotion_mode == EMOTION_FULL
    assert len(story.chapters) == 9


def test_blank_story_has_no_chapters():
    assert templates.new_story("").chapters == []


def test_editor_saves_clean_html_and_requires_alt_text(qgis_parent, sample_story):
    from danaus.ui.chapter_editor import ChapterEditor

    chapter = sample_story.chapters[0]
    dlg = ChapterEditor(chapter, qgis_parent)
    dlg.body.edit.setHtml('<p>Safe <b>bold</b><img src=x onerror=alert(1)></p>')
    dlg.picker.alt.setText("")
    dlg._save = dlg._save  # the guard below must stop the save
    from qgis.PyQt.QtWidgets import QMessageBox

    warned = []
    original = QMessageBox.warning
    QMessageBox.warning = staticmethod(lambda *a, **k: warned.append(a))
    try:
        dlg._save()
        assert warned and chapter.image.alt == "Wetland with reeds"
        dlg.picker.alt.setText("A wetland")
        dlg._save()
    finally:
        QMessageBox.warning = original
    assert chapter.body_html == "<p>Safe <strong>bold</strong></p>"
    assert chapter.image.alt == "A wetland"


def test_project_change_clears_undo(plugin, qgis_canvas, layers):
    set_canvas(qgis_canvas, layers)
    plugin.iface.mapCanvas = lambda: qgis_canvas
    plugin.add_chapter()
    assert plugin.undo.stack.count() == 1
    QgsProject.instance().clear()
    assert plugin.undo.stack.count() == 0
    assert plugin.controller.story.chapters == []


def test_update_moods_runs_as_a_task_and_scores_through_undo(plugin, qgis_canvas, project):
    from danaus.core.model import Driver

    near = QgsVectorLayer("Point?crs=EPSG:4326", "Incidents", "memory")
    project.addMapLayer(near)
    from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

    feature = QgsFeature()
    feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0.5, 0.5)))
    near.dataProvider().addFeatures([feature])
    near.updateExtents()
    story = plugin.controller.story
    story.drivers = [Driver(metric="events", layer_id=near.id(), label="Incidents")]
    view = {"crs": "EPSG:4326", "xmax": 1.0, "ymax": 1.0, "scale": 1}
    from danaus.core.model import MapView

    story.chapters = [
        Chapter(id="in", title="In", view=MapView(**view)),
        Chapter(
            id="out", title="Out", view=MapView(xmin=5, ymin=5, xmax=6, ymax=6, crs="EPSG:4326")
        ),
    ]
    done = []
    plugin.update_moods(lambda: done.append(True))
    import time

    from qgis.core import QgsApplication

    end = time.time() + 5
    while not done and time.time() < end:
        QgsApplication.processEvents()
        time.sleep(0.01)
    assert done
    chapter = plugin.controller.story.chapter("in")
    assert chapter.mood.drivers[0].value == 1
    assert chapter.mood.name
    assert chapter.facts == ["Incidents: 1 events (source: Incidents)"]
    assert plugin.dock.arc.points[0] is not None
    plugin.undo.stack.undo()
    assert plugin.controller.story.chapter("in").mood.name == ""


def test_project_without_a_crs_uses_the_one_its_layers_share(plugin, qgis_canvas, layers, project):
    from qgis.core import QgsCoordinateReferenceSystem

    set_canvas(qgis_canvas, layers)
    qgis_canvas.setDestinationCrs(QgsCoordinateReferenceSystem())
    qgis_canvas.setExtent(QgsRectangle(30.9, -17.9, 31.1, -17.7))
    assert capture.capture_view(qgis_canvas).crs == "EPSG:4326"

    other = QgsVectorLayer("Point?crs=EPSG:3857", "metres", "memory")
    project.addMapLayer(other)
    qgis_canvas.setLayers([*layers, other])
    said = []
    plugin._message = lambda text, level: said.append(text)
    plugin.iface.mapCanvas = lambda: qgis_canvas
    plugin.add_chapter()  # degrees and metres together: there's no safe guess
    assert not plugin.controller.story.chapters[0].view.is_set
    assert "no coordinate system" in said[0]
