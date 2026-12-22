# SPDX-License-Identifier: GPL-2.0-or-later
"""Checks before publishing, their fixes, and the PDF report."""

import copy
import re

import pytest
from qgis.core import QgsProject
from qgis.PyQt.QtGui import QFont

from danaus import roles
from danaus.core import story_format
from danaus.core.model import AudioTrack, Image
from danaus.export import report
from danaus.export.report import ReportJob
from danaus.themes import checks, colour
from danaus.themes.package import bundled_themes

from .test_export import story, view_for, wait_for, wells  # noqa: F401 (fixtures)
from .test_theme_picker import plugin  # noqa: F401 (fixture)

THEMES = bundled_themes()


# Colours -----------------------------------------------------------------------------------

def test_distances_match_the_reference_validator():
    # Values printed by the dataviz validator for the green and red AFINA Classic began with.
    clear, safe = colour.distances("#6E9A44", "#C9542F")
    assert safe == pytest.approx(3.8, abs=0.1)
    assert clear > 15
    assert colour.distances("#7A5A9E", "#0090C8")[0] == pytest.approx(16.3, abs=0.1)


@pytest.mark.parametrize("theme", THEMES, ids=lambda t: t.id)
def test_every_bundled_palette_is_colour_blind_safe(theme):
    assert colour.confusable(theme.palette) == []


@pytest.mark.parametrize("palette", [  # what the bundled themes had at first
    ["#6E9A44", "#E3B23C", "#C9542F", "#0090C8", "#7A5A9E"],
    ["#2E7D4F", "#9A6412", "#B5442B", "#1F6FB2", "#7A5A9E"],
    ["#3E8E4F", "#B7791F", "#C2502C", "#3C8DC4", "#8E5BA8"],
    ["#3E8E4F", "#A86F00", "#B8352A", "#2F6FA8", "#7A5A9E", "#5A636A"],
])
def test_a_palette_can_be_made_safe_and_keeps_its_order(palette):
    fixed = colour.safe_palette(palette)
    assert colour.confusable(fixed) == []
    assert len(fixed) == len(palette)
    for before, after in zip(palette, fixed):  # still recognisably the same colour
        assert colour.distances(before, after)[0] < 30


def test_a_safe_palette_is_left_alone():
    safe = colour.safe_palette(THEMES[0].palette)
    assert colour.safe_palette(safe) == safe


def test_colour_fix_handles_awkward_input():
    assert colour.safe_palette([]) == []
    assert colour.safe_palette(["#ff0000"]) == ["#FF0000"]
    # Four identical greys can't all be told apart by shade, but most of them can.
    greys = ["#808080"] * 4
    assert len(colour.confusable(greys)) == 6
    assert len(colour.confusable(colour.safe_palette(greys))) <= 1


@pytest.mark.parametrize("theme", THEMES, ids=lambda t: t.id)
def test_bundled_text_is_readable(theme):
    assert checks.faint_text(theme.data) == []


def test_faint_text_is_found_and_fixed_even_between_opposite_backgrounds():
    data = copy.deepcopy(THEMES[0].data)
    data["tokens"]["colors"].update(ink="#AAAAAA", muted="#CCCCCC")
    assert not checks.theme_checks(data)[0].ok
    assert checks.faint_text(checks.fix_contrast(data)) == []
    data["tokens"]["colors"].update(background="#FFFFFF", surface="#000000")
    assert checks.faint_text(checks.fix_contrast(data)) == []


# Stories -----------------------------------------------------------------------------------

def result(found, check_id):
    return next(c for c in found if c.id == check_id)


def test_story_with_nothing_wrong_passes(story, project):
    assert all(c.ok for c in checks.story_checks(story, project))


def test_green_and_red_classes_are_named_and_can_be_fixed(story, project, wells):
    wells.startEditing()
    names = iter(("working", "broken"))
    for feature in wells.getFeatures():
        wells.changeAttributeValue(feature.id(), wells.fields().indexOf("status"), next(names))
    wells.commitChanges()
    roles.colour_points_by(wells, "status", ("#6E9A44", "#C9542F"))
    found = result(checks.story_checks(story, project), checks.PALETTE)
    assert not found.ok and found.fixable
    text = found.sentence()
    assert "Wells" in text and "Broken" in text and "Working" in text
    assert checks.make_colours_safe(wells)
    assert result(checks.story_checks(story, project), checks.PALETTE).ok
    assert [name for name, _c in checks.class_colours(wells)] == ["Working", "Broken"]


