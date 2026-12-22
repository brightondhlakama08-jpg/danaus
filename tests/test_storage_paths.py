# SPDX-License-Identifier: GPL-2.0-or-later
"""A project folder can be moved or shared, and its photos and sounds still open."""

import json
import shutil
from pathlib import Path

import pytest
from qgis.core import QgsProject

from danaus.constants import STORAGE_SCOPE
from danaus.core.model import AudioTrack, Chapter, Image, Story
from danaus.ui.controller import StoryController


@pytest.fixture
def project(qgis_app):
    project = QgsProject.instance()
    project.clear()
    yield project
    project.clear()


def make(folder: Path, outside: Path) -> Story:
    (folder / "photos").mkdir(parents=True)
    for path in (folder / "photos/a.jpg", folder / "voice.wav", outside):
        path.write_bytes(b"x")
    chapter = Chapter(title="One", image=Image(path=str(folder / "photos/a.jpg"), alt="A"))
    chapter.audio = [AudioTrack(kind="narration", path=str(folder / "voice.wav"))]
    story = Story(chapters=[chapter])
    story.intro.cover = Image(path=str(outside), alt="B")
    return story


def stored(project) -> dict:
    return json.loads(project.readEntry(STORAGE_SCOPE, "story", "")[0])


def test_a_moved_folder_keeps_its_photos(project, tmp_path):
    controller = StoryController(project)
    controller.replace(make(tmp_path / "one", tmp_path / "elsewhere.jpg"))
    assert project.write(str(tmp_path / "one" / "p.qgz"))
    data = stored(project)
    assert data["chapters"][0]["image"]["path"] == "./photos/a.jpg"
    assert data["chapters"][0]["audio"][0]["path"] == "./voice.wav"
    assert data["intro"]["cover"]["path"] == str(tmp_path / "elsewhere.jpg")

    shutil.move(tmp_path / "one", tmp_path / "two")
    assert project.read(str(tmp_path / "two" / "p.qgz"))
    chapter = controller.story.chapters[0]
    assert Path(chapter.image.path) == tmp_path / "two/photos/a.jpg"
    assert Path(chapter.audio[0].path).is_file()
    controller.disconnect_project()


def test_save_as_somewhere_else_still_finds_them(project, tmp_path):
    controller = StoryController(project)
    controller.replace(make(tmp_path / "one", tmp_path / "elsewhere.jpg"))
    assert project.write(str(tmp_path / "one" / "p.qgz"))
    (tmp_path / "other").mkdir()
    assert project.write(str(tmp_path / "other" / "p.qgz"))
    assert project.read(str(tmp_path / "other" / "p.qgz"))
    assert Path(controller.story.chapters[0].image.path) == tmp_path / "one/photos/a.jpg"
    assert Path(controller.story.chapters[0].image.path).is_file()
    controller.disconnect_project()


def test_opening_another_project_does_not_carry_the_story_over(project, tmp_path):
    (tmp_path / "empty").mkdir()
    assert project.write(str(tmp_path / "empty" / "e.qgz"))
    controller = StoryController(project)
    controller.replace(make(tmp_path / "one", tmp_path / "elsewhere.jpg"))
    assert project.write(str(tmp_path / "one" / "p.qgz"))
    assert project.read(str(tmp_path / "empty" / "e.qgz"))
    assert not controller.story.chapters
    assert project.readEntry(STORAGE_SCOPE, "story", "")[0] == ""
    controller.disconnect_project()
