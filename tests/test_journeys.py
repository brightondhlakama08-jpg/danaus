# SPDX-License-Identifier: GPL-2.0-or-later
"""Routes from points: times, privacy, splitting, stops, styling and publishing."""

import json
import math
import random

import pytest
from qgis.core import (
    QgsExpression,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QDate, QDateTime, QTime

import danaus
from danaus import roles
from danaus.core.model import LAYOUT_SWIPE, Chapter, MapView, Story, TimeSetting
from danaus.export.exporter import ExportJob, ExportOptions
from danaus.flow import journeys, layouts
from danaus.flow.journeys import Fix, Options
from danaus.themes import styles
from danaus.themes.package import bundled_themes
from danaus.ui.theme_combo import choose, choose_layout

from .test_emotion import field_type
from .test_export import check_schema, wait_for

DAY = journeys.seconds("2026-03-04 08:00")
MIN = 60


def drive(start=DAY, minutes=60, x=31.0, speed=0.001, name=""):
    """One fix a minute, heading east about 105 m each time."""
    return [Fix(start + i * MIN, x + i * speed, -18.0, name) for i in range(minutes)]


def with_stop():
    """20 minutes' drive, 40 minutes at the clinic, 20 minutes' drive."""
    there = drive(minutes=20)
    stay = [Fix(there[-1].t + i * MIN, 31.02, -18.0, "Clinic") for i in range(1, 41)]
    back = drive(stay[-1].t + MIN, 20, 31.021)
    return there + stay + back


@pytest.fixture
def points(project):
    layer = QgsVectorLayer("Point?crs=EPSG:4326", "GPS log", "memory")
    layer.dataProvider().addAttributes([
        QgsField("seen", field_type("QString")), QgsField("ranger", field_type("QString"))])
    layer.updateFields()
    features = []
    for fix in with_stop():
        feature = QgsFeature(layer.fields())
        feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(fix.x, fix.y)))
        feature.setAttributes([journeys.iso(fix.t) + ".000+02:00", "Tendai M"])
        features.append(feature)
    random.Random(1).shuffle(features)  # order must come from the times
    layer.dataProvider().addFeatures(features)
    layer.updateExtents()
    project.addMapLayer(layer)
    return layer


# Times ---------------------------------------------------------------------------------------

def test_times_keep_the_clock_the_data_shows():
    assert journeys.iso(journeys.seconds("2026-03-03T10:35:00.000+02:00")) == (
        "2026-03-03T10:35:00")
    assert journeys.iso(journeys.seconds(QDateTime(QDate(2026, 3, 3), QTime(10, 35)))) == (
        "2026-03-03T10:35:00")
    assert journeys.iso(journeys.seconds(QDate(2026, 3, 3))) == "2026-03-03T00:00:00"


@pytest.mark.parametrize("value", [None, "", "soon", "2026-13-01", "2026-02-30", 12, "WP-105"])
def test_other_values_are_not_times(value):
    assert journeys.seconds(value) is None


def test_time_fields_are_found_by_what_they_hold(qgis_app, points):
    assert journeys.time_fields(points) == ["seen"]


# Splitting and stops -------------------------------------------------------------------------

def test_a_gap_splits_the_route_and_adds_no_distance():
    fixes = drive(minutes=10) + drive(DAY + 5 * 3600, 10, x=32.0)
    parts = journeys.split_gaps(fixes, 60)
    assert [len(p) for p in parts] == [10, 10]
    assert len(journeys.split_gaps(fixes, 0)) == 1


def test_stops_are_found_with_name_and_times():
    (stop,) = journeys.find_stops(with_stop(), 100, 30)
    assert stop.name == "Clinic"
    assert stop.x == pytest.approx(31.02, abs=0.001)
    assert (stop.leave - stop.arrive) / 60 >= 39
    assert journeys.find_stops(drive(), 50, 30) == []


def test_a_short_list_of_visits_makes_every_place_a_stop():
    visits = [Fix(DAY + i * 86400, 31 + i / 10, -18, f"Ward {i}") for i in range(4)]
    groups = {"": visits}
    assert journeys.suggest_gap(groups) == 0
    (journey,) = journeys.build(groups, Options())
    assert [s.name for s in journey.stops] == ["Ward 0", "Ward 1", "Ward 2", "Ward 3"]
    assert journey.stops[0].km is None
    assert journey.stops[1].km == pytest.approx(10.6, abs=0.1)


def test_dense_logs_split_at_an_hour():
    assert journeys.suggest_gap({"": drive()}) == 60


