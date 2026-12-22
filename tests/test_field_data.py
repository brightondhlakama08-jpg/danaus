# SPDX-License-Identifier: GPL-2.0-or-later
"""Field data: reading surveys, the checks, safe fixes, saving, and photo consent."""

import csv
import hashlib
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pytest
from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer
from qgis.PyQt.QtGui import QImage
from qgis.PyQt.QtWidgets import QMessageBox

from danaus import roles
from danaus.core import geopackage, story_format
from danaus.core.model import Chapter, Image, Intro, MapView, Story
from danaus.export.assets import Assets
from danaus.export.exporter import ExportJob, ExportOptions
from danaus.export.report import ReportJob
from danaus.field import checks, consent, coords, survey
from danaus.field.checks import DUPLICATE, MISSING, OUTSIDE, SWAPPED, TEST

from .test_export import wait_for

ROOT = Path(__file__).resolve().parent
RUKATO = ROOT / "fixtures" / "rukato"
WATER = RUKATO / "data" / "water_points.csv"
PHOTOS = RUKATO / "media" / "photos"
REFUSED = "WP-404_child_carrying_water.jpg"
KIT = (ROOT.parent / "danaus-handoff" / "fixtures" / "Rukato_trainer_kit" / "Rukato_trainer_kit")


@pytest.fixture
def wards(project):
    layer = QgsVectorLayer(
        f"{RUKATO / 'data' / 'rukato_wards.gpkg'}|layername=rukato_wards", "rukato_wards", "ogr")
    assert layer.isValid()
    project.addMapLayer(layer)
    return layer


@dataclass
class Case:
    """A survey and what is wrong with it."""

    path: Path
    wrong: dict  # kind: row numbers
    forms: dict  # code: the location on its paper form
    codes: set  # what is left when it is clean
    test_code: str


def on_paper(lat, lon):
    """A place as the paper forms have it, such as S 18° 30.000 E 31° 15.000."""
    parts = []
    for value, plus, minus in ((lat, "N", "S"), (lon, "E", "W")):
        degrees, minutes = divmod(round(abs(value) * 60, 3), 60)
        parts.append(f"{plus if value >= 0 else minus} {int(degrees)}° {minutes:06.3f}")
    return " ".join(parts)


@pytest.fixture
def made_up(tmp_path, wards):
    """A small survey with one or two of each mistake, for copies without the trainer kit."""
    places = {f["ward_name"]: f.geometry().pointOnSurface().asPoint()
              for f in wards.getFeatures()}
    names = sorted(places)
    header = ["ward", "wp_id", "wp_name", "status", "photo", "consent_photo", "gps",
              "_gps_latitude", "_gps_longitude", "_gps_altitude", "_gps_precision", "_uuid"]

    def row(code, name, ward, lat, lon, photo="", answer=""):
        place = [lat, lon, "1400.0", "5.0"] if lat != "" else ["", "", "", ""]
        return [ward, code, name, "working", photo, answer, " ".join(map(str, place)).strip(),
                *place, f"id-{code}"]

    def at(n, shift=0.0):
        point = places[names[n]]
        return round(point.y() + shift, 6), round(point.x() + shift, 6)

    twice = row("A-2", "Hill well", names[1], *at(1))
    path = write(
        tmp_path / "made_up.csv", header,
        row("A-1", "Mill well", names[0], *at(0)), twice, twice,
        row("A-3", "Dam wall", names[2], "", ""),
        row("A-4", "Old spring", names[3], *reversed(at(3))),
        row("A-9", "Test point", names[0], -17.0, 30.0),
        row("A-5", "Farm well", names[0], *at(0, 0.001), REFUSED, "no"),
        row("A-6", "Road well", names[1], "", ""))
    return Case(Path(path), {MISSING: {4, 8}, SWAPPED: {5}, DUPLICATE: {3}, TEST: {6},
                             OUTSIDE: set()},
                {"A-3": on_paper(*at(2)), "A-6": on_paper(*at(1, 0.001))},
                {"A-1", "A-2", "A-3", "A-4", "A-5", "A-6"}, "A-9")


