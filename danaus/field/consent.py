# SPDX-License-Identifier: GPL-2.0-or-later
"""Photos people asked us not to publish.

A survey photo marked "no" is refused everywhere a story leaves this computer: web pages,
zips, previews, PDFs and partner reports. It is recognised by file name, by its exact
contents, and by how it looks, so a renamed or resized copy is refused too. The list is
saved in the project, so removing the survey layer doesn't unlock a photo.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from qgis.core import QgsFeatureRequest, QgsProject, QgsProviderRegistry, QgsVectorLayer
from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtGui import QImage, QImageReader

from .. import roles
from ..constants import STORAGE_SCOPE
from .survey import photo_names

KEY = "photo_refusals"
NO = ("no", "n", "false", "0", "refused", "declined")
PHOTO_WORDS = ("photo", "picture", "image", "pic", "photograph")
SIDE = 16
PLAIN = 20.0  # less variation than this and different pictures look the same
# A resized or recompressed copy matches above 0.99; different photos stay well below 0.9.
MIN_MATCH = 0.98
MAX_DIFFERENCE = 12.0  # of 255, on average
MAX_FOLDERS = 400


class PhotoRefusedError(ValueError):
    """This photo must not be published."""


@dataclass(frozen=True)
class Refusal:
    name: str
    sha1: str = ""
    look: str = ""


# Reading answers ----------------------------------------------------------------------------

def consent_columns(columns: list) -> list:
    """Columns that say whether photos may be used, or a single consent question."""
    asked = [i for i, c in enumerate(columns) if roles._has(c, ("consent",))]
    about_photos = [i for i in asked if roles._has(columns[i], PHOTO_WORDS)]
    if about_photos:
        return about_photos
    return [i for i in asked if columns[i].lower().replace("-", "/").split("/")[-1] == "consent"]


def said_no(value) -> bool:
    return value is not None and str(value).strip().lower() in NO


def refused_names(columns: list, rows) -> tuple:
    """(photos marked no, photos with no answer) from rows of values."""
    asked = consent_columns(columns)
    no, blank = [], []
    for values in rows:
        names = photo_names(values)
        if not names or not asked:
            continue
        answers = [values[i] for i in asked]
        if any(said_no(a) for a in answers):
            no += names
        elif all(a is None or not str(a).strip() for a in answers):
            blank += names
    return sorted(set(no)), sorted(set(blank))


# Recognising a photo ------------------------------------------------------------------------

def _sha1(path: Path) -> str:
    try:
        return hashlib.sha1(path.read_bytes(), usedforsecurity=False).hexdigest()
    except OSError:
        return ""


def look_of(path) -> str:
    """How a picture looks: a 16 by 16 grey thumbnail, as hex.

    Empty for pictures too plain to tell apart, such as a blank page.
    """
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)  # phones store photos sideways with a note to turn them
    image = reader.read()
    if image.isNull():
        return ""
    small = image.convertToFormat(QImage.Format.Format_RGB32).scaled(
        QSize(SIDE, SIDE), Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation)
    grey = bytes(((p >> 16 & 255) * 3 + (p >> 8 & 255) * 6 + (p & 255)) // 10
                 for p in (small.pixel(x, y) for y in range(SIDE) for x in range(SIDE)))
    middle = sum(grey) / len(grey)
    if sum((g - middle) ** 2 for g in grey) / len(grey) < PLAIN:
        return ""
    return grey.hex()


def same_look(one: bytes, other: bytes) -> bool:
    """True if two thumbnails have the same pattern of light and dark, and are as bright."""
    if len(one) != len(other) or not one:
        return False
    m1, m2 = sum(one) / len(one), sum(other) / len(other)
    if sum(abs(a - b) for a, b in zip(one, other)) / len(one) > MAX_DIFFERENCE:
        return False
    spread = (sum((a - m1) ** 2 for a in one) * sum((b - m2) ** 2 for b in other)) ** 0.5
    shared = sum((a - m1) * (b - m2) for a, b in zip(one, other))
    return bool(spread) and shared / spread > MIN_MATCH


def find_photos(names: list, start: str) -> dict:
    """{lower-case name: file} for photos near the survey: beside it, or a folder above."""
    if not start:
        return {}
    wanted = {n.lower() for n in names}
    base = Path(start)
    base = base if base.is_dir() else base.parent
    found = {}
    for top, deep in ((base, 6), (base.parent, 3)):
        for seen, (folder, inner, files) in enumerate(os.walk(top)):
            if seen > MAX_FOLDERS or len(found) == len(wanted):
                break
            if len(Path(folder).relative_to(top).parts) >= deep:
                inner.clear()
            for file in files:
                if file.lower() in wanted:
                    found.setdefault(file.lower(), Path(folder) / file)
    return found


def refusals(names: list, start: str = "") -> list:
    files = find_photos(names, start) if names else {}
    return [Refusal(n, _sha1(files[n.lower()]), look_of(files[n.lower()]))
            if n.lower() in files else Refusal(n) for n in names]


class Refusals:
    def __init__(self, items=()):
        self.items = list(items)
        self.names = {i.name.lower() for i in self.items}
        self.hashes = {i.sha1 for i in self.items if i.sha1}
        self._answers = {}  # (path, changed, size): blocked, so typing in a form stays quick
        self.looks = [bytes.fromhex(i.look) for i in self.items if i.look]

    def blocks(self, path: str) -> bool:
        """True if this file is a photo marked no, whatever it is called now."""
        if not path or not self.items:
            return False
        file = Path(path)
        if file.name.lower() in self.names:
            return True
        try:
            facts = file.stat()
        except OSError:
            return False
        key = (str(path), facts.st_mtime_ns, facts.st_size)
        if key not in self._answers:
            self._answers[key] = self._matches(file)
        return self._answers[key]

    def _matches(self, file: Path) -> bool:
        if _sha1(file) in self.hashes:
            return True
        look = look_of(file) if self.looks else ""
        return bool(look) and any(same_look(bytes.fromhex(look), other) for other in self.looks)

    def check(self, path: str) -> None:
        if self.blocks(path):
            raise PhotoRefusedError(
                f"{Path(path).name} is marked no for consent, so it can't be published.")


# The project's list -------------------------------------------------------------------------

def _hex(text) -> str:
    """A thumbnail from the project file, or nothing if it was damaged. The name still counts."""
    try:
        return bytes.fromhex(text).hex()
    except (TypeError, ValueError):
        return ""


def saved(project: QgsProject | None = None) -> list:
    project = project or QgsProject.instance()
    text, _ok = project.readEntry(STORAGE_SCOPE, KEY, "[]")
    try:
        items = json.loads(text or "[]")
    except ValueError:
        return []
    return [Refusal(str(i["name"]), str(i.get("sha1", "")), _hex(i.get("look", "")))
            for i in items if isinstance(i, dict) and i.get("name")]


def remember(names: list, start: str, project: QgsProject | None = None) -> None:
    """Add photos to the project's list. Nothing ever takes them off again."""
    project = project or QgsProject.instance()
    known = saved(project)
    merged = list(dict.fromkeys([*known, *refusals(names, start)]))
    if merged != known:
        project.writeEntry(STORAGE_SCOPE, KEY, json.dumps([asdict(i) for i in merged]))
        project.setDirty(True)


