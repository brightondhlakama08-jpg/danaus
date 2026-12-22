# SPDX-License-Identifier: GPL-2.0-or-later
"""Export synthetic stories with the real exporter, for the player's browser tests.

Run with scripts/qgis-python.bat scripts/export_fixtures.py [output_dir]
Everything here is invented SAMPLE DATA around Harare.
"""

import copy
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="danaus-fixtures-")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":  # the offscreen platform has no font folder of its own
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsCategorizedSymbolRenderer,
    QgsFeature,
    QgsField,
    QgsFillSymbol,
    QgsGeometry,
    QgsLineSymbol,
    QgsMapThemeCollection,
    QgsPalLayerSettings,
    QgsProject,
    QgsRendererCategory,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtCore import QVariant  # noqa: E402

app = QgsApplication([], True)
app.initQgis()


def memory(kind, name, fields, rows):
    layer = QgsVectorLayer(f"{kind}?crs=EPSG:4326", name, "memory")
    layer.dataProvider().addAttributes([QgsField(n, t) for n, t in fields])
    layer.updateFields()
    features = []
    for wkt, values in rows:
        feature = QgsFeature(layer.fields())
        feature.setGeometry(QgsGeometry.fromWkt(wkt))
        feature.setAttributes(values)
        features.append(feature)
    layer.dataProvider().addFeatures(features)
    layer.updateExtents()
    QgsProject.instance().addMapLayer(layer)
    return layer


def build_project():
    wetland = memory(
        "Polygon", "Sample wetland", [("zone", QVariant.String)],
        [
            ("Polygon((30.98 -17.84,31.02 -17.84,31.03 -17.80,30.99 -17.79,30.98 -17.84))",
             ["core"]),
            ("Polygon((31.03 -17.80,31.06 -17.80,31.06 -17.77,31.03 -17.77,31.03 -17.80))",
             ["edge"]),
        ],
    )
    wetland.setRenderer(
        QgsCategorizedSymbolRenderer(
            "zone",
            [
                QgsRendererCategory("core", QgsFillSymbol.createSimple({"color": "#A7C77F"}),
                                    "Core"),
                QgsRendererCategory("edge", QgsFillSymbol.createSimple({"color": "#E3C15E"}),
                                    "Edge"),
            ],
        )
    )
    river = memory(
        "LineString", "Sample river", [("name", QVariant.String)],
        [("LineString(30.95 -17.76,31.00 -17.80,31.05 -17.86,31.10 -17.90)", ["Sample stream"])],
    )
    river.renderer().setSymbol(QgsLineSymbol.createSimple({"color": "#00AFF0", "width": "0.8"}))
    wells = memory(
        "Point", "Sample wells", [("name", QVariant.String), ("owner", QVariant.String)],
        [
            ("Point(31.00 -17.82)", ["Well A", "PRIVATE-OWNER"]),
            ("Point(31.04 -17.79)", ["Well B", "PRIVATE-OWNER"]),
        ],
    )
    settings = QgsPalLayerSettings()
    settings.fieldName = "name"
    text_format = QgsTextFormat()
    text_format.setSize(10)
    settings.setFormat(text_format)
    wells.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    wells.setLabelsEnabled(True)

    project = QgsProject.instance()
    root = project.layerTreeRoot()
    collection = project.mapThemeCollection()
    for name, hidden in (("Before", wells), ("After", None)):
        for node in root.findLayers():
            node.setItemVisibilityChecked(node.layer() is not hidden)
        collection.insert(name, QgsMapThemeCollection.createThemeFromCurrentState(
            root, _model(root)))
    for node in root.findLayers():
        node.setItemVisibilityChecked(True)
    return wetland, river, wells


def _model(root):
    from qgis.core import QgsLayerTreeModel

    return QgsLayerTreeModel(root)