@pytest.fixture
def answer(tmp_path):
    """The trainers' clean layer, {code: feature}. It must never be in the repository."""
    kit = KIT / "rukato_answer.gpkg"
    if not kit.exists():
        pytest.skip("The trainer kit isn't in this copy of the project.")
    shutil.copy(kit, tmp_path / "answer.gpkg")  # opening a GeoPackage can write to it
    layer = QgsVectorLayer(f"{tmp_path / 'answer.gpkg'}|layername=water_points", "a", "ogr")
    return {f["wp_id"]: f for f in layer.getFeatures()}


def rukato(answer):
    """The mistakes in the Rukato survey, worked out from the trainers' answer, not written here."""
    wrong = {kind: set() for kind in checks.KINDS}
    forms, seen, test_code = {}, set(), ""
    with open(WATER, encoding="utf-8-sig", newline="") as f:
        for number, row in enumerate(csv.DictReader(f), 1):
            code = row["wp_id"]
            if code not in answer:
                wrong[TEST].add(number)
                test_code = code
                continue
            point = answer[code].geometry().asPoint()
            if code in seen:
                wrong[DUPLICATE].add(number)
            elif not row["_gps_latitude"]:
                wrong[MISSING].add(number)
                forms[code] = on_paper(point.y(), point.x())
            elif abs(float(row["_gps_latitude"]) - point.y()) > 1:
                wrong[SWAPPED].add(number)
            seen.add(code)
    assert all(wrong[kind] for kind in (MISSING, SWAPPED, DUPLICATE, TEST))
    return Case(WATER, wrong, forms, set(answer), test_code)


@pytest.fixture(params=["made up", "rukato"])
def case(request, wards):
    if request.param == "made up":
        return request.getfixturevalue("made_up")
    return rukato(request.getfixturevalue("answer"))


@pytest.fixture
def cleaner(case, wards):
    return checks.Cleaner(survey.read(str(case.path)), wards)


@pytest.fixture
def water(wards):
    return checks.Cleaner(survey.read(str(WATER)), wards)


def numbers(cleaner):
    return {f.kind: {cleaner.survey.rows[i].number for i in f.rows} for f in cleaner.findings()}


def position(cleaner, code):
    column = cleaner.survey.columns.index("wp_id")
    return next(i for i, r in enumerate(cleaner.survey.rows) if r.values[column] == code)


def fix_everything(cleaner, forms):
    for kind in checks.FIXABLE:
        cleaner.fix(kind)
    for code, form in forms.items():
        lat, lon = coords.split_pair(form)
        cleaner.set_location(position(cleaner, code), coords.parse(lat, coords.LATITUDE),
                             coords.parse(lon, coords.LONGITUDE))


def write(path, header, *rows, delimiter=","):
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f, delimiter=delimiter).writerows([header, *rows])
    return str(path)


# The Rukato survey ------------------------------------------------------------------------

def test_the_checks_find_every_planted_mistake(cleaner, case):
    assert numbers(cleaner) == case.wrong


def test_the_swap_is_found_without_a_boundary_too(case):
    cleaner = checks.Cleaner(survey.read(str(case.path)))
    assert numbers(cleaner)[SWAPPED] == case.wrong[SWAPPED]
    outside = next(f for f in cleaner.findings() if f.kind == OUTSIDE)
    assert not outside.checked


