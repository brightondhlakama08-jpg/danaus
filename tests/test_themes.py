# SPDX-License-Identifier: GPL-2.0-or-later
"""Theme contract, packages, the theme library and styling layers by role."""

import copy
import json
import zipfile
from pathlib import Path

import pytest

from danaus.themes import package as pkg
from danaus.themes.package import ThemeError
from danaus.themes.validator import SchemaError, Validator

ROOT = Path(__file__).resolve().parent.parent
HANDOFF = ROOT / "danaus-handoff" / "shared"
PRACTICE = Path(__file__).resolve().parent / "fixtures" / "rukato"
BUNDLED = pkg.BUNDLED_DIR


def theme_json(theme_id="afina-classic") -> dict:
    return json.loads((BUNDLED / theme_id / "theme.json").read_text(encoding="utf-8"))


# Contract ---------------------------------------------------------------------------------

@pytest.mark.skipif(not HANDOFF.is_dir(), reason="danaus-handoff/ is not unpacked here")
@pytest.mark.parametrize(("shared", "ours"), [
    ("theme.schema.json", pkg.SCHEMA_PATH),
    ("afina-classic.theme.json", BUNDLED / "afina-classic" / "theme.json"),
])
def test_shared_files_are_byte_identical_to_the_handoff(shared, ours):
    assert (HANDOFF / shared).read_bytes() == Path(ours).read_bytes()


def mutations(doc: dict):
    """Small breakages, each of which the schema should catch (or allow)."""
    def change(fn):
        d = copy.deepcopy(doc)
        fn(d)
        return d

    yield change(lambda d: d.pop("tokens"))
    yield change(lambda d: d.update(id="Bad Id!"))
    yield change(lambda d: d.update(version="1.0"))
    yield change(lambda d: d.update(tier="gold"))
    yield change(lambda d: d.update(layout="carousel"))
    yield change(lambda d: d.update(surprise=1))
    yield change(lambda d: d.update({"x-anything": {"a": 1}}))  # allowed
    yield change(lambda d: d["tokens"]["colors"].update(accent="blue"))
    yield change(lambda d: d["tokens"]["colors"].update(accent="#12345"))
    yield change(lambda d: d["tokens"].update(radius_px=40))
    yield change(lambda d: d["tokens"].update(dark="yes"))
    yield change(lambda d: d["tokens"]["fonts"]["body"].update(licence="proprietary"))
    yield change(lambda d: d["map"]["roles"].pop("Route"))
    yield change(lambda d: d["map"]["roles"]["Zone"]["web"].update(fill_opacity=2))
    yield change(lambda d: d["map"]["roles"]["Zone"]["web"].update(dash="1,2"))
    yield change(lambda d: d["map"].update(categorical_palette=["#000000"]))
    yield change(lambda d: d["map"].update(categorical_palette=["#000000"] * 9))
    yield change(lambda d: d["motion"].update(respect_reduced_motion=False))
    yield change(lambda d: d["motion"].update(fly_to_ms=1.5))
    yield change(lambda d: d["motion"].update(fly_to_ms=2000.0))  # an integer in JSON terms
    yield change(lambda d: d["moods"].update(grief={"accent": "#000000"}))
    yield change(lambda d: d["moods"]["calm"].update(glow="#000000"))
    yield change(lambda d: d["sound"].update(ambient=None))
    yield change(lambda d: d["sound"].update(ambient=3))
    yield change(lambda d: d.update(schema_version="2.0"))
    yield change(lambda d: d.update(good_for=["a"] * 7))
    yield change(lambda d: d.update(name="A"))


@pytest.mark.parametrize("theme_id", ["afina-classic", "story-arc", "survey", "have-your-say"])
def test_bundled_validator_agrees_with_jsonschema(theme_id):
    jsonschema = pytest.importorskip("jsonschema")
    reference = jsonschema.Draft202012Validator(pkg.schema())
    ours = Validator(pkg.schema())
    doc = theme_json(theme_id)
    assert ours.errors(doc) == [] and reference.is_valid(doc)
    for broken in mutations(doc):
        assert (ours.errors(broken) == []) == reference.is_valid(broken), json.dumps(broken)[:200]