# Privacy -------------------------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(12))
def test_nothing_near_either_end_is_kept_at_any_time(seed):
    out = drive(minutes=40)
    passes_home = drive(out[-1].t + MIN, 5, x=31.0)  # comes past home again mid-journey
    away = drive(passes_home[-1].t + MIN, 40, x=31.1)
    fixes = out + passes_home + away
    kept = journeys.hide_ends(fixes, 200, random.Random(seed))
    assert kept
    for end in (fixes[0], fixes[-1]):
        assert min(journeys.metres(f, end) for f in kept) > 200


@pytest.mark.parametrize("where", [0, 20, 39])
def test_a_gps_error_is_left_out_wherever_it_is(where):
    fixes = drive(minutes=40)
    real = list(fixes)
    fixes[where] = Fix(fixes[where].t, 0.0, 0.0)
    groups, count = journeys.leave_out_jumps({"": fixes})
    assert count == 1
    assert groups[""] == real[:where] + real[where + 1:]


def test_a_real_flight_is_kept():
    flight = drive(minutes=10) + drive(DAY + 3 * 3600, 10, x=40.0)
    assert journeys.leave_out_jumps({"": flight}) == ({"": flight}, 0)


def test_hidden_circle_is_not_centred_on_home():
    fixes = [Fix(DAY + i, 31 + 0.004 * math.cos(i / 10), -18 + 0.004 * math.sin(i / 10))
             for i in range(63)]
    fixes = [Fix(DAY - 1, 31, -18), *fixes, Fix(DAY + 999, 31, -18)]
    edges = {round(min(journeys.metres(f, fixes[0]) for f in
                       journeys.hide_ends(drive(minutes=40), 200, random.Random(s))))
             for s in range(8)}
    assert len(edges) > 1  # the cut-off moves, so it doesn't give the centre away


def test_hiding_cuts_the_line_and_the_name():
    home_twice = drive(minutes=30) + drive(DAY + 1800, 5, 31.0) + drive(DAY + 2100, 30, 31.05)
    (journey,) = journeys.build({"Tendai M": home_twice}, Options(hide_m=200), random.Random(3))
    assert journey.name == "Journey 1"
    assert len(journey.parts) == 2  # not one line running straight past the hidden place


def test_journeys_that_never_leave_home_are_left_out():
    stay = [Fix(DAY + i * MIN, 31, -18) for i in range(30)]
    assert journeys.build({"": stay}, Options(hide_m=200)) == []


def test_routes_that_follow_people_are_warned_about(qgis_app):
    layer = QgsVectorLayer("LineString?crs=EPSG:4326&field=ranger:string", "Patrol", "memory")
    roles.set_role(layer, roles.ROUTE)
    assert "lead to their home" in roles.sensitive_warning(layer)
    layer.setCustomProperty(journeys.PROTECTED_KEY, 200)
    assert roles.sensitive_warning(layer) == ""
    road = QgsVectorLayer("LineString?crs=EPSG:4326&field=name:string", "Trail", "memory")
    roles.set_role(road, roles.ROUTE)
    assert roles.sensitive_warning(road) == ""


# The layer -----------------------------------------------------------------------------------

def test_route_layer_is_saved_with_times_and_never_replaces(qgis_app, tmp_path):
    found = journeys.build({"": with_stop()}, Options())
    path = str(tmp_path / "journeys.gpkg")
    first = journeys.route_layer(found, "Patrol route", path)
    second = journeys.route_layer(found, "Patrol route", path, hide_m=200)
    assert first.isValid() and second.name() == "Patrol route 2"
    assert first.featureCount() == 1
    feature = next(first.getFeatures())
    assert QgsWkbTypes.hasM(first.wkbType())
    assert feature["km"] == pytest.approx(4.1, abs=0.3)
    assert feature["start"].toString("yyyy-MM-dd HH:mm") == "2026-03-04 08:00"
    assert roles.role_of(first) == roles.ROUTE and journeys.is_journey(first)
    assert first.temporalProperties().isActive()


