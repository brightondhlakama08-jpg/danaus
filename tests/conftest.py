# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared fixtures. pytest-qgis starts a headless QGIS with isolated settings."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DATA = Path(__file__).resolve().parent / "data"
TEST_MASTER_PASSWORD = "danaus-test-master"  # noqa: S105 (test-only value)


@pytest.fixture
def project(qgis_new_project):
    from qgis.core import QgsProject

    return QgsProject.instance()


@pytest.fixture
def auth_manager(qgis_app):
    """The QGIS auth manager, unlocked with a test master password."""
    from qgis.core import QgsApplication

    manager = QgsApplication.authManager()
    if manager.isDisabled():
        pytest.skip("QGIS Authentication Manager is disabled in this environment")
    if not manager.masterPasswordIsSet():
        assert manager.setMasterPassword(TEST_MASTER_PASSWORD, True)
    return manager


@pytest.fixture
def settings():
    from qgis.core import QgsSettings

    from danaus.core.settings import PREFIX, Settings

    s = QgsSettings()
    s.remove(PREFIX.rstrip("/"))
    yield Settings()
    s.remove(PREFIX.rstrip("/"))


@pytest.fixture
def sample_story():
    from danaus.core.model import Chapter, Draft, Image, Intro, MapView, Story

    story = Story(intro=Intro(title="Harare wetlands", subtitle="Sample data", author="AFINA"))
    story.chapters = [
        Chapter(
            title="Study area",
            body_html="<p>The study area covers <strong>Harare</strong>.</p>",
            view=MapView(30.9, -17.9, 31.1, -17.7, "EPSG:4326", 50000, 0, ["layer_a"]),
            image=Image(path="photo.jpg", alt="Wetland with reeds"),
        ),
        Chapter(title="Results", drafts=[Draft(target="body_html", text="<p>AI text</p>")]),
    ]
    return story