def test_after_fixing_the_points_sit_each_in_their_own_ward(cleaner, case, wards, tmp_path,
                                                            project):
    before = case.path.read_bytes()
    fix_everything(cleaner, case.forms)
    assert all(not rows for rows in numbers(cleaner).values())
    layer = geopackage.save(
        survey.to_layer(cleaner.survey, cleaner.clean_rows(), "water_points"), "water_points",
        str(tmp_path / "clean.gpkg"))
    assert layer.featureCount() == len(case.codes)
    areas = {f["ward_name"]: QgsGeometry(f.geometry()) for f in wards.getFeatures()}
    assert all(areas[f["ward"]].contains(f.geometry()) for f in layer.getFeatures())
    assert case.path.read_bytes() == before


def test_the_result_matches_the_trainers_answer(water, answer):
    fix_everything(water, rukato(answer).forms)
    column = water.survey.columns.index
    got = {r.values[column("wp_id")]: r for r in water.clean_rows()}
    assert got.keys() == answer.keys()
    for code, row in got.items():
        point = answer[code].geometry().asPoint()
        assert (row.lat, row.lon) == pytest.approx((point.y(), point.x()), abs=1e-5), code
        assert row.values[column("status")] == answer[code]["status"]
        assert row.values[column("ward")] == answer[code]["ward"]


def test_moving_a_row_keeps_its_own_columns_true(cleaner, case):
    cleaner.fix(SWAPPED)
    row = next(r for r in cleaner.survey.rows if r.number == min(case.wrong[SWAPPED]))
    values = dict(zip(cleaner.survey.columns, row.values))
    assert float(values["_gps_latitude"]) == pytest.approx(row.lat) and row.lat < 0
    assert values["gps"].split()[:2] == [f"{row.lat:.6f}", f"{row.lon:.6f}"]
    assert len(values["gps"].split()) == 4  # altitude and precision stay


def test_the_first_repeat_is_kept_and_everything_can_be_undone(cleaner, case):
    repeats = case.wrong[DUPLICATE]
    assert cleaner.fix(DUPLICATE) == len(repeats)
    column = cleaner.survey.columns.index("wp_id")
    kept = {r.number: r.values[column] for r in cleaner.clean_rows()}
    assert not repeats & kept.keys() and len(set(kept.values())) == len(kept)
    cleaner.fix(SWAPPED)
    cleaner.undo()
    cleaner.undo()
    assert not cleaner.can_undo
    assert numbers(cleaner) == case.wrong


def test_a_kept_test_row_is_then_checked_against_the_boundary(cleaner, case):
    cleaner.keep(position(cleaner, case.test_code))
    found = numbers(cleaner)
    assert found[TEST] == set() and found[OUTSIDE] == case.wrong[TEST]


# Reading ----------------------------------------------------------------------------------

def test_kobo_file_with_only_the_combined_column_and_semicolons(tmp_path):
    path = write(tmp_path / "a.csv", ["site/name", "site/gps", "_uuid"],
                 ["Well", "-18.75 31.90 1400 5", "a"], ["Dam", "", "b"], delimiter=";")
    data = survey.read(path)
    assert (data.rows[0].lat, data.rows[0].lon) == (-18.75, 31.90)
    assert data.rows[1].lat is None
    data.place(data.rows[1], -18.5, 31.5)
    assert data.rows[1].values[1] == "-18.500000 31.500000"


def test_odk_central_columns(tmp_path):
    path = write(
        tmp_path / "odk.csv",
        ["SubmissionDate", "site-name", "site-gps-Latitude", "site-gps-Longitude",
         "site-gps-Altitude", "site-gps-Accuracy", "meta-instanceID", "KEY"],
        ["2026-03-04T08:00:00Z", "Well", "-18.75", "31.90", "1400", "5", "uuid:1", "uuid:1"],
        ["2026-03-04T08:05:00Z", "Well", "-18.75", "31.90", "1400", "5", "uuid:1", "uuid:1"])
    cleaner = checks.Cleaner(survey.read(path))
    assert cleaner.survey.locations[0].name == "site-gps"
    assert cleaner.survey.rows[0].lon == 31.90
    assert numbers(cleaner)[DUPLICATE] == {2}


