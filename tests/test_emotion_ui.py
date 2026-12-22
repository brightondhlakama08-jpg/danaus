# SPDX-License-Identifier: GPL-2.0-or-later
import pytest
from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QPoint
from qgis.PyQt.QtGui import QImage, QPainter
from qgis.PyQt.QtWidgets import QTableWidget

from danaus.core.model import Chapter, Driver, DriverResult, Mood, Story
from danaus.ui.arc_widget import ArcWidget
from danaus.ui.why_mood import DriverEditor, DriversDialog, WhyMoodDialog

from .test_emotion import memory


@pytest.fixture
def story():
    return Story(
        chapters=[
            Chapter(id="a", title="One", mood=Mood("hope", 0.6, 0.4)),
            Chapter(id="b", title="Two", mood=Mood("fear", -0.8, 0.9, drivers=[
                DriverResult(label="Flood risk", value=4.0, unit="class", source="Floods",
                             score=1.0, basis="story"),
            ])),
            Chapter(id="c", title="Three"),
            Chapter(id="d", title="Four", mood=Mood("calm", 0.4, 0.1)),
        ]
    )


def render(widget, width=300, height=90):
    widget.resize(width, height)
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    widget.render(painter, QPoint(0, 0))
    painter.end()
    return image


def test_arc_draws_and_leaves_a_gap_where_there_is_no_mood(qgis_parent, story):
    widget = ArcWidget(qgis_parent)
    widget.set_story(story)
    assert widget.points[2] is None
    assert [len(run) for run in widget._runs()] == [2, 1]
    image = render(widget)
    assert any(image.pixelColor(x, y).alpha() for x in range(0, 300, 3) for y in range(0, 70, 3))


def test_arc_uses_one_axis_and_describes_itself(qgis_parent, story):
    widget = ArcWidget(qgis_parent)
    widget.resize(300, 90)
    widget.set_story(story)
    assert widget._y(0.6) < widget._y(0) < widget._y(-0.8)  # pleasant is up
    assert "chapter 2: fear" in widget.accessibleDescription()


def test_arc_hides_with_no_moods(qgis_parent):
    widget = ArcWidget(qgis_parent)
    widget.set_story(Story(chapters=[Chapter()]))
    assert widget.isHidden()


def test_why_panel_lists_value_unit_and_source(qgis_parent, story):
    dialog = WhyMoodDialog(story.chapter("b"), story, qgis_parent)
    tables = dialog.findChildren(QTableWidget)
    drivers = next(t for t in tables if t.rowCount() == 1)
    cells = [drivers.item(0, c).text() for c in range(drivers.columnCount())]
    assert cells[:4] == ["Flood risk", "4", "class", "Floods"]
    assert "compared with this story" in cells
    assert next(t for t in tables if t.rowCount() == 4).item(2, 1).text() == "no mood"


def test_no_mood_chapter_explains_itself(qgis_parent, story):
    from qgis.PyQt.QtWidgets import QLabel

    dialog = WhyMoodDialog(story.chapter("c"), story, qgis_parent)
    texts = " ".join(w.text() for w in dialog.findChildren(QLabel))
    assert "never guessed" in texts


def test_override_locks_and_clearing_unlocks(qgis_parent, story):
    chapter = story.chapter("b")
    dialog = WhyMoodDialog(chapter, story, qgis_parent)
    dialog.mood_choice.setCurrentIndex(dialog.mood_choice.findData("resolve"))
    dialog._save()
    assert chapter.mood.name == "resolve" and chapter.mood.locked
    assert chapter.mood.drivers[0].value == 4.0

    dialog = WhyMoodDialog(chapter, story, qgis_parent)
    assert dialog.mood_choice.currentData() == "resolve"
    dialog.mood_choice.setCurrentIndex(0)
    dialog._save()
    assert not chapter.mood.locked


def test_driver_editor_saves_a_field_driver(qgis_parent, project):
    layer = memory("Point", "Risk", "Point(0 0)")
    project.addMapLayer(layer)
    driver = Driver()
    dialog = DriverEditor(driver, qgis_parent, project)
    dialog.metric.setCurrentIndex(dialog.metric.findData("field_mean"))
    dialog.layer.setCurrentIndex(dialog.layer.findData(layer.id()))
    assert dialog.field.currentText() == "risk"
    dialog.label.setText("Flood risk")
    dialog.effect.setCurrentIndex(dialog.effect.findData("tense"))
    dialog.use_range.setChecked(True)
    dialog.low.setValue(0)
    dialog.high.setValue(5)
    dialog._save()
    assert (driver.metric, driver.layer_id, driver.field_name) == (
        "field_mean", layer.id(), "risk"
    )
    assert (driver.range_min, driver.range_max) == (0, 5)


def test_range_must_be_valid(qgis_parent, project, monkeypatch):
    from qgis.PyQt.QtWidgets import QMessageBox

    layer = memory("Point", "Risk", "Point(0 0)")
    project.addMapLayer(layer)
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a: warned.append(a)))
    driver = Driver()
    dialog = DriverEditor(driver, qgis_parent, project)
    dialog.use_range.setChecked(True)
    dialog.low.setValue(5)
    dialog.high.setValue(1)
    dialog._save()
    assert warned and driver.metric == ""


def test_drivers_dialog_lists_and_removes(qgis_parent, project):
    story = Story(drivers=[Driver(label="Risk", effect="tense")])
    dialog = DriversDialog(story, qgis_parent, project)
    assert dialog.list.count() == 1
    assert "more tense" in dialog.list.item(0).text()
    dialog.list.setCurrentRow(0)
    dialog._remove()
    assert story.drivers == [] and dialog.list.count() == 0
    QgsApplication.processEvents()
