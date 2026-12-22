# SPDX-License-Identifier: GPL-2.0-or-later
"""Scoring rules, the honesty guarantees, and metrics on real layers."""

import copy
import threading

import pytest
from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsPointXY,
    QgsRasterLayer,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QMetaType, QVariant

from danaus.ai import context
from danaus.core.model import (
    EMOTION_FACTS,
    Chapter,
    Driver,
    MapView,
    Mood,
    Story,
)
from danaus.emotion import metrics, scoring

MOODS = scoring.load_moods()["moods"]


def driver(**kw):
    defaults = {"id": "d", "label": "Flood risk", "unit": "class", "effect": "tense"}
    return Driver(**{**defaults, **kw})


def story_with(*ids, **kw):
    return Story(chapters=[Chapter(id=i, title=i) for i in ids], **kw)


# Mapping file -----------------------------------------------------------------


def test_moods_file_has_the_ten_named_moods_in_range():
    assert set(MOODS) == {
        "calm", "hope", "wonder", "joy", "triumph", "tension", "fear", "grief", "longing",
        "resolve",
    }
    for mood in MOODS.values():
        assert -1 <= mood["valence"] <= 1 and 0 <= mood["arousal"] <= 1
        for key in ("tone", "camera", "type_weight", "grade", "music"):
            assert key in mood


@pytest.mark.parametrize(
    ("valence", "arousal", "name"),
    [(-0.8, 0.95, "fear"), (-0.7, 0.2, "grief"), (0.5, 0.1, "calm"), (0.8, 0.95, "triumph"),
     (-0.4, 0.7, "tension")],
)
def test_nearest_mood(valence, arousal, name):
    assert scoring.nearest_mood(valence, arousal, MOODS) == name


# Scoring ----------------------------------------------------------------------


def test_scores_are_relative_to_the_story_without_a_range():
    scores = scoring.driver_scores(driver(), {"a": 10.0, "b": 20.0, "c": 30.0})
    assert scores["a"] == (0.0, "story")
    assert scores["b"] == (0.5, "story")
    assert scores["c"] == (1.0, "story")


def test_a_fixed_range_prevents_a_safe_area_reading_as_fear():
    """Relative scoring would call the worst chapter of a safe area 'fear'."""
    measured = {"d": {"a": (0.1, "class", "L"), "b": (0.2, "class", "L")}}

    relative = story_with("a", "b")
    relative.drivers = [driver()]
    scoring.score_story(relative, measured)
    assert relative.chapter("b").mood.drivers[0].score == 1.0

    anchored = story_with("a", "b")
    anchored.drivers = [driver(range_min=0.0, range_max=5.0)]
    scoring.score_story(anchored, measured)
    result = anchored.chapter("b").mood.drivers[0]
    assert result.score == 0.04 and result.basis == "range"
    assert anchored.chapter("b").mood.name not in ("fear", "tension", "grief")


def test_no_data_means_no_mood():
    story = story_with("a", "b")
    story.drivers = [driver()]
    scoring.score_story(story, {"d": {"a": (None, "", "L")}})
    assert story.chapter("a").mood.name == "" and story.chapter("a").mood.valence is None
    assert story.chapter("b").mood.name == ""


def test_one_chapter_without_a_range_stays_unscored_but_keeps_its_number():
    story = story_with("a")
    story.drivers = [driver()]
    scoring.score_story(story, {"d": {"a": (7.0, "class", "L")}})
    mood = story.chapter("a").mood
    assert mood.name == "" and mood.drivers[0].value == 7.0 and mood.drivers[0].score is None


def test_all_equal_values_give_no_mood():
    story = story_with("a", "b")
    story.drivers = [driver()]
    scoring.score_story(story, {"d": {"a": (5, "", ""), "b": (5, "", "")}})
    assert story.chapter("a").mood.name == ""


def test_direction_changes_the_sign():
    tense = scoring.combine([_result(1.0, "tense")])
    hopeful = scoring.combine([_result(1.0, "hopeful")])
    assert tense == (-1.0, 1.0) and hopeful == (1.0, 1.0)


def _result(score, effect, weight=1.0):
    from danaus.core.model import DriverResult

    return DriverResult(score=score, effect=effect, weight=weight)


def test_weights_count():
    valence, _ = scoring.combine([_result(1.0, "hopeful", 3.0), _result(1.0, "tense", 1.0)])
    assert valence == 0.5