def test_two_location_questions_offer_a_choice(tmp_path):
    path = write(tmp_path / "two.csv",
                 ["_home_latitude", "_home_longitude", "_well_latitude", "_well_longitude"],
                 ["", "", "-18.1", "31.1"], ["-18.2", "31.2", "-18.3", "31.3"])
    data = survey.read(path)
    assert [p.name for p in data.locations] == ["well", "home"]  # the fullest first
    data.use_location(1)
    assert data.rows[0].lat is None and data.rows[1].lat == -18.2


def test_qfield_geopackage_in_another_projection(tmp_path, project):
    layer = QgsVectorLayer("Point?crs=EPSG:32736&field=uuid:string&field=name:string",
                           "visits", "memory")
    features = []
    for key, point in (("a", QgsPointXY(300000, 7925000)), ("b", None), ("b", None)):
        feature = QgsFeature(layer.fields())
        feature.setAttributes([key, "Test well" if key == "a" else "Spring"])
        if point:
            feature.setGeometry(QgsGeometry.fromPointXY(point))
        features.append(feature)
    layer.dataProvider().addFeatures(features)
    path = str(tmp_path / "qfield.gpkg")
    geopackage.save(layer, "visits", path)
    cleaner = checks.Cleaner(survey.read(path))
    assert "fid" not in cleaner.survey.columns
    assert cleaner.survey.rows[0].lat == pytest.approx(-18.75, abs=0.1)
    found = numbers(cleaner)
    assert found[TEST] == {1} and found[MISSING] == {2, 3} and found[DUPLICATE] == {3}


@pytest.mark.parametrize("name, content, words", [
    ("a.csv", "name,status\nWell,ok\n", "no location columns"),
    ("a.csv", "name,_gps_latitude,_gps_longitude\n", "no rows"),
    ("a.xlsx", "x", "Export the survey again as CSV"),
    ("a.gpkg", "x", "no layer of points"),
])
def test_unreadable_files_say_what_to_do(tmp_path, qgis_app, name, content, words):
    (tmp_path / name).write_text(content, encoding="utf-8")
    with pytest.raises(survey.SurveyError, match=words):
        survey.read(str(tmp_path / name))


def test_codes_keep_their_zeros_and_awkward_columns_survive(tmp_path, qgis_app):
    path = write(tmp_path / "a.csv", ["fid", "phone", "Name", "name", "_gps_latitude",
                                      "_gps_longitude", "people"],
                 ["x1", "0771234567", "A", "B", "-18.5", "31.5", "12"],
                 ["x1", "0777654321", "C", "D", "", "", ""])
    data = survey.read(path)
    layer = geopackage.save(survey.to_layer(data, data.rows, "a"), "a", str(tmp_path / "o.gpkg"))
    first, second = layer.getFeatures()
    assert first["phone"] == "0771234567" and first["fid"] == "x1" and first["people"] == 12
    assert first["name_2"] == "B"
    assert second.geometry().isEmpty()  # kept in the table, not put at 0, 0


def test_a_point_at_zero_zero_is_a_missing_location(tmp_path):
    path = write(tmp_path / "a.csv", ["_gps_latitude", "_gps_longitude"],
                 ["0", "0"], ["-18.5", "31.5"])
    assert numbers(checks.Cleaner(survey.read(path)))[MISSING] == {1}


@pytest.mark.parametrize("name, is_test", [
    ("TEST please ignore", True), ("test_2", True), ("Testing", True), ("my test", True),
    ("test1", True), ("Contest hall", False), ("Testament church", False), ("Greatest", False)])
def test_test_rows_are_whole_words(tmp_path, name, is_test):
    path = write(tmp_path / "a.csv", ["site_name", "username", "_gps_latitude",
                                      "_gps_longitude"], [name, "tester", "-18.5", "31.5"])
    assert bool(numbers(checks.Cleaner(survey.read(path)))[TEST]) is is_test


