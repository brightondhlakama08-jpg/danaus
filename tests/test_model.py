# SPDX-License-Identifier: GPL-2.0-or-later
import json

import pytest

from danaus.core import storage
from danaus.core.model import (
    DRAFT_ACCEPTED,
    DRAFT_REJECTED,
    EMOTION_FACTS,
    EMOTION_FULL,
    LAYOUT_SIDE,
    SCHEMA_VERSION,
    AudioTrack,
    Chapter,
    Draft,
    Driver,
    DriverResult,
    Mood,
    Story,
    TimeSetting,
    accept_draft,
    reject_draft,
)


def test_round_trip_is_lossless(sample_story):
    again = storage.loads(storage.dumps(sample_story))
    assert again == sample_story
    assert again.chapters[0].view.bounds() == [30.9, -17.9, 31.1, -17.7]


def test_unknown_keys_are_ignored():
    data = Story().to_dict()
    data["future_field"] = 1
    data["chapters"] = [{"title": "A", "mystery": True, "layout": "nonsense"}]
    story = Story.from_dict(data)
    assert story.chapters[0].title == "A"
    assert story.chapters[0].layout == LAYOUT_SIDE


def test_newer_schema_is_refused():
    data = Story().to_dict()
    data["schema_version"] = SCHEMA_VERSION + 1
    with pytest.raises(ValueError, match="newer version"):
        Story.from_dict(data)


def test_version_1_story_migrates():
    data = {"schema_version": 1, "template": "esia", "intro": {"title": "Old"}}
    story = Story.from_dict(data)
    assert story.schema_version == SCHEMA_VERSION
    assert story.intro.title == "Old"
    assert story.emotion_mode == EMOTION_FACTS
    other = Story.from_dict({"schema_version": 1, "template": "groundwater"})
    assert other.emotion_mode == EMOTION_FULL


def test_mood_and_audio_survive_round_trip(sample_story):
    chapter = sample_story.chapters[0]
    chapter.mood = Mood(
        name="tension",
        valence=-0.4,
        arousal=0.7,
        locked=True,
        drivers=[DriverResult(label="Flood risk", value=3.2, unit="class", basis="story")],
    )
    chapter.audio = [AudioTrack(kind="narration", path="a.mp3", captions="WEBVTT")]
    chapter.time = TimeSetting(mode="date", start="2020-01-01", scenario=True)
    sample_story.drivers = [Driver(metric="density", effect="tense", range_max=100.0)]
    again = storage.loads(storage.dumps(sample_story))
    assert again == sample_story
    assert again.chapters[0].mood.drivers[0].value == 3.2


def test_bad_json_message_is_readable():
    with pytest.raises(ValueError, match="not valid story JSON"):
        storage.loads("{nope")
    with pytest.raises(ValueError, match="expected an object"):
        storage.loads("[]")


def test_move_and_duplicate(sample_story):
    first, second = sample_story.chapters
    sample_story.move_chapter(0, 1)
    assert sample_story.chapters == [second, first]
    twin = first.duplicate()
    assert twin.id != first.id and twin.title == first.title and twin.drafts == []
    twin.view.layers.append("x")
    assert "x" not in first.view.layers  # deep copy


def test_drafts_only_reach_fields_when_accepted(sample_story):
    chapter = sample_story.chapters[1]
    draft = chapter.drafts[0]
    assert chapter.body_html == ""
    assert sample_story.pending_drafts() == [draft]
    accept_draft(chapter, draft, "<p>Edited by me</p>")
    assert chapter.body_html == "<p>Edited by me</p>"
    assert draft.status == DRAFT_ACCEPTED
    assert sample_story.pending_drafts() == []

    other = Chapter()
    d = Draft(target="image.alt", text="A borehole rig")
    other.drafts.append(d)
    reject_draft(d)
    assert d.status == DRAFT_REJECTED and other.image.alt == ""
    accept_draft(other, d)
    assert other.image.alt == "A borehole rig"


def test_problems_lists_missing_alt_text(sample_story):
    sample_story.chapters[0].image.alt = ""
    problems = sample_story.problems()
    assert "Study area: the image needs alt text." in problems
    assert "Results: capture a map view." in problems


def test_json_is_utf8_readable(sample_story):
    sample_story.intro.title = "Nyaya yeMvura"
    assert "Nyaya yeMvura" in storage.dumps(sample_story)
    assert json.loads(storage.dumps(sample_story))["intro"]["title"] == "Nyaya yeMvura"