def test_a_mood_never_changes_a_stored_number():
    story = story_with("a", "b")
    story.drivers = [driver()]
    measured = {"d": {"a": (1234.5678, "people", "Census"), "b": (2.0, "people", "Census")}}
    before = copy.deepcopy(measured)
    scoring.score_story(story, measured)
    assert measured == before
    result = story.chapter("a").mood.drivers[0]
    assert (result.value, result.unit, result.source) == (1234.5678, "people", "Census")
    assert scoring.facts_lines(story.chapter("a")) == [
        "Flood risk: 1234.57 people (source: Census)"
    ]


def test_locked_mood_survives_rescoring_and_numbers_update():
    story = story_with("a", "b")
    story.drivers = [driver()]
    story.chapter("a").mood = Mood(name="hope", locked=True)
    scoring.score_story(story, {"d": {"a": (1, "", ""), "b": (9, "", "")}})
    mood = story.chapter("a").mood
    assert mood.name == "hope" and mood.locked and mood.drivers[0].value == 1


def test_facts_mode_is_neutral_but_keeps_the_drivers():
    story = story_with("a", "b", emotion_mode=EMOTION_FACTS)
    story.drivers = [driver()]
    scoring.score_story(story, {"d": {"a": (1, "", ""), "b": (9, "", "")}})
    chapter = story.chapter("b")
    assert chapter.mood.drivers
    style = scoring.style_for(chapter, story)
    assert style["grade"]["vignette"] == 0 and style["music"] == ""
    assert style["tone"].startswith("Neutral")


def test_facts_mode_hides_the_mood_from_the_ai(project):
    story = story_with("a", emotion_mode=EMOTION_FACTS)
    story.chapter("a").mood = Mood(name="fear")
    assert context.snapshot(story, project).chapters[0]["mood"] == ""
    story.emotion_mode = "full"
    snap = context.snapshot(story, project)
    assert snap.chapters[0]["mood"] == "fear"
    assert "tone" in snap.chapters[0]


# Metrics on real layers -------------------------------------------------------


VIEW = MapView(0.0, 0.0, 1.0, 1.0, "EPSG:4326", 1000)


def field_type(name):
    if Qgis.versionInt() >= 33800:
        return getattr(QMetaType.Type, name)
    return getattr(QVariant, {"QString": "String"}.get(name, name))


def memory(kind, name, *wkts, values=None):
    layer = QgsVectorLayer(f"{kind}?crs=EPSG:4326", name, "memory")
    layer.dataProvider().addAttributes([QgsField("risk", field_type("Double"))])
    layer.updateFields()
    features = []
    for i, wkt in enumerate(wkts):
        feature = QgsFeature(layer.fields())
        feature.setGeometry(QgsGeometry.fromWkt(wkt))
        feature.setAttributes([values[i] if values else 1.0])
        features.append(feature)
    layer.dataProvider().addFeatures(features)
    layer.updateExtents()
    return layer


def measure(project, drv, layer, second=None):
    project.addMapLayer(layer)
    if second:
        project.addMapLayer(second)
        drv.params["layer_after"] = second.id()
    drv.layer_id = layer.id()
    story = Story(chapters=[Chapter(id="c", view=copy.deepcopy(VIEW))], drivers=[drv])
    return metrics.measure(metrics.prepare(story, project))[drv.id]["c"]


def test_field_mean(project):
    layer = memory("Point", "Risk", "Point(0.2 0.2)", "Point(0.8 0.8)", "Point(5 5)",
                   values=[2.0, 4.0, 99.0])
    assert measure(project, driver(metric=metrics.FIELD_MEAN, field_name="risk"), layer) == (
        3.0, "class", "Risk"
    )


def test_density_uses_real_area(project):
    layer = memory("Point", "Homes", "Point(0.2 0.2)", "Point(0.8 0.8)")
    value, unit, _ = measure(project, driver(metric=metrics.DENSITY), layer)
    # One degree square at the equator is about 12,300 km².
    assert unit == "per km²"
    assert value == pytest.approx(2 / 12300, abs=0.001)


def test_share_of_cover(project):
    layer = memory("Polygon", "Water", "Polygon((0 0,0.5 0,0.5 1,0 1,0 0))",
                   "Polygon((0.4 0,0.5 0,0.5 1,0.4 1,0.4 0))")
    assert measure(project, driver(metric=metrics.SHARE), layer)[0] == pytest.approx(50.0)


