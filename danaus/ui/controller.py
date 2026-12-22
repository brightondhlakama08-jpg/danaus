# SPDX-License-Identifier: GPL-2.0-or-later
"""Holds the current story and keeps it in sync with the QGIS project."""

from __future__ import annotations

import contextlib

from qgis.core import QgsProject
from qgis.PyQt.QtCore import QObject, pyqtSignal

from ..core import log, migrate_legacy, storage
from ..core.model import Story
from ..core.settings import Settings


class StoryController(QObject):
    storyChanged = pyqtSignal()  # noqa: N815 (Qt signal naming)
    projectChanged = pyqtSignal()  # noqa: N815

    def __init__(self, project: QgsProject | None = None, parent=None):
        super().__init__(parent)
        self.project = project or QgsProject.instance()
        self.story = Story()
        self.reload()
        self.project.readProject.connect(self._project_changed)
        self.project.cleared.connect(self._project_changed)
        # QGIS 3.28 still gives the old folder when the file name changes, so listen to both.
        self.project.fileNameChanged.connect(self._folder_changed)
        self.project.homePathChanged.connect(self._folder_changed)

    def disconnect_project(self) -> None:
        for signal in (self.project.readProject, self.project.cleared):
            with contextlib.suppress(TypeError):
                signal.disconnect(self._project_changed)
        for signal in (self.project.fileNameChanged, self.project.homePathChanged):
            with contextlib.suppress(TypeError):
                signal.disconnect(self._folder_changed)

    def _folder_changed(self) -> None:
        """Runs before "Save as" writes the file, so photos are stored relative to its folder."""
        storage.rewrite_paths(self.story, self.project)

    def _project_changed(self, *args) -> None:
        self.reload()
        self.projectChanged.emit()

    def reload(self, *args) -> None:
        migrate_legacy.migrate_project(self.project)
        try:
            story = storage.load_from_project(self.project)
        except ValueError as exc:
            log.error(f"Could not read the story saved in this project: {exc}")
            story = None
        if story is None:
            story = Story()
            from ..themes.resolve import from_setting

            story.theme_id, story.theme_overrides = from_setting(Settings().default_theme)
            story.show_footer = Settings().show_footer
        self.story = story
        self.storyChanged.emit()

    def save(self) -> None:
        """Write the story into the project (custom properties) and mark it dirty."""
        storage.save_to_project(self.story, self.project)
        self.storyChanged.emit()

    def replace(self, story: Story) -> None:
        self.story = story
        self.save()

    set_story = replace