def test_validator_refuses_keywords_it_does_not_know():
    with pytest.raises(SchemaError):
        Validator({"type": "object", "oneOf": [{"type": "object"}]})


def test_errors_say_where():
    doc = theme_json()
    doc["tokens"]["colors"]["accent"] = "sky"
    assert any(e.startswith("tokens/colors/accent:") for e in pkg.validator().errors(doc))


# Bundled themes ---------------------------------------------------------------------------

def test_four_free_themes_ship_with_classic_first():
    themes = pkg.bundled_themes()
    assert [t.id for t in themes] == ["afina-classic", "have-your-say", "story-arc", "survey"]
    assert {t.tier for t in themes} == {"free"}
    assert {t.id: t.layout for t in themes} == {
        "afina-classic": "sidebar", "story-arc": "cinematic", "survey": "report",
        "have-your-say": "sidebar",
    }
    assert theme_json("have-your-say")["x-comments"]["enabled"] is True


@pytest.mark.parametrize("theme", pkg.bundled_themes(), ids=lambda t: t.id)
def test_status_colours_keep_their_meaning(theme):
    """Colour points by puts good, warning, bad first, so palettes must start that way."""
    colors = theme.colors
    assert [c.upper() for c in theme.palette[:3]] == [
        colors["positive"].upper(), colors["warning"].upper(), colors["negative"].upper()]
    assert len({c.upper() for c in theme.palette}) == len(theme.palette)


@pytest.mark.parametrize("theme", pkg.bundled_themes(), ids=lambda t: t.id)
def test_fonts_are_open_licensed_and_identical_to_the_source(theme):
    for font in theme.data["tokens"]["fonts"].values():
        if font.get("file"):
            assert font["licence"] in ("OFL", "Apache-2.0")
            path = theme.path(font["file"])
            assert (path.parent / "OFL.txt").is_file()
            assert path.read_bytes() == (ROOT / "third_party" / "jost" / path.name).read_bytes()


@pytest.mark.parametrize("theme", pkg.bundled_themes(), ids=lambda t: t.id)
def test_thumbnail_is_a_png(qgis_app, theme):
    from qgis.PyQt.QtGui import QImage

    image = QImage(str(theme.thumbnail))
    assert (image.width(), image.height()) == (640, 400)


@pytest.mark.parametrize("theme", pkg.bundled_themes(), ids=lambda t: t.id)
def test_print_layout_loads_with_its_items(qgis_app, theme):
    from qgis.core import QgsPrintLayout, QgsProject, QgsReadWriteContext
    from qgis.PyQt.QtXml import QDomDocument

    doc = QDomDocument()
    doc.setContent(theme.path(theme.data["print"]["qpt"]).read_text(encoding="utf-8"))
    project = QgsProject()  # must outlive the layout
    layout = QgsPrintLayout(project)
    layout.loadFromTemplate(doc, QgsReadWriteContext())
    ids = {item.id() for item in layout.items() if hasattr(item, "id")}
    assert {"title", "subtitle", "map", "legend", "scalebar", "north", "chapter_title",
            "chapter_text", "footer"} <= ids


# Moods ------------------------------------------------------------------------------------

def test_engine_moods_map_to_theme_moods():
    assert set(pkg.ENGINE_TO_THEME_MOOD.values()) <= set(pkg.MOODS)
    moods = json.loads((ROOT / "danaus" / "emotion" / "moods.json").read_text(encoding="utf-8"))
    assert set(moods["moods"]) == set(pkg.ENGINE_TO_THEME_MOOD)


def test_missing_mood_variant_falls_back_to_the_accent():
    classic = next(t for t in pkg.bundled_themes() if t.id == "afina-classic")
    grief = classic.mood("grief")  # AFINA Classic has no "sad" variant
    assert grief["fallback"] and grief["accent"] == classic.colors["accent"]
    assert grief["variant"] == "sad"
    arc = next(t for t in pkg.bundled_themes() if t.id == "story-arc")
    assert arc.mood("grief") == {**arc.data["moods"]["sad"], "variant": "sad", "fallback": False}
    assert arc.mood("wonder")["variant"] == "joy"
    assert not arc.mood("")["variant"]