def build_story(layers):
    from danaus.core.model import (
        LAYOUT_FULL,
        LAYOUT_SIDE,
        LAYOUT_SWIPE,
        Chapter,
        DriverResult,
        Intro,
        MapView,
        Mood,
        Story,
    )

    ids = [layer.id() for layer in layers]

    def view(x0, y0, x1, y1):
        return MapView(x0, y0, x1, y1, "EPSG:4326", 25000, 0, list(ids))

    risk = DriverResult(label="Built-up area", value=12.5, unit="%", source="Sample buildings",
                        basis="story")
    chapters = [
        Chapter(
            id="one", title="The sample wetland", place_name="Harare (sample data)",
            layout=LAYOUT_SIDE, view=view(30.92, -17.90, 31.08, -17.74),
            body_html="<p>This story uses <strong>invented sample data</strong> around Harare.</p>"
                      "<p>Scroll to move through it, or press the arrow keys.</p>",
            map_alt="A wetland beside a stream, with two wells.",
            map_caption="Sample data only.",
            show_legend=True,
            mood=Mood("calm", 0.45, 0.15, [risk]), facts=["Built-up area: 12.5 %"],
        ),
        Chapter(
            id="two", title="Where the water goes", place_name="Stream (sample data)",
            layout=LAYOUT_FULL, view=view(30.96, -17.88, 31.06, -17.78),
            body_html="<h3>Downstream</h3><p>The stream runs south-east.</p>"
                      "<ul><li>Past the wetland</li>"
                      '<li>Past <a href="https://example.org/">a link</a></li></ul>',
            map_alt="A close view of the stream.",
            mood=Mood("tension", -0.4, 0.7, [risk]),
        ),
        Chapter(
            id="three", title="Before and after", place_name="Wells (sample data)",
            layout=LAYOUT_SWIPE, view=view(30.98, -17.84, 31.06, -17.76),
            swipe_theme_before="Before", swipe_theme_after="After",
            body_html="<p>Drag the slider to compare the two map themes.</p>",
            map_alt="The wetland with and without the wells.",
            mood=Mood("hope", 0.65, 0.4, [risk]),
        ),
    ]
    return Story(
        intro=Intro(title="A sample story map", subtitle="Invented data around Harare",
                    author="AFINA", date="October 2026"),
        chapters=chapters,
    )


def build_journeys(story):
    """Two invented field days: chapters at their stops, and dated chapters with no route."""
    from danaus.core.model import LAYOUT_SWIPE, Story, TimeSetting
    from danaus.flow import journeys
    from danaus.flow.journeys import Fix

    def leg(start, begin, end, minutes, name=""):
        t = journeys.seconds(start)
        return [Fix(t + i * 60, begin[0] + (end[0] - begin[0]) * i / minutes,
                    begin[1] + (end[1] - begin[1]) * i / minutes, name if i == 0 else "")
                for i in range(minutes + 1)]

    depot, wetland, wells = (30.96, -17.86), (31.00, -17.81), (31.05, -17.785)
    team_a = (leg("2026-03-03 08:00", depot, wetland, 60)
              + leg("2026-03-03 09:01", wetland, wetland, 45, "Sample wetland")
              + leg("2026-03-04 08:30", wetland, wells, 70)
              + leg("2026-03-04 09:41", wells, wells, 40, "Sample wells"))
    team_b = (leg("2026-03-03 10:00", (31.08, -17.88), (31.05, -17.83), 50)
              + leg("2026-03-03 10:51", (31.05, -17.83), wetland, 60))
    found = journeys.build({"Team A": team_a, "Team B": team_b}, journeys.Options(gap_min=120))
    route = journeys.route_layer(found, "Sample routes")
    route.renderer().setSymbol(QgsLineSymbol.createSimple({"color": "#67625E", "width": "0.5"}))
    QgsProject.instance().addMapLayer(route)
    chapters, _left = journeys.chapters(found, [route.id(), *story.chapters[0].view.layers])
    for chapter in chapters:
        chapter.body_html = "<p>The team checked the site and took notes.</p>"
        chapter.map_alt = f"The way to {chapter.title}."
    trip = Story(intro=copy.deepcopy(story.intro), chapters=chapters)
    dates = copy.deepcopy(story)
    for chapter, day in zip(dates.chapters, ("2014-06-01", "2019-06-01", "2024-06-01")):
        chapter.time = TimeSetting("date", day)
    pair = copy.deepcopy(story)
    first = copy.deepcopy(pair.chapters[2])
    first.id, first.title, first.layout = "zero", "The same place, twice", LAYOUT_SWIPE
    pair.chapters.insert(0, first)
    return trip, dates, pair


