# SPDX-License-Identifier: GPL-2.0-or-later
"""Save and load the story inside the QGIS project, and as standalone JSON.

Photos and sounds kept in the project's folder are saved as "./photos/a.jpg", as QGIS does for
layers, so the folder can be moved or shared. In memory, and for files elsewhere, paths are full.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from qgis.core import QgsProject

from ..constants import STORAGE_SCOPE
from .model import Story

SCOPE = STORAGE_SCOPE
KEY = "story"


def dumps(story: Story) -> str:
    return json.dumps(story.to_dict(), ensure_ascii=False, indent=1, sort_keys=False)


def loads(text: str) -> Story:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"This is not valid story JSON ({exc.msg}, line {exc.lineno}).") from exc
    if not isinstance(data, dict):
        raise ValueError("This is not valid story JSON (expected an object).")
    return Story.from_dict(data)


def save_to_project(story: Story, project: QgsProject | None = None) -> None:
    project = project or QgsProject.instance()
    _write(story, project)
    project.setDirty(True)


def rewrite_paths(story: Story, project: QgsProject) -> None:
    """The project moved to another folder: store the same files relative to the new one."""
    if project.readEntry(SCOPE, KEY, "")[1]:
        _write(story, project)


def _write(story: Story, project: QgsProject) -> None:
    home = project.homePath()
    data = story.to_dict()
    for item in _files(data):
        item["path"] = _relative(item["path"], home)
    project.writeEntry(SCOPE, KEY, json.dumps(data, ensure_ascii=False, indent=1))


def _files(data: dict):
    """Each saved photo and sound that has a file."""
    found = [data.get("intro", {}).get("cover"), data.get("opening_audio")]
    found.append(data.get("closing_audio"))
    for chapter in data.get("chapters", []):
        found += [chapter.get("image"), *chapter.get("audio", [])]
    return [item for item in found if item and item.get("path")]


def _relative(path: str, home: str) -> str:
    if not home or not os.path.isabs(path):
        return path
    try:
        inside = Path(path).resolve().relative_to(Path(home).resolve())
    except (ValueError, OSError):
        return path  # somewhere else on the computer
    return f"./{inside.as_posix()}"


def _full(path: str, home: str) -> str:
    if home and path.startswith("./"):
        return str(Path(home, path))
    return path


def load_from_project(project: QgsProject | None = None) -> Story | None:
    """Return the project's story, or None if the project has none."""
    project = project or QgsProject.instance()
    text, ok = project.readEntry(SCOPE, KEY, "")
    if not ok or not text:
        return None
    data = loads(text).to_dict()
    for item in _files(data):
        item["path"] = _full(item["path"], project.homePath())
    return Story.from_dict(data)


def clear_project(project: QgsProject | None = None) -> None:
    project = project or QgsProject.instance()
    project.removeEntry(SCOPE, KEY)
    project.setDirty(True)


def export_json(story: Story, path: str | Path) -> None:
    Path(path).write_text(dumps(story), encoding="utf-8")


def import_json(path: str | Path) -> Story:
    return loads(Path(path).read_text(encoding="utf-8"))