def test_events_count_only_inside_the_view(project):
    layer = memory("Point", "Fires", "Point(0.2 0.2)", "Point(5 5)")
    assert measure(project, driver(metric=metrics.EVENTS), layer)[:2] == (1, "events")


def test_proximity_in_km(project):
    layer = memory("Point", "Well", "Point(1.5 0.5)")
    value, unit, _ = measure(project, driver(metric=metrics.PROXIMITY), layer)
    assert unit == "km" and value == pytest.approx(111.3, abs=1)


def test_distance_along_a_route(project):
    layer = memory("LineString", "Marimba", "LineString(-1 0.5, 0.5 0.5, 3 0.5)")
    value, unit, _ = measure(project, driver(metric=metrics.ROUTE_DISTANCE), layer)
    assert unit == "km" and value == pytest.approx(167, abs=2)


def test_change_in_area_between_two_layers(project):
    before = memory("Polygon", "Built 2010", "Polygon((0 0,0.1 0,0.1 0.1,0 0.1,0 0))")
    after = memory("Polygon", "Built 2020", "Polygon((0 0,0.2 0,0.2 0.2,0 0.2,0 0))")
    value, unit, _ = measure(project, driver(metric=metrics.CHANGE), before, after)
    assert unit == "km²" and value == pytest.approx(0.03 * 12300, rel=0.05)


@pytest.fixture
def dem(tmp_path, project):
    """A small tilted surface: 0 m in the west, 900 m in the east."""
    path = tmp_path / "dem.asc"
    rows = "\n".join(" ".join(str(c * 100) for c in range(10)) for _ in range(10))
    path.write_text(
        f"ncols 10\nnrows 10\nxllcorner 0\nyllcorner 0\ncellsize 0.1\nNODATA_value -9999\n{rows}\n"
    )
    layer = QgsRasterLayer(str(path), "DEM")
    layer.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
    assert layer.isValid()
    return layer


def test_raster_mean_and_relief(project, dem):
    assert measure(project, driver(metric=metrics.RASTER_MEAN, unit="m"), dem)[0] == 450
    assert measure(project, driver(id="r", metric=metrics.RELIEF), dem)[:2] == (900, "m")


def test_mean_slope_is_gentle_on_a_gentle_tilt(project, dem):
    value, unit, _ = measure(project, driver(metric=metrics.SLOPE), dem)
    # 900 m over about 100 km is roughly half a degree.
    assert unit == "degrees" and 0.2 < value < 1.0


def test_a_chapter_outside_the_data_has_no_value(project):
    layer = memory("Point", "Risk", "Point(5 5)")
    assert measure(project, driver(metric=metrics.FIELD_MEAN, field_name="risk"), layer)[0] is None


def test_deleted_layer_is_skipped(project):
    story = Story(chapters=[Chapter(id="c", view=VIEW)], drivers=[driver(layer_id="gone")])
    assert metrics.measure(metrics.prepare(story, project)) == {}


def test_metrics_run_off_the_main_thread(project):
    layer = memory("Point", "Risk", "Point(0.2 0.2)")
    project.addMapLayer(layer)
    drv = driver(metric=metrics.EVENTS, layer_id=layer.id())
    story = Story(chapters=[Chapter(id="c", view=VIEW)], drivers=[drv])
    prepared = metrics.prepare(story, project)
    out = {}
    thread = threading.Thread(target=lambda: out.update(metrics.measure(prepared)))
    thread.start()
    thread.join()
    assert out[drv.id]["c"][0] == 1


def test_extent_is_reprojected_to_the_layer(project):
    layer = memory("Point", "Risk", "Point(0.2 0.2)")
    project.addMapLayer(layer)
    source = metrics._copy_layer(layer)
    mercator = QgsCoordinateReferenceSystem("EPSG:3857")
    rect = QgsRectangle(0, 0, 111319, 111325)  # about one degree in Web Mercator
    value, _ = metrics.measure_one(
        driver(metric=metrics.EVENTS), source, None, rect, mercator, project.transformContext()
    )
    assert value == 1


def test_all_metrics_are_declared():
    assert len(metrics.METRICS) == 11
    assert QgsPointXY(0, 0).x() == 0