def test_saving_never_replaces_a_layer(tmp_path, water):
    path = str(tmp_path / "all.gpkg")
    for wanted in ("water_points", "water_points 2"):
        made = geopackage.save(
            survey.to_layer(water.survey, water.clean_rows(), "water_points"), "water_points",
            path)
        assert made.name() == wanted
    assert sorted(geopackage.layer_names(path)) == ["water_points", "water_points 2"]


# Coordinates ------------------------------------------------------------------------------

@pytest.mark.parametrize("text, axis, value", [
    ("S 18° 30.000", "latitude", -18.5), ("18° 30.000' S", "latitude", -18.5),
    ("-18.5", "latitude", -18.5), ("-18,5", "latitude", -18.5),
    ("18 30 00 S", "latitude", -18.5), ("South 18 30", "latitude", -18.5),
    ("-18 30.0", "latitude", -18.5), ("\u221218.5", "latitude", -18.5),
    ("E 32° 00.300", "longitude", 32.005), ("31.9", "longitude", 31.9),
    ("W 17° 30′ 36″", "longitude", -17.51)])
def test_coordinates_as_people_write_them(text, axis, value):
    assert coords.parse(text, axis) == pytest.approx(value, abs=1e-6)


@pytest.mark.parametrize("text, axis", [
    ("", "latitude"), ("E 31 30", "latitude"), ("S 18 60.5", "latitude"), ("95", "latitude"),
    ("18.5 30", "latitude"), ("S -18.5 S", "latitude"), ("near the school", "latitude"),
    ("1 2 3 4", "longitude"), ("18 -30", "latitude"), ("N -18", "latitude")])
def test_bad_coordinates_are_refused_with_a_sentence(text, axis):
    with pytest.raises(ValueError, match=r"\.$"):
        coords.parse(text, axis)


@pytest.mark.parametrize("text", [
    "S 18° 45.900 E 32° 00.300", "18° 45.900' S, 32° 00.300' E", "-18.765, 32.005"])
def test_a_whole_location_can_be_pasted(text):
    lat, lon = coords.split_pair(text)
    assert coords.parse(lat, "latitude") == pytest.approx(-18.765, abs=1e-5)
    assert coords.parse(lon, "longitude") == pytest.approx(32.005, abs=1e-5)


# The window -------------------------------------------------------------------------------

@pytest.fixture
def dialog(qgis_parent, wards, project):
    from danaus.ui.field_data_dialog import FieldDataDialog

    box = FieldDataDialog(qgis_parent, project)
    assert box.open(str(WATER))
    yield box
    box.saved = object()  # don't ask about unsaved fixes, and let go of the layer
    box.close()


def test_the_window_goes_from_paper_form_to_clean_layer(dialog, case, tmp_path, project,
                                                        monkeypatch):
    assert dialog.open(str(case.path))
    assert dialog.boundary.currentText() == "rukato_wards"
    assert dialog.cleaner.survey.rows[dialog.position()].number == min(
        case.wrong[MISSING])  # the first problem
    assert REFUSED in dialog.photos.text()
    for kind in checks.FIXABLE:
        dialog.fix_buttons[kind].click()
    column = dialog.cleaner.survey.columns.index("wp_id")
    dialog.show_buttons[MISSING].click()
    for _ in case.forms:  # each fix moves on to the next row with no location
        code = dialog.cleaner.survey.rows[dialog.position()].values[column]
        dialog.lat.setText(case.forms[code])
        dialog.lat.textEdited.emit(case.forms[code])
        assert "Inside the boundary" in dialog.converted.text()
        dialog.place_button.click()
    assert not dialog.show_buttons
    removed = len(case.wrong[DUPLICATE] | case.wrong[TEST])
    assert dialog.status.text().startswith(
        f"{len(case.codes)} rows ready to save. {removed} removed.")

    monkeypatch.setattr(QMessageBox, "warning", lambda *a: None)
    assert dialog.save_to(str(tmp_path / "rukato"))
    assert dialog.saved.featureCount() == len(case.codes)
    assert roles.role_of(dialog.saved) == roles.POINTS
    assert consent.for_project(project).blocks(str(PHOTOS / REFUSED))


