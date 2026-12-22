# SPDX-License-Identifier: GPL-2.0-or-later
"""Undo for story edits. Each step stores the whole story before and after."""

from __future__ import annotations

from ..core import storage
from ..themes import styles

try:  # Qt6 moved these to QtGui
    from qgis.PyQt.QtGui import QUndoCommand, QUndoStack
except ImportError:
    from qgis.PyQt.QtWidgets import QUndoCommand, QUndoStack


class StoryEdit(QUndoCommand):
    def __init__(self, controller, text: str, before: str, after: str):
        super().__init__(text)
        self.controller = controller
        self.before = before
        self.after = after

    def undo(self):
        self.controller.set_story(storage.loads(self.before))

    def redo(self):
        self.controller.set_story(storage.loads(self.after))


class MapStyleEdit(QUndoCommand):
    """Layer styles before and after a theme. The change is already made when pushed."""

    def __init__(self, project, text: str, before: dict, after: dict, on_change):
        super().__init__(text)
        self.project = project
        self.before = before
        self.after = after
        self.on_change = on_change
        self.done = True

    def _set(self, state: dict) -> None:
        styles.restore_snapshot(self.project, state)
        self.project.setDirty(True)
        self.on_change()

    def undo(self):
        self._set(self.before)
        self.done = False

    def redo(self):
        if not self.done:
            self._set(self.after)
            self.done = True


class StoryUndo:
    """Wraps an edit so that it lands on the undo stack."""

    def __init__(self, controller):
        self.controller = controller
        self.stack = QUndoStack()

    def edit(self, text: str, change) -> None:
        """Run change(story), then record the before and after states."""
        before = storage.dumps(self.controller.story)
        change(self.controller.story)
        after = storage.dumps(self.controller.story)
        if before != after:
            self.stack.push(StoryEdit(self.controller, text, before, after))

    def edit_with_map(self, text: str, change, project, layers, restyle, on_change) -> None:
        """One undo step that covers the story and the styles of these layers."""
        before = styles.snapshot(layers)
        restyle()
        after = styles.snapshot(layers)
        if before == after:
            self.edit(text, change)
        else:
            project.setDirty(True)
            self.stack.beginMacro(text)
            self.stack.push(MapStyleEdit(project, text, before, after, on_change))
            self.edit(text, change)
            self.stack.endMacro()
        on_change()

    def clear(self) -> None:
        self.stack.clear()
