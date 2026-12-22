# SPDX-License-Identifier: GPL-2.0-or-later
"""Prompt library, chapter proposals and the Make my story flow."""

import json
import re
import time
from pathlib import Path

import pytest
from qgis.core import (
    QgsApplication,
    QgsBookmark,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsRectangle,
    QgsReferencedRectangle,
    QgsVectorLayer,
)

from danaus.ai import library
from danaus.core import secrets
from danaus.core.model import Story
from danaus.core.templates import new_story
from danaus.flow import make_story, propose

from .test_ai import GOOD, KEY, Handler, reply_json, server  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
LIB = library.load()
EMOJI = re.compile(
    "[\U0001f300-\U0001faff☀-➿\U0001f000-\U0001f2ff]"
)


def wait_for(condition, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        QgsApplication.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return False


# Library ----------------------------------------------------------------------


def test_library_has_sixty_valid_prompts():
    prompts = LIB["prompts"]
    assert len(prompts) == 60
    assert len({p["id"] for p in prompts}) == 60
    assert set(LIB["families"]) == {"moods", "human_lens", "time_travel", "professional", "senses"}
    for p in prompts:
        for key in ("id", "family", "title", "description", "icon", "instruction", "safety"):
            assert isinstance(p[key], str) and p[key], (p["id"], key)
        assert p["family"] in LIB["families"]
        assert set(p["changes"]) <= {"tone", "structure", "chapters", "sound"} and p["changes"]


def test_library_has_every_prompt_the_brief_names():
    titles = {p["title"].lower() for p in LIB["prompts"]}
    for name in (
        "hope", "grief", "wonder", "tension", "calm", "triumph", "a child walking to school",
        "a farmer of 60 years", "a mother fetching water at dawn", "a city planner", "a visitor",
        "50 years ago and now", "2050 if nothing changes", "one day, hour by hour",
        "what is missing from the map", "the story told backwards", "investor brief",
        "grant summary with data", "community meeting speech",
        "esia summary in plain language", "social media caption", "school lesson",
        "the sound of this place at 4am and 4pm", "what the satellite cannot see",
        "the common belief, then the evidence",
    ):
        assert name in titles, name


def test_library_has_no_emoji_and_every_icon_exists():
    text = json.dumps(LIB, ensure_ascii=False)
    assert not EMOJI.search(text)
    for p in LIB["prompts"]:
        assert (ROOT / "danaus" / "icons" / "lucide" / f"{p['icon']}.svg").exists(), p["icon"]
    assert (ROOT / "danaus" / "icons" / "lucide" / "LICENSE").exists()


def test_prompts_that_imagine_people_or_futures_carry_their_safety_rule():
    for p in LIB["prompts"]:
        if p["family"] == "human_lens":
            assert "illustrative character" in p["safety"]
        if p["family"] == "time_travel":
            assert "scenario, not a prediction" in p["safety"]
    assert "illustrative" in library.instruction(library.by_id(LIB, "farmer_60_years"))


def test_no_prompt_promises_funding_or_names_a_target():
    for p in LIB["prompts"]:
        low = p["instruction"].lower()
        assert "guarantee" not in low and "will be funded" not in low


def test_chips_come_from_the_file_and_hide_moods_in_facts_mode():
    assert [p["id"] for p in library.chips(LIB)] == [
        "hope", "grief", "wonder", "tension", "calm", "child_walking_to_school",
    ]
    facts = library.chips(LIB, True)
    assert [p["id"] for p in facts] == [
        "community_meeting_speech", "esia_plain_language", "school_lesson",
    ]
    assert not any(p["family"] in ("moods", "human_lens") for p in facts)


# Proposals --------------------------------------------------------------------


def points(project, name, *xy):
    """Not at 0, 0 when the extent matters: QGIS 3.28 takes that point for no place at all."""
    layer = QgsVectorLayer("Point?crs=EPSG:4326", name, "memory")
    features = []
    for x, y in xy:
        feature = QgsFeature()
        feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
        features.append(feature)
    layer.dataProvider().addFeatures(features)
    layer.updateExtents()
    project.addMapLayer(layer)
    return layer


def add_bookmark(project, name, rect):
    bookmark = QgsBookmark()
    bookmark.setName(name)
    bookmark.setExtent(
        QgsReferencedRectangle(rect, QgsCoordinateReferenceSystem("EPSG:4326"))
    )
    project.bookmarkManager().addBookmark(bookmark)


def test_bookmarks_come_first(project):
    layer = points(project, "Boreholes", (0, 0), (1, 1))
    layer.select([f.id() for f in layer.getFeatures()])
    add_bookmark(project, "Monavale", QgsRectangle(30, -18, 31, -17))
    chapters, source = propose.propose(project, [layer.id()])
    assert source == "bookmarks"
    assert [c.title for c in chapters] == ["Monavale"]
    assert chapters[0].view.is_set and chapters[0].view.layers == [layer.id()]
    project.bookmarkManager().clear()


def test_selected_features_then_split(project):
    layer = points(project, "Boreholes", (1, 1), (11, 11))
    first = next(layer.getFeatures()).id()
    layer.select([first])
    chapters, source = propose.propose(project, [layer.id()])
    assert source == "selected features" and len(chapters) == 1
    assert chapters[0].view.xmin < 1 < chapters[0].view.xmax

    layer.removeSelection()
    chapters, source = propose.propose(project, [layer.id()])
    assert source == "a split of the map"
    assert chapters[0].title == "Overview"
    assert len(chapters) == 3  # the overview plus the two corners that hold data


def test_empty_layer_proposes_nothing(project):
    layer = QgsVectorLayer("Point?crs=EPSG:4326", "Empty", "memory")
    project.addMapLayer(layer)
    assert propose.propose(project, [layer.id()])[0] == []


def test_driver_suggestions_read_layer_names(project):
    risk = points(project, "Flood incidents", (0, 0))
    plain = points(project, "Boreholes", (0, 0))
    drivers = propose.suggest_drivers(project, [risk.id(), plain.id()])
    assert [(d.label, d.metric, d.effect) for d in drivers] == [
        ("Flood incidents", "density", "tense")
    ]


# Pipeline ---------------------------------------------------------------------


def make_steps(log, fail_at=None, optional=()):
    def step(name):
        def run(done, fail):
            log.append(name)
            if name == fail_at:
                fail(f"{name} failed")
            else:
                done()

        return run

    return [make_story.Step(n, step(n), n in optional) for n in ("a", "b", "c")]


def test_pipeline_runs_in_order_and_reports_progress():
    log, seen, ended = [], [], []
    pipe = make_story.Pipeline(
        make_steps(log), on_step=lambda n, d, t: seen.append((n, d, t)), on_finish=ended.append
    )
    pipe.start()
    assert log == ["a", "b", "c"] and ended == [True]
    assert seen == [("a", 0, 3), ("b", 1, 3), ("c", 2, 3)]


def test_failure_of_a_required_step_stops_and_keeps_earlier_work():
    log, ended = [], []
    make_story.Pipeline(make_steps(log, fail_at="b"), on_finish=ended.append).start()
    assert log == ["a", "b"] and ended == [False]


def test_optional_step_failure_carries_on():
    log, ended, notes = [], [], []
    make_story.Pipeline(
        make_steps(log, fail_at="b", optional=("b",)),
        on_note=notes.append,
        on_finish=ended.append,
    ).start()
    assert log == ["a", "b", "c"] and ended == [True] and notes == ["b failed"]


def test_cancel_stops_before_the_next_step():
    log, ended = [], []
    pipe = make_story.Pipeline([], on_finish=ended.append)

    def first(done, fail):
        log.append("a")
        pipe.cancel()
        done()

    pipe.steps = [make_story.Step("a", first), make_story.Step("b", lambda d, f: log.append("b"))]
    pipe.start()
    assert log == ["a"] and ended == [False]


def test_a_step_that_raises_does_not_crash_the_flow():
    ended, notes = [], []

    def broken(done, fail):
        raise RuntimeError("boom")

    make_story.Pipeline(
        [make_story.Step("a", broken)], on_note=notes.append, on_finish=ended.append
    ).start()
    assert ended == [False] and notes == ["boom"]


def test_suggestions_are_short_and_useful(sample_story):
    assert make_story.suggestions(Story()) == [
        "Add mood drivers to work out how each chapter should feel."
    ]
    items = make_story.suggestions(sample_story)
    assert "1 AI drafts are waiting for your review." in items and len(items) <= 4


# End to end through the plugin -------------------------------------------------


@pytest.fixture
def plugin(qgis_iface, project, settings, qgis_canvas):
    import danaus

    settings.show_welcome = False
    item = danaus.classFactory(qgis_iface)
    item.initGui()
    item.action.setChecked(True)
    item.iface.mapCanvas = lambda: qgis_canvas
    yield item
    item.unload()


def accept_first_dialog(monkeypatch, layer_id, drivers=True):
    from danaus.ui import make_story_dialog

    class Fake:
        def __init__(self, *a):
            pass

        def exec(self):
            return 1

        def chosen_layers(self):
            return [layer_id]

        def chosen_drivers(self):
            from danaus.core.model import Driver

            driver = Driver(metric="events", layer_id=layer_id, label="Incidents")
            return [driver] if drivers else []

    monkeypatch.setattr(make_story_dialog, "MakeStoryDialog", Fake)


def test_one_click_gives_chapters_moods_and_drafts(
    plugin, project, settings, auth_manager, server, monkeypatch  # noqa: F811
):
    layer = points(project, "Incidents", (0, 0), (0.1, 0.1), (0.2, 0.05), (10, 10))
    accept_first_dialog(monkeypatch, layer.id())
    settings.anthropic_url = server
    secrets.store(secrets.ANTHROPIC, KEY, settings)
    story = plugin.controller.story
    story.ai_agreed = True  # the author has already seen what is sent
    story.ai_privacy = {"attribute_values": True, "statistics": True, "notes": True}

    plugin.make_my_story()
    assert not plugin.dock.make_button.isEnabled()  # QGIS stays live while it works
    assert wait_for(lambda: bool(plugin.controller.story.chapters))
    ids = [c.id for c in plugin.controller.story.chapters]
    Handler.status = 200
    Handler.payload = reply_json(
        {"story_title": "T", "intro": "I",
         "chapters": [dict(GOOD["chapters"][0], id=ids[0])]}
    )
    assert wait_for(lambda: plugin.pipeline is None)
    story = plugin.controller.story
    assert story.chapters and story.drivers
    assert "ready to review" in plugin.dock.progress_label.text()
    assert any(c.mood.drivers for c in story.chapters)
    assert any(c.mood.name for c in story.chapters)
    assert story.pending_drafts()  # drafts, not accepted text
    assert story.chapters[0].body_html == ""
    assert plugin.dock.make_button.isEnabled()
    assert plugin.dock.suggestions.count() >= 1
    assert not plugin.dock.review_button.isHidden()
    secrets.remove(secrets.ANTHROPIC, settings)


def test_offline_keeps_chapters_and_moods(
    plugin, project, settings, auth_manager, monkeypatch
):
    layer = points(project, "Incidents", (1, 1), (11, 11))
    accept_first_dialog(monkeypatch, layer.id())
    settings.anthropic_url = "http://127.0.0.1:9"
    secrets.store(secrets.ANTHROPIC, KEY, settings)
    story = plugin.controller.story
    story.ai_agreed = True
    plugin.make_my_story()
    assert wait_for(lambda: plugin.pipeline is None)
    story = plugin.controller.story
    assert story.chapters and any(c.mood.drivers for c in story.chapters)
    assert not story.pending_drafts()
    assert "no AI draft was written" in plugin.dock.progress_label.text()
    secrets.remove(secrets.ANTHROPIC, settings)


def test_cancel_keeps_earlier_steps(plugin, project, settings, monkeypatch):
    layer = points(project, "Incidents", (1, 1), (11, 11))
    accept_first_dialog(monkeypatch, layer.id())
    plugin.controller.story.ai_agreed = True

    original = plugin.update_moods

    def cancel_during_moods(done, fail):
        plugin._cancel_flow()
        original(done, fail)

    monkeypatch.setattr(plugin, "update_moods", cancel_during_moods)
    plugin.make_my_story()
    assert wait_for(lambda: plugin.pipeline is None)
    assert plugin.controller.story.chapters
    assert "Stopped" in plugin.dock.progress_label.text()


def test_chip_replaces_pending_drafts_and_leaves_accepted_text(
    plugin, project, settings, auth_manager, server  # noqa: F811
):
    settings.anthropic_url = server
    secrets.store(secrets.ANTHROPIC, KEY, settings)
    story = new_story("groundwater")
    story.ai_agreed = True
    story.chapters[0].body_html = "<p>Mine</p>"
    plugin.controller.replace(story)
    chapter_id = story.chapters[0].id
    Handler.status = 200
    Handler.payload = reply_json(
        {"story_title": "", "intro": "",
         "chapters": [{"id": chapter_id, "title": "", "body": "<p>Hopeful</p>", "caption": "",
                       "alt_text": ""}]}
    )
    plugin.regenerate("hope")
    assert wait_for(lambda: plugin.pipeline is None)
    chapter = plugin.controller.story.chapter(chapter_id)
    assert chapter.body_html == "<p>Mine</p>"
    assert [d.text for d in chapter.drafts] == ["<p>Hopeful</p>"]
    sent = json.loads(Handler.seen["body"])["messages"][0]["content"]
    assert "quiet hope" in sent and "Keep every number" in sent
    secrets.remove(secrets.ANTHROPIC, settings)


def test_facts_mode_story_shows_no_mood_chips(plugin):
    assert any(c.text() == "Hope" for c in plugin.dock.chips)
    plugin.controller.replace(new_story("esia"))
    titles = [c.text() for c in plugin.dock.chips]
    assert "Hope" not in titles and "A child walking to school" not in titles
    assert "ESIA summary in plain language" in titles


def test_make_story_dialog_preselects_visible_layers(qgis_parent, project):
    from qgis.PyQt.QtCore import Qt

    from danaus.ui.make_story_dialog import MakeStoryDialog

    a = points(project, "Flood incidents", (0, 0))
    b = points(project, "Roads", (0, 0))
    dialog = MakeStoryDialog(qgis_parent, project, [a.id()])
    assert dialog.chosen_layers() == [a.id()]
    assert dialog.drivers.count() == 1
    dialog.drivers.item(0).setCheckState(Qt.CheckState.Unchecked)
    assert dialog.chosen_drivers() == []
    assert b.id() not in dialog.chosen_layers()


def test_a_task_started_as_another_ends_always_runs(qgis_app):
    """QGIS can leave such a task queued for good, about once in fifty times."""
    from danaus.account import api
    from danaus.account.task import ApiTask
    from danaus.core import tasks

    client = api.Api("https://afina.example", lambda *a: (200, {}, b"{}"))
    runs, current = [], []

    def step(_reply=None):
        runs.append(1)
        if len(runs) <= 300:
            task = ApiTask(client, api.me())
            task.succeeded.connect(step)
            current[:] = [task]
            tasks.start(task)

    step()
    assert wait_for(lambda: len(runs) > 300, 15), f"stuck after {len(runs)}"


def test_a_task_cancelled_before_it_starts_says_so(qgis_app):
    from danaus.account import api
    from danaus.account.task import ApiTask
    from danaus.core import tasks

    asked, failed = [], []
    client = api.Api("https://afina.example", lambda *a: asked.append(a) or (200, {}, b"{}"))
    task = ApiTask(client, api.me())
    task.failed.connect(failed.append)
    tasks.start(task)
    task.cancel()
    assert wait_for(lambda: failed) and not asked