def test_narration_needs_captions_and_the_script_supplies_them(story, project):
    story.chapters[0].audio = [AudioTrack(kind="narration", path="voice.mp3")]
    found = result(checks.story_checks(story, project), checks.CAPTIONS)
    assert not found.ok and not found.fixable  # no script to make them from
    story.chapters[0].narration_script = "Two wells serve this ward."
    assert result(checks.story_checks(story, project), checks.CAPTIONS).fixable
    checks.caption_from_scripts(story)
    assert story.chapters[0].audio[0].captions.startswith("WEBVTT")
    assert result(checks.story_checks(story, project), checks.CAPTIONS).ok


def test_fixes_go_through_undo(plugin, story, wells):
    roles.colour_points_by(wells, "status", ("#6E9A44", "#C9542F"))
    story.theme_overrides = {"tokens": {"colors": {"ink": "#BBBBBB"}}}
    plugin.controller.replace(story)
    before = checks.class_colours(wells)
    plugin.fix_check(checks.PALETTE)
    assert checks.class_colours(wells) != before
    plugin.undo.stack.undo()
    assert checks.class_colours(wells) == before
    plugin.fix_check(checks.CONTRAST)
    _t, data, _o = story_format.story_theme(plugin.controller.story)
    assert checks.faint_text(data) == []
    plugin.undo.stack.undo()
    assert plugin.controller.story.theme_overrides["tokens"]["colors"]["ink"] == "#BBBBBB"


def test_publish_dialog_shows_checks_and_never_blocks(story, qgis_parent, settings, wells):
    from danaus.ui.publish_dialog import PublishDialog

    roles.colour_points_by(wells, "status", ("#6E9A44", "#C9542F"))
    dialog = PublishDialog(story, qgis_parent, settings)
    assert dialog.save_button.isEnabled() and dialog.pdf_button.isEnabled()
    asked = []
    dialog.fixRequested.connect(asked.append)
    dialog.fix_buttons[checks.PALETTE].click()
    assert asked == [checks.PALETTE]
    checks.make_colours_safe(wells)
    dialog.set_story(story)
    assert dialog.fix_buttons == {}


# PDF report --------------------------------------------------------------------------------

def make_pdf(story, path):
    results, failures = [], []
    job = ReportJob(story, str(path))
    job.finished.connect(results.append)
    job.failed.connect(failures.append)
    job.start()
    assert wait_for(lambda: results or failures, 60)
    return job, results, failures


def page_count(path) -> int:
    return len(re.findall(rb"/Type\s*/Page\b", path.read_bytes()))


def test_report_has_a_page_per_chapter(story, tmp_path):
    story.closing.contact = "hello@example.org"
    job, results, failures = make_pdf(story, tmp_path / "report.pdf")
    assert not failures
    assert (tmp_path / "report.pdf").read_bytes().startswith(b"%PDF")
    assert page_count(tmp_path / "report.pdf") == 3  # two chapters and the closing page
    assert results[0].bytes > 1000
    assert not any("PENDING-DRAFT" in p.text or "PRIVATE-NOTE" in p.text or "alert" in p.text
                   for p in job.pages)


def test_long_text_continues_and_nothing_is_lost(story, tmp_path):
    each = [f"word{i}" for i in range(2500)]
    words = " ".join(each)  # QGIS is very slow to wrap this as one paragraph, so use 50
    story.chapters[0].body_html = "".join(
        f"<p>{' '.join(each[i:i + 50])}</p>" for i in range(0, 2500, 50))
    story.chapters[0].place_name = ""
    story.chapters[0].map_caption = ""
    job, _results, failures = make_pdf(story, tmp_path / "long.pdf")
    assert not failures
    pages = [p for p in job.pages if p.title.startswith(story.chapters[0].title)]
    assert len(pages) > 2
    assert page_count(tmp_path / "long.pdf") == len(job.pages)
    font = QFont("Arial")
    shown, rest = report.split_text(words, lambda t: report.text_height(t, font, 9, 80) < 90)
    assert (shown + " " + rest).split() == words.split() and shown and rest