# Packages ---------------------------------------------------------------------------------

def make_zip(path: Path, files: dict) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


def theme_files(theme_id="survey", new_id="my-theme") -> dict:
    """A complete theme as {name: bytes}, renamed so it can be installed."""
    root = BUNDLED / theme_id
    data = theme_json(theme_id)
    data["id"], data["name"], data["tier"] = new_id, "My theme", "organisation"
    files = {name: (root / name).read_bytes() for name in data["files"] if name != "theme.json"}
    files["theme.json"] = json.dumps(data).encode()
    return files


def test_pack_and_install_round_trip(qgis_app, tmp_path):
    from danaus.themes.library import ThemeLibrary

    source = tmp_path / "src"
    for name, data in theme_files().items():
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        (source / name).write_bytes(data)
    package = pkg.pack(source, tmp_path / "my.danaus-theme")
    library = ThemeLibrary(tmp_path / "lib")
    theme = library.install(package)
    assert theme.source == "installed" and theme.id == "my-theme"
    assert [t.id for t in library.installed()] == ["my-theme"]
    assert library.get("my-theme").id == "my-theme"
    library.remove("my-theme")
    assert library.installed() == []


def test_newest_installed_version_wins_and_unknown_falls_back(qgis_app, tmp_path):
    from danaus.themes.library import ThemeLibrary

    library = ThemeLibrary(tmp_path / "lib")
    for version in ("1.2.0", "1.10.0", "1.9.0"):
        files = theme_files()
        data = json.loads(files["theme.json"])
        data["version"] = version
        files["theme.json"] = json.dumps(data).encode()
        library.install(make_zip(tmp_path / f"{version}.danaus-theme", files))
    assert library.get("my-theme").version == "1.10.0"
    assert library.get("my-theme", "1.2.0").version == "1.2.0"
    assert library.get("not-here").id == "afina-classic"


def test_installed_theme_cannot_pose_as_a_bundled_one(qgis_app, tmp_path):
    from danaus.themes.library import ThemeLibrary

    files = theme_files(new_id="afina-classic")
    with pytest.raises(ThemeError, match="comes with Danaus"):
        ThemeLibrary(tmp_path / "lib").install(make_zip(tmp_path / "t.danaus-theme", files))
    with pytest.raises(ThemeError):
        ThemeLibrary(tmp_path / "lib").remove("afina-classic")


@pytest.mark.parametrize("breakage", [
    "traversal", "unlisted", "missing", "python", "form_code", "html_frame", "not_zip",
    "no_manifest", "bad_json", "listed_but_unused_type",
])
def test_unsafe_or_broken_packages_are_refused(tmp_path, breakage):
    files = theme_files()
    data = json.loads(files["theme.json"])
    if breakage == "traversal":
        files["../evil.png"] = b"x"
    elif breakage == "unlisted":
        files["extra.png"] = b"x"
    elif breakage == "missing":
        files.pop("styles/route.qml")
    elif breakage == "python":
        files["hook.py"] = b"print('hi')"
        data["files"].append("hook.py")
    elif breakage == "form_code":
        files["styles/points.qml"] += b"<editforminitcode>import os</editforminitcode>"
    elif breakage == "html_frame":
        files["print/report.qpt"] += b"<LayoutMultiFrame type='65649'/>"
    elif breakage == "no_manifest":
        files.pop("theme.json")
    elif breakage == "bad_json":
        files["theme.json"] = b"{not json"
    elif breakage == "listed_but_unused_type":
        files["page.html"] = b"<script>alert(1)</script>"
        data["files"].append("page.html")
    if breakage not in ("no_manifest", "bad_json"):
        files["theme.json"] = json.dumps(data).encode()
    path = tmp_path / "t.danaus-theme"
    if breakage == "not_zip":
        path.write_bytes(b"not a zip")
    else:
        make_zip(path, files)
    with pytest.raises(ThemeError):
        pkg.unpack(path, tmp_path / "out")
    assert not (tmp_path / "out").exists()
    assert not (tmp_path.parent / "evil.png").exists()


