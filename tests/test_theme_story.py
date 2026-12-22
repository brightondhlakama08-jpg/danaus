# SPDX-License-Identifier: GPL-2.0-or-later
"""A story's theme: saved fields, old Looks, overrides, CSS for the player and export."""

import copy
import re
from pathlib import Path

import pytest

from danaus.core import story_format
from danaus.core.migrate import migrate
from danaus.core.model import EMOTION_FACTS, SCHEMA_VERSION, Story
from danaus.export.assets import Assets
from danaus.themes import resolve
from danaus.themes.colour import contrast
from danaus.themes.library import ThemeLibrary
from danaus.themes.package import ThemeError, bundled_themes

from .test_export import (  # noqa: F401 (story and wells are fixtures)
    check_schema,
    export,
    story,
    story_json,
    wells,
)


def theme(theme_id="afina-classic"):
    return next(t for t in bundled_themes() if t.id == theme_id)


# Saved stories -----------------------------------------------------------------------------

@pytest.mark.parametrize(("look", "theme_id", "dark"), [
    ("afina", "afina-classic", None), ("dusk", "afina-classic", True),
    ("paper", "afina-classic", None), ("survey", "survey", None),
])
def test_old_looks_become_themes(look, theme_id, dark):
    data = migrate({"schema_version": 2, "theme": look}, SCHEMA_VERSION)
    assert "theme" not in data
    assert data["theme_id"] == theme_id
    assert data["theme_overrides"].get("tokens", {}).get("dark") == dark


def test_paper_keeps_its_high_contrast_colours():
    data = migrate({"schema_version": 2, "theme": "paper"}, SCHEMA_VERSION)
    resolved = resolve.resolve(theme(), data["theme_overrides"])
    assert resolved["tokens"]["colors"]["ink"] == "#000000"
    colors = resolved["tokens"]["colors"]
    assert contrast(colors["ink"], colors["background"]) == 21


def test_theme_fields_round_trip():
    saved = Story(theme_id="story-arc", theme_version="1.0.0",
                  theme_overrides={"layout": "timeline"})
    again = Story.from_dict(saved.to_dict())
    assert (again.theme_id, again.theme_version, again.theme_overrides) == (
        "story-arc", "1.0.0", {"layout": "timeline"})


def test_old_default_setting_still_works():
    assert resolve.from_setting("dusk")[0] == "afina-classic"
    assert resolve.from_setting("dusk")[1]["tokens"]["dark"] is True
    assert resolve.from_setting("survey") == ("survey", {})
    assert resolve.from_setting("") == ("afina-classic", {})


# Overrides ---------------------------------------------------------------------------------

def test_overrides_merge_and_unknown_keys_are_dropped():
    resolved = resolve.resolve(theme(), {
        "layout": "timeline",
        "tokens": {"colors": {"accent": "#123456"}, "fonts": {"heading": "Comic Sans"}},
        "map": {"basemap": {"type": "none"}},
        "motion": {"fly_to_ms": 500, "respect_reduced_motion": False},
    })
    assert resolved["layout"] == "timeline"
    assert resolved["tokens"]["colors"]["accent"] == "#123456"
    assert resolved["tokens"]["colors"]["ink"] == theme().colors["ink"]  # others kept
    assert resolved["tokens"]["fonts"] == theme().data["tokens"]["fonts"]
    assert resolved["map"] == theme().data["map"]
    assert resolved["motion"]["fly_to_ms"] == 500
    assert resolved["motion"]["respect_reduced_motion"] is True
    assert theme().data["layout"] == "sidebar"  # the package itself is never changed


@pytest.mark.parametrize("bad", [
    {"layout": "carousel"}, {"tokens": {"colors": {"accent": "red"}}},
    {"motion": {"fly_to_ms": 99999}},
])
def test_overrides_that_break_the_contract_are_refused(bad):
    with pytest.raises(ThemeError):
        resolve.resolve(theme(), bad)


def test_story_with_broken_overrides_still_exports_in_its_theme():
    saved = Story(theme_id="survey", theme_overrides={"layout": "carousel"})
    used, data, overrides = story_format.story_theme(saved)
    assert used.id == "survey" and data["layout"] == "report" and overrides == {}


def test_missing_theme_falls_back_to_classic_without_its_overrides():
    saved = Story(theme_id="fireside", theme_overrides={"layout": "timeline"})
    used, data, overrides = story_format.story_theme(saved, ThemeLibrary(folder="nowhere"))
    assert used.id == "afina-classic" and overrides == {} and data["layout"] == "sidebar"


