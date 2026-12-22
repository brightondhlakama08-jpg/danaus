# SPDX-License-Identifier: GPL-2.0-or-later
"""Story Format conversion and the exporter, on real layers and real rendering."""

import base64
import json
import re
import time
import zipfile
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from qgis.core import (
    QgsApplication,
    QgsCategorizedSymbolRenderer,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsGraduatedSymbolRenderer,
    QgsPalLayerSettings,
    QgsRendererCategory,
    QgsRendererRange,
    QgsSymbol,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)

from danaus.core import story_format
from danaus.core.model import (
    EMOTION_FACTS,
    Chapter,
    Draft,
    DriverResult,
    Image,
    Intro,
    MapView,
    Mood,
    Story,
)
from danaus.export import exporter, html, layers
from danaus.export.assets import Assets
from danaus.export.exporter import ExportJob, ExportOptions

from .test_emotion import field_type

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "schemas" / "danaus-story-v1.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())
NOW = None


def check_schema(doc):
    errors = sorted(VALIDATOR.iter_errors(doc), key=lambda e: list(e.path))
    assert not errors, [f"{list(e.path)}: {e.message}" for e in errors[:5]]


def wait_for(condition, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        QgsApplication.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def wells(project):
    layer = QgsVectorLayer("Point?crs=EPSG:4326", "Wells", "memory")
    layer.dataProvider().addAttributes(
        [
            QgsField("name", field_type("QString")),
            QgsField("owner", field_type("QString")),
            QgsField("status", field_type("QString")),
            QgsField("depth", field_type("Double")),
        ]
    )
    layer.updateFields()
    rows = [("North well", "Jane Moyo", "wet", 40.0), ("South well", "Sam Ncube", "dry", 90.0)]
    features = []
    for i, row in enumerate(rows):
        feature = QgsFeature(layer.fields())
        feature.setAttributes(list(row))
        feature.setGeometry(QgsGeometry.fromWkt(f"Point({31.0 + i * 0.02} -17.8)"))
        features.append(feature)
    layer.dataProvider().addFeatures(features)
    layer.updateExtents()
    project.addMapLayer(layer)
    return layer


def view_for(layer, **kw):
    return MapView(30.9, -17.9, 31.1, -17.7, "EPSG:4326", 50000, 0, [layer.id()], **kw)


@pytest.fixture
def story(wells):
    return Story(
        intro=Intro(title="Water under Harare", subtitle="Sample data", author="AFINA, Jo"),
        chapters=[
            Chapter(
                id="c1",
                title="Study area",
                place_name="Harare",
                body_html="<p>Safe</p><script>alert(1)</script>",
                notes="PRIVATE-NOTE",
                view=view_for(wells),
                map_alt="Two wells",
                map_caption="Sample wells",
                mood=Mood("tension", -0.4, 0.7, [
                    DriverResult(label="Risk", value=4.0, unit="class", source="Floods",
                                 basis="story"),
                ]),
                drafts=[Draft(target="body_html", text="PENDING-DRAFT")],
            ),
            Chapter(id="c2", title="Results", view=view_for(wells), mood=Mood("hope", 0.6, 0.4)),
        ],
    )


def export(story, tmp_path, name="story.html", project=None, **kw):
    results, failures = [], []
    job = ExportJob(story, ExportOptions(str(tmp_path / name), **kw), project)
    job.finished.connect(results.append)
    job.failed.connect(failures.append)
    job.start()
    assert wait_for(lambda: results or failures)
    assert not failures, failures
    return results[0]


def story_json(text):
    data = re.search(r'id="danaus-story">(.*?)</script>', text, re.S).group(1)
    return json.loads(data)


# Format -----------------------------------------------------------------------


def test_document_matches_the_schema(story, project):
    doc = story_format.to_v1(story, Assets(), project=project)
    doc["chapters"][0]["mapImage"] = {"asset": "x", "alt": "y"}
    check_schema(doc)
    assert doc["story"]["slug"] == "water-under-harare"
    assert doc["story"]["authors"] == ["AFINA", "Jo"]


def test_private_fields_never_cross_the_boundary(story, project, wells):
    doc = story_format.to_v1(story, Assets(), project=project)
    text = json.dumps(doc)
    assert "PRIVATE-NOTE" not in text
    assert "PENDING-DRAFT" not in text
    assert wells.id() not in text
    assert "<script" not in text
    assert doc["chapters"][0]["body"] == "<p>Safe</p>"


def test_facts_mode_drops_the_mood_and_keeps_the_numbers(story, project):
    story.emotion_mode = EMOTION_FACTS
    doc = story_format.to_v1(story, Assets(), project=project)
    chapter = doc["chapters"][0]
    assert chapter["mood"]["name"] == "" and chapter["mood"]["valence"] is None
    assert chapter["mood"]["drivers"][0]["value"] == 4.0
    assert chapter["mood"]["grade"]["vignette"] == 0
    assert doc["emotion"]["arc"] == []


def test_camera(story, project):
    camera = story_format.to_v1(story, Assets(), project=project)["chapters"][0]["camera"]
    assert camera["center"] == [31.0, -17.8]
    assert camera["bounds"] == [30.9, -17.9, 31.1, -17.7]
    assert 10 < camera["zoom"] < 13
    assert camera["easing"] == "ease-in"  # tension, from moods.json


def test_rotation_reverses_into_bearing(story, project):
    story.chapters[0].view.rotation = 30
    camera = story_format.to_v1(story, Assets(), project=project)["chapters"][0]["camera"]
    assert camera["bearing"] == -30


def test_reading_time():
    assert story_format.reading_seconds("<p>" + "word " * 200 + "</p>") == 60


# HTML safety -------------------------------------------------------------------


def test_hostile_title_cannot_end_the_json_script():
    doc = {"story": {"title": "</script><script>alert(1)</script>", "language": "en"},
           "chapters": [], "theme": {"id": "afina"}}
    text = html.page(doc, lite=True)
    assert "</script><script>alert" not in text
    assert story_json(text)["story"]["title"] == doc["story"]["title"]


def test_policy_blocks_all_network_offline():
    policy = html.content_policy({}, linked=False)
    assert "default-src 'none'" in policy
    assert "https:" not in policy and "http:" not in policy


def test_policy_allows_network_only_with_an_online_basemap():
    assert "https:" in html.content_policy({"basemap": {"url": "https://x"}}, linked=False)


def test_embed_snippet_escapes():
    snippet = html.embed_snippet('https://a.example/"x', 'A "story"')
    assert "<iframe" in snippet and 'title="A &quot;story&quot;"' in snippet
    assert '"x"' not in snippet


def test_noscript_has_the_words(story, project):
    doc = story_format.to_v1(story, Assets(), project=project)
    assert "<noscript><h1>Water under Harare</h1>" in html.noscript(doc)


# Export ------------------------------------------------------------------------


def test_image_export_is_one_small_file_without_private_data(story, project, tmp_path, wells):
    result = export(story, tmp_path, project=project)
    text = Path(result.path).read_text(encoding="utf-8")
    assert result.bytes < 1024 * 1024  # the brief's budget for a typical image story
    assert "maplibregl" not in text  # the lite player
    doc = story_json(text)
    check_schema(doc)
    assert len({c["mapImage"]["asset"] for c in doc["chapters"]}) >= 1
    assert all(a["data"].startswith("data:") for a in doc["assets"])
    for secret in ("PRIVATE-NOTE", "PENDING-DRAFT", wells.id(), "Jane Moyo"):
        assert secret not in text
    assert "@font-face" in text and "Jost" in text


def test_map_export_publishes_no_attributes_unless_chosen(story, project, tmp_path, wells):
    symbol = QgsSymbol.defaultSymbol(wells.geometryType())
    wells.setRenderer(
        QgsCategorizedSymbolRenderer(
            "status", [QgsRendererCategory("wet", symbol.clone(), "Wet"),
                       QgsRendererCategory("dry", symbol.clone(), "Dry")]
        )
    )
    result = export(story, tmp_path, project=project, map_mode="interactive", force=True)
    text = Path(result.path).read_text(encoding="utf-8")
    assert "maplibregl" in text
    doc = story_json(text)
    check_schema(doc)
    asset = next(a for a in doc["assets"] if a["mime"] == "application/geo+json")
    geojson = base64.b64decode(asset["data"].split(",", 1)[1]).decode("utf-8")
    for private in ("Jane Moyo", "Sam Ncube", "owner", "wet", "dry", "depth"):
        assert private not in geojson, private
    collection = json.loads(geojson)
    assert sorted(f["properties"]["_c"] for f in collection["features"]) == [0, 1]
    assert doc["chapters"][0]["layers"] == ["layer-1"]
    assert wells.id() not in text


def test_chosen_popup_fields_are_published(story, project, tmp_path, wells):
    story.layer_options = {wells.id(): {"popup_fields": ["name"]}}
    result = export(story, tmp_path, project=project, map_mode="interactive", force=True)
    doc = story_json(Path(result.path).read_text(encoding="utf-8"))
    asset = next(a for a in doc["assets"] if a["mime"] == "application/geo+json")
    geojson = base64.b64decode(asset["data"].split(",", 1)[1]).decode("utf-8")
    assert "North well" in geojson and "Jane Moyo" not in geojson
    assert doc["layers"][0]["popupFields"] == ["name"]


def test_map_mode_warns_about_layers_it_cannot_carry(story, project, tmp_path):
    from qgis.core import QgsCoordinateReferenceSystem, QgsRasterLayer

    path = tmp_path / "dem.asc"
    rows = ["ncols 2", "nrows 2", "xllcorner 31", "yllcorner -18", "cellsize 0.1", "1 2", "3 4"]
    path.write_text(chr(10).join(rows) + chr(10))
    dem = QgsRasterLayer(str(path), "Elevation")
    dem.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
    project.addMapLayer(dem)
    story.chapters[0].view.layers.append(dem.id())
    result = export(story, tmp_path, project=project, map_mode="interactive", force=True)
    assert "Elevation" in result.message and result.path


def test_over_the_limit_offers_a_zip_and_writes_nothing(story, project, tmp_path):
    result = export(story, tmp_path, project=project, map_mode="interactive", limit_mb=1)
    assert result.over_limit and "zip" in result.message and result.path == ""
    assert not (tmp_path / "story.html").exists()


def test_zip_export_is_a_folder_with_licences(story, project, tmp_path):
    result = export(story, tmp_path, "story.zip", project=project, as_zip=True)
    with zipfile.ZipFile(result.path) as archive:
        names = archive.namelist()
        index = archive.read("water-under-harare/index.html").decode("utf-8")
    top = {n.split("/")[0] for n in names}
    assert top == {"water-under-harare"}
    assert "water-under-harare/fonts/OFL.txt" in names
    assert "water-under-harare/danaus-player-lite.js" in names
    assert any(n.startswith("water-under-harare/assets/") for n in names)
    assert "data:image/jpeg" not in index


def test_problems_stop_the_export(tmp_path, project):
    failures = []
    job = ExportJob(Story(), ExportOptions(str(tmp_path / "x.html")), project)
    job.failed.connect(failures.append)
    job.start()
    assert "needs a title" in failures[0]


def test_image_needs_to_be_readable(story, project, tmp_path):
    story.chapters[0].image = Image(path=str(tmp_path / "missing.png"), alt="x")
    failures = []
    job = ExportJob(story, ExportOptions(str(tmp_path / "x.html")), project)
    job.failed.connect(failures.append)
    job.start()
    assert wait_for(lambda: failures)
    assert "Couldn't" in failures[0]


# Symbology ---------------------------------------------------------------------


def test_graduated_style_and_class_index(project, wells):
    symbol = QgsSymbol.defaultSymbol(wells.geometryType())
    ranges = [QgsRendererRange(0, 50, symbol.clone(), "Shallow"),
              QgsRendererRange(50, 100, symbol.clone(), "Deep")]
    wells.setRenderer(QgsGraduatedSymbolRenderer("depth", ranges))
    styles, classifier = layers.style_for(wells)
    assert styles[0]["type"] == "circle"
    assert styles[0]["paint"]["circle-color"][0] == "match"
    assert layers._class_index(40.0, classifier) == 0
    assert layers._class_index(90.0, classifier) == 1
    assert layers._class_index(500.0, classifier) is None


def test_single_symbol_keeps_its_exact_colour(project):
    """A single colour must not go through the class lookup, or features turn grey."""
    from qgis.core import QgsLineSymbol

    line = QgsVectorLayer("LineString?crs=EPSG:4326", "L", "memory")
    line.renderer().setSymbol(QgsLineSymbol.createSimple({"color": "#00AFF0"}))
    styles, classifier = layers.style_for(line)
    assert styles[0]["paint"]["line-color"].lower() == "#00aff0"
    assert classifier == {}


def test_polygon_and_line_styles(project):
    poly = QgsVectorLayer("Polygon?crs=EPSG:4326", "P", "memory")
    line = QgsVectorLayer("LineString?crs=EPSG:4326", "L", "memory")
    assert [s["type"] for s in layers.style_for(poly)[0]] == ["fill", "line"]
    assert [s["type"] for s in layers.style_for(line)[0]] == ["line"]


def test_labels_become_points_for_the_player(project, wells):
    settings = QgsPalLayerSettings()
    settings.fieldName = "name"
    text_format = QgsTextFormat()
    text_format.setSize(10)
    settings.setFormat(text_format)
    wells.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    wells.setLabelsEnabled(True)
    job = layers.prepare(wells, "layer-1", {}, project)
    _, labels = layers.to_geojson(job)
    assert sorted(item[2] for item in labels) == ["North well", "South well"]


def test_simplify_reduces_vertices(project):
    layer = QgsVectorLayer("LineString?crs=EPSG:4326", "L", "memory")
    points = ",".join(f"{i * 0.001} {0.00001 * (i % 2)}" for i in range(200))
    feature = QgsFeature()
    feature.setGeometry(QgsGeometry.fromWkt(f"LineString({points})"))
    layer.dataProvider().addFeatures([feature])
    project.addMapLayer(layer)
    full, _ = layers.to_geojson(layers.prepare(layer, "a", {}, project))
    thin, _ = layers.to_geojson(layers.prepare(layer, "a", {"simplify": 0.001}, project))
    assert len(thin) < len(full) / 5


def test_module_exports_are_stable():
    assert exporter.ExportOptions("x").limit_mb == 15


# Publish dialog ----------------------------------------------------------------


def test_publish_dialog_saves_and_gives_an_embed_snippet(
    qgis_parent, story, project, tmp_path, settings
):
    from danaus.ui.publish_dialog import PublishDialog

    dialog = PublishDialog(story, qgis_parent, settings)
    assert dialog.pending_note.isHidden() is False  # one AI draft isn't accepted
    dialog.run(str(tmp_path / "out.html"))
    assert wait_for(lambda: dialog.job is None)
    assert (tmp_path / "out.html").exists()
    assert "Saved." in dialog.status.text()
    dialog.embed_url.setText("https://afina.example/story/")
    assert 'src="https://afina.example/story/"' in dialog.embed.toPlainText()
    assert dialog.link_button.isEnabled()


def test_publish_dialog_stops_on_problems(qgis_parent, settings):
    from danaus.ui.publish_dialog import PublishDialog

    dialog = PublishDialog(Story(), qgis_parent, settings)
    assert "needs a title" in dialog.problems.text()
    assert not dialog.save_button.isEnabled()
