# SPDX-License-Identifier: GPL-2.0-or-later
import zipfile

from danaus.core import storage


def test_story_travels_with_the_qgz(project, sample_story, tmp_path):
    storage.save_to_project(sample_story, project)
    assert project.isDirty()
    path = tmp_path / "story.qgz"
    assert project.write(str(path))

    project.clear()
    assert storage.load_from_project(project) is None

    assert project.read(str(path))
    assert storage.load_from_project(project) == sample_story


def test_project_without_story_returns_none(project):
    assert storage.load_from_project(project) is None


def test_import_export_json(sample_story, tmp_path):
    path = tmp_path / "Hadithi ya Mvura.json"
    storage.export_json(sample_story, path)
    assert storage.import_json(path) == sample_story


def test_clear_removes_story(project, sample_story):
    storage.save_to_project(sample_story, project)
    storage.clear_project(project)
    assert storage.load_from_project(project) is None


def test_qgz_contains_story_json(project, sample_story, tmp_path):
    storage.save_to_project(sample_story, project)
    path = tmp_path / "p.qgz"
    project.write(str(path))
    with zipfile.ZipFile(path) as z:
        qgs = next(n for n in z.namelist() if n.endswith(".qgs"))
        assert "Harare wetlands" in z.read(qgs).decode("utf-8")