@pytest.mark.parametrize("how", ["time", "speed"])
def test_route_colours_change_along_the_line_and_survive_a_theme(qgis_app, how):
    from qgis.core import QgsExpressionContext, QgsExpressionContextScope, QgsSymbolLayer

    layer = journeys.route_layer(journeys.build({"": with_stop()}, Options()), "r")
    survey = next(t for t in bundled_themes() if t.id == "survey")
    styles.colour_route(survey, layer, how)
    styles.apply_theme(next(t for t in bundled_themes() if t.id == "story-arc"), [layer])
    inner = layer.renderer().symbol().symbolLayer(0).subSymbol().symbolLayer(0)
    kinds = getattr(QgsSymbolLayer, "Property", QgsSymbolLayer)
    key = getattr(kinds, "StrokeColor", None) or QgsSymbolLayer.PropertyStrokeColor
    expression = QgsExpression(inner.dataDefinedProperties().property(key).asExpression())
    seen = set()
    feature = next(layer.getFeatures())
    count = feature.geometry().constGet().numPoints() - 1
    for part in (1, count // 2, count):
        context = QgsExpressionContext()
        context.appendScope(QgsExpressionContextScope())
        context.lastScope().setVariable("geometry_part_num", part)
        context.setFeature(feature)
        context.setFields(layer.fields())
        value = expression.evaluate(context)
        assert not expression.hasEvalError(), expression.evalErrorString()
        seen.add(value)
    assert len(seen) == (3 if how == "time" else 2)  # equally fast before and after the stop


# Chapters and layouts ------------------------------------------------------------------------

def test_stops_become_dated_chapters(qgis_app):
    visits = [Fix(DAY + i * 3600, 31 + i / 10, -18, f"Ward {i}") for i in range(3)]
    found = journeys.build({"": visits}, Options())
    made, left = journeys.chapters(found, ["route"])
    assert left == 0 and [c.title for c in made] == ["Ward 0", "Ward 1", "Ward 2"]
    assert made[1].time.start == "2026-03-04T09:00:00"
    assert made[1].facts == ["Arrived 09:00", "10.6 km from the last stop"]
    assert made[1].view.is_set and made[1].view.xmin < 31.0  # shows the way there too
    assert Story.from_dict(Story(chapters=made).to_dict()).chapters == made


def test_layout_suggestions_follow_the_data(qgis_app, project, points):
    roles.set_role(points, roles.POINTS)
    story = Story()
    idea = layouts.suggest(project, story)
    assert (idea.layout, idea.ready) == ("timeline", False)
    assert "Make a route" in layouts.problem("timeline", project, story)
    route = journeys.route_layer(journeys.build({"": with_stop()}, Options()), "r")
    project.addMapLayer(route)
    assert layouts.suggest(project, story).layout == "timeline"
    assert layouts.problem("timeline", project, story) == ""
    story.chapters = [Chapter(time=TimeSetting("date", d)) for d in ("2026-01-01", "2026-01-02")]
    assert layouts.suggest(project, story).layout == "fieldtour"


def test_two_years_suggest_a_comparison_and_impact_zones_a_report(qgis_app, project):
    impact = QgsVectorLayer("Polygon?crs=EPSG:4326", "Noise impact", "memory")
    roles.set_role(impact, roles.ZONE)
    project.addMapLayer(impact)
    assert layouts.suggest(project, Story()).layout == "report"
    for year in (2014, 2024):
        project.addMapLayer(QgsVectorLayer("Polygon?crs=EPSG:4326", f"Forest {year}", "memory"))
    idea = layouts.suggest(project, Story())
    assert (idea.layout, idea.ready) == ("swipe", False)
    ready = layouts.suggest(project, Story(chapters=[Chapter(layout=LAYOUT_SWIPE)]))
    assert ready.ready


def test_layout_choice_survives_a_theme_change_but_colours_do_not():
    story = Story(theme_overrides={"tokens": {"dark": True}})
    choose_layout(story, "report")
    choose(story, "story-arc")
    assert story.theme_overrides == {"layout": "report"}
    choose_layout(story, "")
    assert story.theme_overrides == {}


def test_average_speed_is_a_mood_driver(qgis_app, project):
    from danaus.core.model import Driver
    from danaus.emotion import metrics

    route = journeys.route_layer(journeys.build({"": drive()}, Options()), "Drive")
    plain = QgsVectorLayer("LineString?crs=EPSG:4326", "Road", "memory")
    project.addMapLayers([route, plain])
    view = MapView(30.9, -18.1, 31.03, -17.9, "EPSG:4326")
    story = Story(chapters=[Chapter(id="c", view=view)], drivers=[
        Driver(id="a", metric="speed", layer_id=route.id()),
        Driver(id="b", metric="speed", layer_id=plain.id())])
    out = metrics.measure(metrics.prepare(story, project))
    value, unit, source = out["a"]["c"]
    assert value == pytest.approx(6.4, abs=0.1) and (unit, source) == ("km/h", "Drive")
    assert out["b"]["c"][0] is None  # no recorded times, so no guess


def test_the_first_stop_shows_the_way_from_the_start(qgis_app):
    (chapter,), _left = journeys.chapters(
        journeys.build({"": with_stop()}, Options()), ["route"])
    assert chapter.view.xmin < 31.0


# Publishing ----------------------------------------------------------------------------------

def published(story, project, tmp_path, **options):
    done, failed = [], []
    job = ExportJob(story, ExportOptions(str(tmp_path / "s.html"), force=True, **options), project)
    job.finished.connect(done.append)
    job.failed.connect(failed.append)
    job.start()
    assert wait_for(lambda: done or failed)
    assert not failed
    text = (tmp_path / "s.html").read_text(encoding="utf-8")
    return json.loads(text.split('id="danaus-story">')[1].split("</script>")[0])


@pytest.fixture
def travel_story(project):
    route = journeys.route_layer(journeys.build({"": with_stop()}, Options()), "Route")
    project.addMapLayer(route)
    view = MapView(30.99, -18.03, 31.06, -17.97, "EPSG:4326", 0, 0, [route.id()])
    story = Story()
    story.intro.title = "Trip"
    story.chapters = [
        Chapter(title="Clinic", view=view, travelled_km=2.1,
                time=TimeSetting("date", "2026-03-04 08:21")),
        Chapter(title="Date only", view=view, time=TimeSetting("date", "2026-03-05")),
    ]
    return story


def test_times_are_published_only_in_layouts_that_use_them(project, travel_story, tmp_path):
    doc = published(travel_story, project, tmp_path, map_mode="interactive")
    check_schema(doc)
    assert "tracks" not in doc and "tracks" not in doc["chapters"][0]
    layer = next(a for a in doc["assets"] if a["mime"] == "application/geo+json")
    import base64

    geojson = json.loads(base64.b64decode(layer["data"].split(",")[1]))
    line = geojson["features"][0]["geometry"]["coordinates"]
    assert {len(p) for p in line} == {2}  # M values, the times, stay out of the map layer


def test_timeline_publishes_the_journey_and_where_it_runs(project, travel_story, tmp_path):
    choose_layout(travel_story, "timeline")
    doc = published(travel_story, project, tmp_path)
    check_schema(doc)
    (track,) = doc["tracks"]
    assert track["name"] == "Journey 1"
    assert track["parts"][0][0][2] == DAY
    first, second = doc["chapters"]
    assert first["time"] == "2026-03-04T08:21:00" and first["timeHasClock"]
    assert not second["timeHasClock"]
    assert first["travelledKm"] == 2.1 and first["tracks"] == ["track-1"]
    x, y = first["mapImage"]["tracks"]["track-1"][0][0]
    assert 0 < x < 0.5 and y == pytest.approx(0.5, abs=0.01)


def test_long_logs_are_thinned_but_keep_their_ends(qgis_app):
    log = [Fix(DAY + i, 31 + i * 1e-5, -18) for i in range(5000)]
    layer = journeys.route_layer(journeys.build({"": log}, Options()), "r")
    ((_name, (part,)),) = journeys.published_tracks(layer)
    assert len(part) <= journeys.MAX_PUBLISHED_POINTS + 1
    assert part[0][2] == log[0].t and part[-1][2] == log[-1].t


# The dialog and the plugin -------------------------------------------------------------------

def test_make_route_through_the_plugin(qgis_iface, qgis_canvas, project, points, settings,
                                       monkeypatch):
    from danaus.ui import journey_dialog

    settings.show_welcome = False
    plugin = danaus.classFactory(qgis_iface)
    plugin.initGui()
    plugin.action.setChecked(True)
    qgis_canvas.setLayers([points])
    plugin.iface.mapCanvas = lambda: qgis_canvas

    def go(dialog):
        assert dialog.time.currentText() == "seen" and dialog.person.isChecked()
        assert dialog.gap.value() == 60
        assert "1 journeys, 1 stops" in dialog.summary.text()
        return journey_dialog.QDialog.DialogCode.Accepted

    monkeypatch.setattr(journey_dialog.JourneyDialog, "exec", go)
    try:
        plugin.make_route()
        routes = [lyr for lyr in project.mapLayers().values() if journeys.is_journey(lyr)]
        assert len(routes) == 1
        assert routes[0].customProperty(journeys.PROTECTED_KEY) == 200
        (chapter,) = plugin.controller.story.chapters
        assert chapter.view.layers == [routes[0].id()]  # the raw points aren't in the chapter
        assert not project.layerTreeRoot().findLayer(points.id()).isVisible()
        panel = plugin.dock.theme
        assert not panel.suggest_button.isHidden()
        assert panel.suggest_button.text() == "Use Timeline"
        panel.suggest_button.click()
        assert plugin.controller.story.theme_overrides == {"layout": "timeline"}
        assert panel.layout_choice.currentData() == "timeline"
        plugin.undo.stack.undo()
        assert panel.layout_choice.currentData() == ""
    finally:
        plugin.unload()


def test_dialog_explains_a_layer_without_times(qgis_parent, qgis_app):
    from danaus.ui.journey_dialog import JourneyDialog

    project = QgsProject()
    assert "Add a layer" in JourneyDialog(qgis_parent, project).summary.text()
    layer = QgsVectorLayer("Point?crs=EPSG:4326&field=a:string", "Taps", "memory")
    project.addMapLayer(layer)
    dialog = JourneyDialog(qgis_parent, project)
    assert "no field with dates" in dialog.summary.text() and not dialog.ok.isEnabled()