def test_report_problems_and_cancel_leave_no_file(story, tmp_path):
    job = ReportJob(story, str(tmp_path / "a.pdf"))
    said = []
    job.failed.connect(said.append)
    job.start()
    job.cancel()
    assert wait_for(lambda: said)
    assert not (tmp_path / "a.pdf").exists()
    story.intro.title = ""
    _job, results, failures = make_pdf(story, tmp_path / "b.pdf")
    assert not results and "title" in failures[0]


def test_every_theme_makes_a_report(story, tmp_path):
    for theme in THEMES:
        story.theme_id = theme.id
        _job, _results, failures = make_pdf(story, tmp_path / f"{theme.id}.pdf")
        assert not failures


def test_photo_gets_its_own_page(story, tmp_path):
    from qgis.PyQt.QtGui import QImage

    photo = QImage(80, 60, QImage.Format.Format_RGB32)
    photo.fill(0x336699)
    photo.save(str(tmp_path / "p.png"))
    story.chapters[0].image = Image(path=str(tmp_path / "p.png"), alt="A well", caption="Well")
    pages = report.pages_for(story)
    assert [bool(p.picture) for p in pages] == [False, True, False]
    assert not make_pdf(story, tmp_path / "photo.pdf")[2]


def test_plain_text_keeps_lists_and_paragraphs():
    text = report.plain_text("<h2>A</h2><p>One\n two</p><ol><li>x</li><li>y</li></ol>")
    assert text == "A\n\nOne two\n\n1. x\n2. y"


def test_template_from_a_download_cannot_run_or_fetch(qgis_app):
    from qgis.core import (
        QgsLayoutItemLabel,
        QgsLayoutItemPicture,
        QgsLayoutObject,
        QgsPrintLayout,
        QgsProperty,
    )

    project = QgsProject()
    layout = QgsPrintLayout(project)
    label = QgsLayoutItemLabel(layout)
    label.setText("[% env('PATH') %][% @danaus_title %]")
    layout.addLayoutItem(label)
    picture = QgsLayoutItemPicture(layout)
    picture.setPicturePath("https://example.org/track.svg")
    kinds = getattr(QgsLayoutObject, "DataDefinedProperty", QgsLayoutObject)
    source = kinds.PictureSource
    picture.dataDefinedProperties().setProperty(source, QgsProperty.fromExpression("'x'"))
    layout.addLayoutItem(picture)
    report.make_safe(layout)
    assert label.text() == "[% @danaus_title %]"
    assert picture.picturePath() == ""
    assert not picture.dataDefinedProperties().hasActiveProperties()


def _classed(kind, *symbols):
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRendererCategory, QgsVectorLayer

    layer = QgsVectorLayer(f"{kind}?crs=EPSG:4326&field=k:string", "Classes", "memory")
    layer.setRenderer(QgsCategorizedSymbolRenderer("k", [
        QgsRendererCategory(str(n), symbol, f"Class {n}") for n, symbol in enumerate(symbols)]))
    return layer


def test_classes_told_apart_by_shape_or_width_are_not_a_problem(qgis_app):
    from qgis.core import QgsLineSymbol, QgsMarkerSymbol

    def dot(shape, colour_):
        return QgsMarkerSymbol.createSimple({"name": shape, "color": colour_, "size": "3"})

    def line(width):
        return QgsLineSymbol.createSimple({"color": "#3E98C7", "width": width})

    assert checks.confusing_classes(_classed("Point", dot("square", "#FFFFFF"),
                                             dot("triangle", "#FFFFFF"))) == []
    assert checks.confusing_classes(_classed("LineString", line("0.8"), line("0.4"))) == []
    assert checks.confusing_classes(_classed("LineString", line("0.8"), line("0.7")))
    same = _classed("Point", dot("circle", "#6E9A44"), dot("circle", "#C9542F"))
    assert checks.confusing_classes(same) == [("Class 0", "Class 1")]
    assert checks.make_colours_safe(same) and checks.confusing_classes(same) == []