def export_layouts(story, out):
    trip, dates, pair = build_journeys(story)
    for name, source, options in (
        ("cinematic", story, {}), ("report", story, {}), ("swipe", pair, {}),
        ("timeline", trip, {}), ("fieldtour", trip, {}),
        ("timeline-map", trip, {"map_mode": "interactive", "force": True}), ("dates", dates, {}),
    ):
        layout = {"timeline-map": "timeline", "dates": "timeline"}.get(name, name)
        source.theme_overrides = {"layout": layout}
        export(source, out / f"layout-{name}.html", **options)


def export(story, path, **options):
    from danaus.export.exporter import ExportJob, ExportOptions

    results, failures = [], []
    job = ExportJob(story, ExportOptions(str(path), **options))
    job.finished.connect(results.append)
    job.failed.connect(failures.append)
    job.start()
    end = time.time() + 60
    while not (results or failures) and time.time() < end:
        QgsApplication.processEvents()
        time.sleep(0.01)
    if failures or not results:
        raise SystemExit(f"Export failed: {failures}")
    print(path, results[0].bytes)


def export_sound(story, out):
    """A story with generated test tones, encoded for real. Skipped without ffmpeg."""
    from danaus.audio import tracks
    from danaus.core.model import AudioTrack
    from tests.test_audio import FFMPEG

    if not FFMPEG:
        print("ffmpeg not found: sound fixture skipped")
        return
    folder = Path(tempfile.mkdtemp(prefix="danaus-tones-"))
    for name, freq, seconds in (("voice", 440, 4), ("bed", 220, 3)):
        subprocess.run(  # noqa: S603 (fixed arguments)
            [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
             f"sine=frequency={freq}:duration={seconds}", str(folder / f"{name}.wav")],
            check=True,
        )
    sound = copy.deepcopy(story)
    chapter = sound.chapters[0]
    chapter.narration_script = "The water is low this year. People walk further to fetch it."
    tracks.set_track(chapter, AudioTrack(kind="narration", path=str(folder / "voice.wav")))
    tracks.set_track(chapter, AudioTrack(kind="ambience", path=str(folder / "bed.wav"), volume=0.6))
    tracks.attach_script(chapter, 4.0)
    tracks.set_track(sound.chapters[1], AudioTrack(kind="ambience", path=str(folder / "bed.wav")))
    export(sound, out / "sound.html", ffmpeg=FFMPEG)


def export_built_theme(story, out):
    """A story in a theme saved by the theme builder's own code: square, compact, sliding."""
    from danaus.themes import author
    from danaus.themes.library import ThemeLibrary

    library = ThemeLibrary()  # in this script's temporary QGIS profile
    base = library.default()
    data = copy.deepcopy(base.data)
    data.update(id="fixture-made", name="Fixture made", version="1.0.0", tier="organisation")
    data["tokens"].update(radius_px=0, density="compact")
    data["motion"].update(transition="slide", fly_to_ms=3600)
    sources = {name: base.path(name) for name in author.carried_files(data)}
    story.theme_id, story.theme_overrides = author.save(data, library, sources).id, {}
    export(story, out / "built-theme.html")


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    layers = build_project()
    story = build_story(layers)
    export(story, out / "image.html")
    export(story, out / "map.html", map_mode="interactive", force=True)
    export(story, out / "story.zip", as_zip=True)
    with zipfile.ZipFile(out / "story.zip") as archive:
        archive.extractall(out / "unzipped")
    export_sound(story, out)
    export_layouts(copy.deepcopy(story), out)
    from danaus.themes.resolve import from_setting

    # The old Dusk and Paper looks, as themes with overrides (see themes/resolve.py).
    for look in ("dusk", "paper"):
        story.theme_id, story.theme_overrides = from_setting(look)
        export(story, out / f"{look}.html")
    story.theme_id, story.theme_overrides = "story-arc", {}
    export(story, out / "story-arc.html")
    export_built_theme(story, out)
    story.theme_id, story.theme_overrides = from_setting("afina")
    story.intro.title = 'Hostile <img src=x onerror="window.__xss=1"> title'
    story.chapters[0].title = "<script>window.__xss=2</script>Chapter"
    story.chapters[0].place_name = '<img src=x onerror="window.__xss=3">'
    story.chapters[0].body_html = (
        '<p>Text</p><img src=x onerror="window.__xss=4">'
        '<a href="javascript:window.__xss=5">link</a><script>window.__xss=6</script>'
    )
    story.closing.credits = "</script><script>window.__xss=7</script>"
    export(story, out / "hostile.html")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "player" / "e2e" / "fixtures")
    app.exitQgis()
