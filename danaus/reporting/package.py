# SPDX-License-Identifier: GPL-2.0-or-later
"""Put a partner's report together on this computer, so they can see it before it goes.

Making the package sends nothing. Only what is in Package.payload is ever sent.
"""

from __future__ import annotations

import copy
import json
import math
import uuid
from dataclasses import dataclass, field

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeatureRequest,
    QgsGeometry,
    QgsProject,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QDate, QDateTime, QObject, Qt, pyqtSignal

from ..core.model import MAP_MODE_IMAGE, Intro, Story
from ..export.exporter import ExportJob, ExportOptions
from ..export.layers import PRECISION, WGS84
from . import forms


@dataclass
class Package:
    template: forms.Template
    payload: dict
    bytes: int
    key: str = field(default_factory=lambda: uuid.uuid4().hex)  # the same for every retry


def one_chapter_story(story: Story, chapter) -> Story:
    """The chapter by itself: no cover, sources, contact details, notes, drafts or sound."""
    chapter = copy.deepcopy(chapter)
    chapter.notes, chapter.drafts, chapter.audio = "", [], []
    return Story(
        intro=Intro(title=chapter.title or "-"), chapters=[chapter], language=story.language,
        theme_id=story.theme_id, theme_version=story.theme_version,
        theme_overrides=copy.deepcopy(story.theme_overrides), emotion_mode=story.emotion_mode,
        drivers=copy.deepcopy(story.drivers))


def _value(value):
    """A value JSON can hold, with dates written year-month-day."""
    if value is None or (hasattr(value, "isNull") and value.isNull()):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (QDate, QDateTime)):
        return value.toString(Qt.DateFormat.ISODate)
    return str(value)


def layer_geojson(layer: QgsVectorLayer, columns: list, project: QgsProject) -> dict:
    """The layer's shapes in longitude and latitude, with only the columns asked for."""
    names = {f.name().lower(): f.name() for f in layer.fields()}
    wanted = [(c, names[c.lower()]) for c in columns]
    request = QgsFeatureRequest()
    request.setSubsetOfAttributes([name for _c, name in wanted], layer.fields())
    change = QgsCoordinateTransform(layer.crs(), QgsCoordinateReferenceSystem(WGS84), project)
    features = []
    for feature in layer.getFeatures(request):
        if not feature.hasGeometry() or feature.geometry().isEmpty():
            continue
        shape = QgsGeometry(feature.geometry())
        shape.transform(change)
        if QgsWkbTypes.hasM(shape.wkbType()):
            shape.get().dropMValue()  # times say when someone was there
        features.append({
            "type": "Feature", "geometry": json.loads(shape.asJson(PRECISION)),
            "properties": {column: _value(feature[name]) for column, name in wanted}})
    return {"type": "FeatureCollection", "features": features}


class _ChapterJob(ExportJob):
    """Draw the chapter as an export would, but keep the document instead of writing it."""

    document = None

    def _collect_tracks(self) -> None:
        """Journey times stay out of reports."""

    def _write(self, done, fail) -> None:
        self.document = self.build_document(inline=True)
        done()


class PackageJob(QObject):
    progress = pyqtSignal(str, int, int)
    finished = pyqtSignal(object)  # Package
    failed = pyqtSignal(str)

    def __init__(self, template, answers, story, project=None, parent=None):
        super().__init__(parent)
        self.template = template
        self.answers = copy.deepcopy(answers)
        self.project = project or QgsProject.instance()
        self.job = _ChapterJob(
            one_chapter_story(story, story.chapter(answers.chapter)),
            ExportOptions("", map_mode=MAP_MODE_IMAGE, with_sound=False), self.project, self)
        self.job.progress.connect(self.progress)
        self.job.finished.connect(self._chapter_ready)
        self.job.failed.connect(self.failed)

    def start(self) -> None:
        self.job.start()

    def cancel(self) -> None:
        self.job.cancel()

    def _chapter_ready(self, _result) -> None:
        document = self.job.document
        template, answers = self.template, self.answers
        values = {q.id: forms.value_of(q, answers.values.get(q.id, ""))
                  for q in template.questions}
        layers = []
        for slot in template.layers:
            layer = self.project.mapLayer(answers.layers.get(slot.id) or "")
            if layer is None:
                continue
            data = layer_geojson(layer, slot.columns, self.project)
            layers.append({"id": slot.id, "name": layer.name(),
                           "feature_count": len(data["features"]), "geojson": data})
        payload = {
            "template_version": template.version,
            "replaces_version": template.submitted_version,
            "chapter": document["chapters"][0],
            "assets": document["assets"],
            "values": {k: v for k, v in values.items() if v is not None},
            "layers": layers,
        }
        size = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        self.finished.emit(Package(template, payload, size))