def test_licence_text_may_sit_unlisted():
    assert not pkg.check_files(BUNDLED / "afina-classic", theme_json())


def test_system_font_cannot_ship_a_file():
    doc = theme_json()
    doc["tokens"]["fonts"]["body"]["licence"] = "system"
    assert any("system font" in e for e in pkg.check_manifest(doc))


# Styling layers ---------------------------------------------------------------------------

def practice_layers():
    from qgis.core import QgsProject, QgsVectorLayer

    from danaus import roles

    project = QgsProject()
    assert project.read(str(PRACTICE / "rukato_practice.qgz"))
    csv = PRACTICE / "data" / "water_points.csv"
    water = QgsVectorLayer(
        f"file:///{csv.as_posix()}?delimiter=,&xField=_gps_longitude&yField=_gps_latitude"
        "&crs=EPSG:4326", "water_points", "delimitedtext")
    roles.set_role(water, roles.POINTS)
    project.addMapLayer(water)
    return project, {lyr.name(): lyr for lyr in project.mapLayers().values()}


def test_apply_styles_every_layer_by_role_and_keeps_colour_by(qgis_app):
    from danaus import roles
    from danaus.themes import styles

    _project, layers = practice_layers()
    water = layers["water_points"]
    roles.colour_points_by(water, "status")
    survey = next(t for t in pkg.bundled_themes() if t.id == "survey")
    result = styles.apply_theme(survey, layers.values())
    assert result[layers["rukato_wards"].id()] == "qml"
    assert result[layers["roads"].id()] == "qml"
    assert result[layers["OpenStreetMap"].id()] == "background"
    assert layers["OpenStreetMap"].opacity() == pytest.approx(0.35)
    assert layers["rukato_wards"].customProperty("danaus/theme") == "survey@1.0.0"
    renderer = water.renderer()
    assert renderer.classAttribute() == "status"
    colours = {c.value(): c.symbol().color().name().upper() for c in renderer.categories()}
    assert colours == {"working": "#379460", "needs_repair": "#AC7200", "broken": "#B72D2C"}
    lines = layers["roads"].renderer().symbol().symbolLayer(0)
    assert lines.useCustomDashPattern()


def test_original_style_is_kept_and_can_be_restored(qgis_app):
    from danaus.themes import styles

    _project, layers = practice_layers()
    wards = layers["rukato_wards"]
    before = wards.renderer().symbol().color().name()
    themes = pkg.bundled_themes()
    styles.apply_theme(themes[1], [wards])
    styles.apply_theme(themes[2], [wards])
    assert styles.restore_original(wards)
    assert wards.renderer().symbol().color().name() == before
    assert wards.customProperty("danaus/theme") is None


def test_role_on_the_wrong_geometry_uses_the_web_style(qgis_app):
    from qgis.core import QgsVectorLayer

    from danaus import roles
    from danaus.themes import styles

    layer = QgsVectorLayer("Point?crs=EPSG:4326", "pins", "memory")
    roles.set_role(layer, roles.ZONE)  # a Zone shown as points
    theme = pkg.bundled_themes()[0]
    assert styles.apply_theme(theme, [layer])[layer.id()] == "web"
    assert layer.renderer().symbol().color().name().upper() == "#A7C77F"


def test_layers_without_a_role_are_left_alone(qgis_app):
    from qgis.core import QgsVectorLayer

    from danaus.themes import styles

    table = QgsVectorLayer("None", "table", "memory")
    layer = QgsVectorLayer("Point?crs=EPSG:4326", "pins", "memory")
    result = styles.apply_theme(pkg.bundled_themes()[0], [table, layer])
    assert set(result.values()) == {"skipped"}
    assert layer.customProperty("danaus/theme") is None