# CSS ---------------------------------------------------------------------------------------

def test_link_colour_is_readable_even_when_the_accent_is_not():
    classic = theme()
    assert contrast(classic.colors["accent"], classic.colors["background"]) < 4.5
    link = resolve.readable(classic.colors["accent"], classic.colors["background"],
                            classic.colors["surface"])
    assert contrast(link, classic.colors["background"]) >= 4.5
    assert contrast(link, classic.colors["surface"]) >= 4.5
    assert f"--ng-link:{link}" in resolve.css(classic, classic.data)


@pytest.mark.parametrize("t", bundled_themes(), ids=lambda t: t.id)
def test_css_has_every_token_and_one_rule_per_mood(t):
    css = resolve.css(t, t.data)
    for token in ("--ng-bg", "--ng-ink", "--ng-muted", "--ng-link", "--ng-font",
                  "--ng-heading-font", "--ng-radius", "--ng-mood-accent"):
        assert token + ":" in css
    moods = re.findall(r'\[data-ng-mood="(\w+)"\]', css)
    assert sorted(moods) == sorted(t.data.get("moods", {}))
    rules = re.findall(
            r'\[data-ng-mood="(\w+)"\]\{--ng-mood-accent:(#[0-9A-F]{6});--ng-mood-tint:([^}]+)\}',
            css)
    assert len(rules) == len(t.data.get("moods", {}))
    for name, accent, tint in rules:
        for background in (t.colors["background"], t.colors["surface"]):
            assert contrast(accent, background) >= 4.5, name
        if tint.startswith("#"):
            assert contrast(accent, tint) >= 4.5, name


@pytest.mark.parametrize("t", bundled_themes(), ids=lambda t: t.id)
def test_buttons_are_readable(t):
    background, text = resolve.button_colours(t.colors["accent"], t.colors["ink"])
    assert contrast(background, text) >= 4.5
    css = resolve.css(t, t.data)
    assert f"--ng-button-bg:{background}" in css and f"--ng-button-ink:{text}" in css


def test_font_names_cannot_break_out_of_the_css():
    data = copy.deepcopy(theme().data)
    data["tokens"]["fonts"]["heading"] = {"family": 'X"}</style><script>alert(1)</script>',
                                          "licence": "system"}
    css = resolve.css(theme(), data)
    assert "<" not in css and "}{" not in css.split("--ng-heading-font:")[1].split(";")[0]


def test_dark_theme_sets_the_colour_scheme():
    data = resolve.resolve(theme(), resolve.LEGACY_LOOKS["dusk"])
    assert "color-scheme:dark" in resolve.css(theme(), data)


# The published story -----------------------------------------------------------------------

def test_document_carries_theme_role_and_mood_variant(story, project, wells):  # noqa: F811
    from danaus import roles

    roles.set_role(wells, roles.POINTS)
    story.theme_id, story.theme_overrides = "story-arc", {"layout": "timeline"}
    doc = story_format.to_v1(story, Assets(), project=project)
    doc["chapters"][0]["mapImage"] = {"asset": "x", "alt": "y"}
    check_schema(doc)
    assert doc["theme"]["id"] == "story-arc" and doc["theme"]["layout"] == "timeline"
    assert doc["theme"]["overrides"] == {"layout": "timeline"}
    assert doc["theme"]["moods"] == sorted(theme("story-arc").data["moods"])
    assert [c["mood"]["variant"] for c in doc["chapters"]] == ["unsettled", "hope"]


def test_facts_mode_has_no_mood_variant(story, project):  # noqa: F811
    story.emotion_mode = EMOTION_FACTS
    doc = story_format.to_v1(story, Assets(), project=project)
    assert {c["mood"]["variant"] for c in doc["chapters"]} == {""}


def test_exported_page_has_the_theme_css_and_layer_roles(story, project, wells, tmp_path):  # noqa: F811
    from danaus import roles

    roles.set_role(wells, roles.POINTS)
    story.theme_id = "have-your-say"
    result = export(story, tmp_path, project=project, map_mode="interactive")
    text = Path(result.path).read_text(encoding="utf-8")
    assert "--ng-bg:#F5F3EE" in text
    doc = story_json(text)
    assert doc["theme"]["comments"] is True
    assert {layer["role"] for layer in doc["layers"]} == {"Points"}
