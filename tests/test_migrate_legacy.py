# SPDX-License-Identifier: GPL-2.0-or-later
"""Settings, projects and stories saved under the old name, Ngano, move to Danaus."""

import zipfile

from qgis.core import QgsSettings

from danaus.core import migrate_legacy, storage
from danaus.core.model import Story

OLD = "ngano/"


def clean(settings):
    for group in ("ngano", "danaus"):
        settings.remove(group)


def test_settings_are_copied_once_and_old_ones_kept(qgis_app):
    s = QgsSettings()
    clean(s)
    s.setValue(OLD + "draft_model", "claude-sonnet-5-5")
    s.setValue(OLD + "debug", True)
    s.setValue("danaus/default_theme", "kept")
    s.setValue(OLD + "default_theme", "old")
    assert migrate_legacy.migrate_settings(s) == 2
    assert s.value("danaus/draft_model") == "claude-sonnet-5-5"
    assert s.value("danaus/default_theme") == "kept"  # never overwrites newer values
    assert s.value(OLD + "draft_model") == "claude-sonnet-5-5"  # the old copy stays
    s.setValue(OLD + "late", 1)
    assert migrate_legacy.migrate_settings(s) == 0  # runs once
    assert not s.contains("danaus/late")
    clean(s)


def test_no_old_settings_is_fine(qgis_app):
    s = QgsSettings()
    clean(s)
    assert migrate_legacy.migrate_settings(s) == 0
    assert s.value(migrate_legacy.DONE_FLAG, False, type=bool)
    clean(s)


def test_old_project_story_opens_and_the_old_entry_stays(project, sample_story, tmp_path):
    project.writeEntry("Ngano", "story", storage.dumps(sample_story))
    path = tmp_path / "old.qgz"
    project.write(str(path))
    old_bytes = path.read_bytes()

    project.clear()
    project.read(str(path))
    assert storage.load_from_project(project) is None
    assert migrate_legacy.migrate_project(project)
    assert storage.load_from_project(project) == sample_story
    assert project.readEntry("Ngano", "story", "")[0]  # untouched
    assert path.read_bytes() == old_bytes  # the file on disk is unchanged
    assert not migrate_legacy.migrate_project(project)  # nothing more to do


def test_a_new_story_wins_over_an_old_one(project):
    project.writeEntry("Ngano", "story", storage.dumps(Story()))
    newer = Story()
    newer.intro.title = "Newer"
    storage.save_to_project(newer, project)
    assert not migrate_legacy.migrate_project(project)
    assert storage.load_from_project(project).intro.title == "Newer"


def test_plugin_moves_an_old_story_when_a_project_opens(qgis_iface, project, settings, tmp_path):
    import danaus

    story = Story()
    story.intro.title = "Old story"
    project.writeEntry("Ngano", "story", storage.dumps(story))
    path = tmp_path / "p.qgz"
    project.write(str(path))
    project.clear()
    plugin = danaus.classFactory(qgis_iface)
    plugin.initGui()
    settings.show_welcome = False
    plugin.action.setChecked(True)
    project.read(str(path))
    assert plugin.controller.story.intro.title == "Old story"
    with zipfile.ZipFile(path) as z:
        qgs = next(n for n in z.namelist() if n.endswith(".qgs"))
        assert b"<Danaus>" not in z.read(qgs)  # the saved file isn't rewritten
    plugin.unload()


def test_published_documents_with_the_old_id_are_read():
    doc = {"format": "ngano-story-v1", "story": {}}
    assert migrate_legacy.upgrade_document(doc)["format"] == "danaus-story-v1"
    assert doc["format"] == "ngano-story-v1"
    current = {"format": "danaus-story-v1"}
    assert migrate_legacy.upgrade_document(current) is current