def for_project(project: QgsProject | None = None) -> Refusals:
    """Every photo marked no: the saved list, and any survey layer in the project now."""
    project = project or QgsProject.instance()
    items = saved(project)
    known = {i.name.lower() for i in items if i.sha1}
    for layer in project.mapLayers().values():
        if not isinstance(layer, QgsVectorLayer) or not layer.isValid():
            continue
        columns = [f.name() for f in layer.fields()]
        if not consent_columns(columns):
            continue
        request = QgsFeatureRequest().setFlags(QgsFeatureRequest.Flag.NoGeometry)
        names, _blank = refused_names(
            columns, (f.attributes() for f in layer.getFeatures(request)))
        source = QgsProviderRegistry.instance().decodeUri(
            layer.providerType(), layer.source()).get("path") or ""
        start = source if Path(source).is_file() else project.homePath()
        items += refusals([n for n in names if n.lower() not in known], start)
    return Refusals(items)


def refused_images(story, refusals: Refusals) -> list:
    """(where it is used, file name) for each photo in the story that is marked no."""
    out = []
    if refusals.blocks(story.intro.cover.path):
        out.append(("", Path(story.intro.cover.path).name))
    for n, chapter in enumerate(story.chapters, 1):
        if refusals.blocks(chapter.image.path):
            out.append((chapter.title or f"Chapter {n}", Path(chapter.image.path).name))
    return out


def problems(story, refusals: Refusals) -> list:
    """Sentences for the publish window. These stop publishing."""
    return [f"{where or 'The cover'}: the photo {name} is marked no for consent. "
            "Choose another photo." for where, name in refused_images(story, refusals)]