def test_undo_in_the_window(dialog):
    dialog.fix_buttons[TEST].click()
    assert TEST not in dialog.fix_buttons
    dialog.undo_button.click()
    assert TEST in dialog.fix_buttons and not dialog.undo_button.isEnabled()


def test_the_original_survey_cannot_be_overwritten(dialog, tmp_path, monkeypatch):
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: said.append(a[2]))
    dialog.cleaner.survey.path = str(tmp_path / "survey.gpkg")
    assert not dialog.save_to(str(tmp_path / "survey.gpkg"))
    assert "original survey" in said[0]


def test_the_plugin_puts_the_clean_layer_on_the_map(qgis_iface, project, settings, water,
                                                    tmp_path):
    import danaus

    settings.show_welcome = False
    plugin = danaus.classFactory(qgis_iface)
    plugin.initGui()
    plugin.action.setChecked(True)
    try:
        layer = geopackage.save(
            survey.to_layer(water.survey, water.clean_rows(), "water_points"), "water_points",
            str(tmp_path / "c.gpkg"))
        roles.set_role(layer, roles.POINTS)
        plugin.add_clean_layer(layer)
        assert layer.id() in project.mapLayers()
        assert layer.renderer().classAttribute() == "status"
        texts = [a.text() for a in plugin.dock.more_menu.actions()]
        assert "Check field data…" in texts and "Partner reporting…" in texts
    finally:
        plugin.unload()


# Photo consent ----------------------------------------------------------------------------

@pytest.fixture
def refused(project):
    """The project after the survey was saved clean, with no survey layer left in it."""
    data = survey.read(str(WATER))
    no, blank = consent.refused_names(data.columns, [r.values for r in data.rows])
    assert no == [REFUSED] and blank == []
    consent.remember(no, data.path, project)
    return project


def story_with(path, cover=False):
    image = Image(path=str(path), alt="A photo")
    chapter = Chapter(title="Ward 4", view=MapView(31.8, -18.9, 32.1, -18.7, "EPSG:4326", 1e5))
    story = Story(intro=Intro(title="Water"), chapters=[chapter])
    if cover:
        story.intro.cover = image
    else:
        chapter.image = image
    return story


