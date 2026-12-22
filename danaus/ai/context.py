# SPDX-License-Identifier: GPL-2.0-or-later
"""Build the text the story assistant may read, locally.

snapshot() runs on the main thread and copies what it needs from the project.
compute() is safe in a background task: it reads only those copies, and it
requests features without geometry, so coordinates cannot reach the prompt.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeatureRequest,
    QgsProject,
    QgsRectangle,
    QgsStatisticalSummary,
    QgsVectorLayer,
    QgsVectorLayerFeatureSource,
)

from ..core.model import EMOTION_FACTS, Story
from ..core.sanitize import clean_html
from ..emotion import scoring

MAX_FEATURES = 200_000
MAX_CATEGORIES = 30
STATS = ("count", "min", "max", "mean", "median", "stdev", "sum")


@dataclass
class Privacy:
    """What the user allows the assistant to read."""

    attribute_values: bool = True
    statistics: bool = True
    notes: bool = True


@dataclass
class LayerSnapshot:
    name: str
    kind: str
    abstract: str
    crs: str
    fields: list  # (name, type)
    feature_count: int
    source: object = None  # QgsVectorLayerFeatureSource, safe to read off the main thread
    numeric_fields: list = field(default_factory=list)
    category_field: str = ""


@dataclass
class Snapshot:
    title: str
    abstract: str
    crs: str
    layers: list
    chapters: list  # dicts with id, title, place, bounds, notes, text
    instructions: str


def _no_geometry() -> int:
    flags = getattr(QgsFeatureRequest, "NoGeometry", None)
    if flags is None:  # newer QGIS moved the flag
        from qgis.core import Qgis

        flags = Qgis.FeatureRequestFlag.NoGeometry
    return flags


def _bounds_4326(view, project) -> list:
    """A chapter's extent as lon/lat bounds, rounded. Bounds are not geometry."""
    if not view.is_set:
        return []
    source = QgsCoordinateReferenceSystem(view.crs)
    target = QgsCoordinateReferenceSystem("EPSG:4326")
    rect = QgsRectangle(view.xmin, view.ymin, view.xmax, view.ymax)
    if source != target:
        rect = QgsCoordinateTransform(source, target, project).transformBoundingBox(rect)
    values = (rect.xMinimum(), rect.yMinimum(), rect.xMaximum(), rect.yMaximum())
    return [round(v, 4) for v in values]


def _snapshot_layer(layer) -> LayerSnapshot:
    metadata = layer.metadata()
    abstract = metadata.abstract() or layer.abstract()
    crs = layer.crs().authid()
    if not isinstance(layer, QgsVectorLayer):
        return LayerSnapshot(layer.name(), "raster", abstract, crs, [], 0)
    fields = [(f.name(), f.typeName()) for f in layer.fields()]
    numeric = [f.name() for f in layer.fields() if f.isNumeric()]
    renderer = layer.renderer()
    category = ""
    if renderer is not None and renderer.type() == "categorizedSymbol":
        category = renderer.classAttribute()
        if layer.fields().indexOf(category) < 0:  # an expression, not a plain field
            category = ""
    return LayerSnapshot(
        name=layer.name(),
        kind="vector",
        abstract=abstract,
        crs=crs,
        fields=fields,
        feature_count=layer.featureCount(),
        source=QgsVectorLayerFeatureSource(layer),
        numeric_fields=numeric,
        category_field=category,
    )


def snapshot(story: Story, project: QgsProject | None = None, layer_ids=None) -> Snapshot:
    """Copy project facts. Call on the main thread."""
    project = project or QgsProject.instance()
    layers = [
        layer
        for layer_id, layer in project.mapLayers().items()
        if layer_ids is None or layer_id in layer_ids
    ]
    neutral = story.emotion_mode == EMOTION_FACTS
    moods = scoring.load_moods()
    chapters = [
        {
            "id": c.id,
            "title": c.title,
            "place": c.place_name,
            "bounds": _bounds_4326(c.view, project),
            "notes": c.notes,
            "text": clean_html(c.body_html),
            "mood": "" if neutral else c.mood.name,
            "tone": scoring.style_for(c, story, moods)["tone"],
        }
        for c in story.chapters
    ]
    return Snapshot(
        title=project.title(),
        abstract=project.metadata().abstract(),
        crs=project.crs().authid(),
        layers=[_snapshot_layer(layer) for layer in layers],
        chapters=chapters,
        instructions=story.ai_instructions,
    )


def _layer_numbers(layer: LayerSnapshot, privacy: Privacy, feedback=None) -> dict:
    """Summary statistics and category counts, without touching geometry."""
    wanted_stats = layer.numeric_fields if privacy.statistics else []
    wanted_cat = layer.category_field if privacy.attribute_values else ""
    if not (wanted_stats or wanted_cat) or layer.source is None:
        return {}
    names = list(wanted_stats) + ([wanted_cat] if wanted_cat else [])
    field_list = [name for name, _ in layer.fields]
    request = QgsFeatureRequest().setFlags(_no_geometry())
    request.setSubsetOfAttributes([field_list.index(n) for n in names])
    request.setLimit(MAX_FEATURES)
    values = {name: [] for name in wanted_stats}
    categories = Counter()
    for feature in layer.source.getFeatures(request):
        if feedback is not None and feedback.isCanceled():
            return {}
        for name in wanted_stats:
            value = feature[name]
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                values[name].append(float(value))
        if wanted_cat:
            categories[str(feature[wanted_cat])] += 1
    out = {}
    if wanted_stats:
        out["statistics"] = {}
        for name, numbers in values.items():
            if not numbers:
                continue
            summary = QgsStatisticalSummary()
            summary.calculate(numbers)
            out["statistics"][name] = {
                "count": summary.count(),
                "min": summary.min(),
                "max": summary.max(),
                "mean": round(summary.mean(), 4),
                "median": summary.median(),
                "stdev": round(summary.stDev(), 4),
                "sum": summary.sum(),
            }
    if wanted_cat:
        out["category_field"] = wanted_cat
        out["category_counts"] = dict(categories.most_common(MAX_CATEGORIES))
    return out


def compute(snap: Snapshot, privacy: Privacy, feedback=None) -> dict:
    """Assemble the context. Safe in a background task."""
    layers = []
    for layer in snap.layers:
        item = {
            "name": layer.name,
            "type": layer.kind,
            "abstract": layer.abstract,
            "crs": layer.crs,
            "fields": [{"name": n, "type": t} for n, t in layer.fields],
            "feature_count": layer.feature_count,
        }
        item.update(_layer_numbers(layer, privacy, feedback))
        layers.append(item)
    chapters = []
    for chapter in snap.chapters:
        keys = ("id", "title", "place", "bounds", "text", "mood", "tone")
        item = {k: chapter[k] for k in keys}
        if privacy.notes:
            item["notes"] = chapter["notes"]
        chapters.append(item)
    return {
        "project": {"title": snap.title, "abstract": snap.abstract, "crs": snap.crs},
        "layers": layers,
        "chapters": chapters,
    }


def render(context: dict) -> str:
    """The exact JSON text sent to the assistant."""
    return json.dumps(context, ensure_ascii=False, indent=1)
