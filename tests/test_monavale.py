# SPDX-License-Identifier: GPL-2.0-or-later
"""The Monavale demo project: it opens anywhere, and every picture has its credit."""

import shutil
from pathlib import Path

import pytest
from qgis.core import QgsProject
from qgis.PyQt.QtGui import QImage

from danaus import roles
from danaus.core import storage

DEMO = Path(__file__).parent / "data" / "monavale"
OPEN_LICENCES = ("CC BY 4.0", "CC BY 2.0", "CC BY-SA 3.0", "CC BY-SA 4.0", "CC0", "Public domain")


@pytest.fixture
def demo(qgis_app, tmp_path):
    """The demo, opened from a copy in another folder."""
    folder = tmp_path / "somewhere else"
    shutil.copytree(DEMO, folder)
    project = QgsProject()
    assert project.read(str(folder / "monavale.qgz"))
    yield project, folder
    project.clear()


def test_everything_opens_from_another_folder(demo):
    project, folder = demo
    layers = project.mapLayers().values()
    assert len(layers) == 14
    for layer in layers:
        assert layer.isValid(), layer.name()
        assert Path(layer.source().split("|")[0]).resolve().is_relative_to(folder.resolve())
        assert roles.role_of(layer), layer.name()
    assert project.crs().authid() == "EPSG:32736"


def test_the_story_is_complete(demo):
    project, folder = demo
    story = storage.load_from_project(project)
    assert story.problems() == []
    assert len(story.chapters) == 6
    used = [story.intro.cover, *(c.image for c in story.chapters)]
    for image in used:
        assert Path(image.path).resolve().is_relative_to(folder.resolve())
        assert not QImage(image.path).isNull()
        assert image.alt and image.caption
        assert any(licence in image.credit for licence in OPEN_LICENCES)
    assert all(c.map_alt and c.view.is_set for c in story.chapters)
    assert all(d.value is not None for c in story.chapters for d in c.mood.drivers)


def test_the_distance_grows_downstream(demo):
    story = storage.load_from_project(demo[0])
    distance = next(d.id for d in story.drivers if "downstream" in d.label)
    km = [d.value for c in story.chapters for d in c.mood.drivers if d.driver_id == distance]
    assert km[0] < 2 and km[0] < km[4] < km[5]


def test_every_file_is_credited():
    text = (DEMO / "SOURCES.md").read_text(encoding="utf-8")
    photos = sorted((DEMO / "photos").iterdir())
    assert len(photos) == 7
    for photo in photos:
        row = next(line for line in text.splitlines() if f"photos/{photo.name}" in line)
        assert "commons.wikimedia.org" in row and "creativecommons.org" in row
        assert b"Exif" not in photo.read_bytes()[:4000]
    for words in ("OpenStreetMap contributors", "Copernicus Sentinel data 2025", "GHS-BUILT-S",
                  "Copernicus WorldDEM-30"):
        assert words in text


def test_the_demo_stays_small():
    assert sum(f.stat().st_size for f in DEMO.rglob("*") if f.is_file()) < 10_000_000


def test_no_folder_names_leak():
    import zipfile

    with zipfile.ZipFile(DEMO / "monavale.qgz") as archive:
        text = " ".join(archive.read(n).decode("utf-8", "ignore") for n in archive.namelist()
                        if n.endswith(".qgs"))
    assert "Users" not in text