def copies(folder):
    """WP-404's photo as it is, renamed, and resized, recompressed and renamed."""
    renamed = folder / "nice picture.jpg"
    shutil.copy(PHOTOS / REFUSED, renamed)
    small = folder / "small.png"
    image = QImage(str(PHOTOS / REFUSED))
    assert image.scaledToWidth(image.width() // 2).save(str(small))
    again = folder / "again.jpg"
    assert image.save(str(again), "JPG", 40)
    return [PHOTOS / REFUSED, renamed, small, again]


def test_a_refused_photo_is_known_by_name_contents_and_look(refused, tmp_path):
    known = consent.for_project(refused)
    for path in copies(tmp_path):
        assert known.blocks(str(path)), path.name
    others = [p for p in PHOTOS.glob("*.jpg") if p.name != REFUSED]
    assert others and not any(known.blocks(str(p)) for p in others)


@pytest.mark.parametrize("cover", [False, True])
@pytest.mark.parametrize("ending", ["html", "zip", "pdf"])
def test_no_export_ever_contains_a_refused_photo(refused, tmp_path, cover, ending):
    for path in copies(tmp_path):
        target = tmp_path / f"out.{ending}"
        story = story_with(path, cover)
        job = (ReportJob(story, str(target), refused) if ending == "pdf" else
               ExportJob(story, ExportOptions(str(target), as_zip=ending == "zip"), refused))
        ends = []
        job.failed.connect(lambda text, out=ends: out.append(text))
        job.finished.connect(lambda _result, out=ends: out.append("published"))
        job.start()
        assert wait_for(lambda out=ends: out)
        assert "marked no for consent" in ends[0]
        assert not target.exists()


def test_the_exporter_refuses_even_if_the_first_check_is_skipped(refused):
    with pytest.raises(consent.PhotoRefusedError):
        story_format.to_v1(story_with(PHOTOS / REFUSED), Assets(), {}, refused)


def test_an_allowed_photo_is_published_and_the_refused_one_is_not_in_the_zip(refused, tmp_path):
    allowed = next(p for p in PHOTOS.glob("*.jpg") if p.name != REFUSED)
    target = tmp_path / "ok.zip"
    job = ExportJob(story_with(allowed), ExportOptions(str(target), as_zip=True), refused)
    done = []
    job.finished.connect(done.append)
    job.failed.connect(done.append)
    job.start()
    assert wait_for(lambda: done) and target.exists()
    bad = hashlib.sha1((PHOTOS / REFUSED).read_bytes()).hexdigest()
    with zipfile.ZipFile(target) as archive:
        assert bad not in {hashlib.sha1(archive.read(n)).hexdigest() for n in archive.namelist()}


def test_a_survey_layer_blocks_its_photos_without_the_checks_window(project, tmp_path):
    uri = f"{WATER.as_uri()}?delimiter=,&xField=_gps_longitude&yField=_gps_latitude&crs=EPSG:4326"
    layer = QgsVectorLayer(uri, "water", "delimitedtext")
    assert layer.isValid()
    project.addMapLayer(layer)
    known = consent.for_project(project)
    assert all(known.blocks(str(path)) for path in copies(tmp_path))


def test_refusals_are_saved_with_the_project(refused, tmp_path):
    path = str(tmp_path / "p.qgs")
    assert refused.write(path)
    other = QgsProject()
    assert other.read(path)
    assert consent.for_project(other).blocks(str(PHOTOS / REFUSED))


@pytest.mark.parametrize("columns, values, no", [
    (["photo", "consent_photo"], ["a.jpg", "No"], ["a.jpg"]),
    (["photo", "consent_photo"], ["a.jpg", "no_people"], []),
    (["photo", "consent_photo"], ["a.jpg", "yes"], []),
    (["photo", "consent"], ["DCIM/a.jpg", "no"], ["a.jpg"]),
    (["photo", "consent_photo", "consent_voice"], ["a.jpg", "yes", "no"], []),
    (["photo_URL", "consent_photo"], ["https://k.org/m/a.jpg?x=1", "no"], ["a.jpg"]),
])
def test_reading_consent(columns, values, no):
    assert consent.refused_names(columns, [values])[0] == no


def test_photos_with_no_answer_are_pointed_out():
    assert consent.refused_names(["photo", "consent_photo"], [["a.jpg", ""]]) == ([], ["a.jpg"])


def test_the_chapter_editor_and_publish_window_say_why(refused, qgis_parent, monkeypatch):
    from danaus.ui.chapter_editor import ChapterEditor
    from danaus.ui.publish_dialog import PublishDialog

    story = story_with(PHOTOS / REFUSED)
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: said.append(a[2]))
    editor = ChapterEditor(story.chapters[0], qgis_parent)
    assert not editor.picker.refused.isHidden()
    editor._save()
    assert "marked no for consent" in said[0] and editor.result() == 0
    publish = PublishDialog(story, qgis_parent, project=refused)
    assert "Choose another photo" in publish.problems.text()
    assert not publish.save_button.isEnabled() and not publish.pdf_button.isEnabled()


def test_the_trainer_kit_is_never_committed():
    assert "danaus-handoff" in (ROOT.parent / ".gitignore").read_text(encoding="utf-8")
