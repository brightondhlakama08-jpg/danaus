# SPDX-License-Identifier: GPL-2.0-or-later
"""Vector layers to GeoJSON and QGIS symbology to MapLibre styles.

Privacy: a published layer holds geometry, plus only the fields the author
chose for popups. Colours by class use an index in the _c property, so the
classifying field's real values are not published.

prepare() runs on the main thread; to_geojson() is safe in a background task.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeatureRequest,
    QgsGeometry,
    QgsGeometryGeneratorSymbolLayer,
    QgsGraduatedSymbolRenderer,
    QgsSimpleFillSymbolLayer,
    QgsSingleSymbolRenderer,
    QgsUnitTypes,
    QgsVectorLayer,
    QgsVectorLayerFeatureSource,
    QgsVectorLayerSimpleLabeling,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import Qt

from .. import roles

MM_TO_PX = 3.78
PRECISION = 6
MAX_LABELS = 200
CLASS_KEY = "_c"
WGS84 = "EPSG:4326"


def _hex(color) -> str:
    return color.name()


def _px(value: float, unit) -> float:
    """A QGIS size in CSS pixels. Themes use points; most QGIS styles use millimetres."""
    if unit == QgsUnitTypes.RenderPoints:
        factor = 96 / 72
    elif unit == QgsUnitTypes.RenderPixels:
        factor = 1
    elif unit == QgsUnitTypes.RenderInches:
        factor = 96
    else:
        factor = MM_TO_PX
    return round(value * factor, 2)


def _symbol_paint(symbol) -> dict:
    """The colours and sizes MapLibre needs from a QGIS symbol."""
    if isinstance(symbol.symbolLayer(0), QgsGeometryGeneratorSymbolLayer):
        symbol = symbol.symbolLayer(0).subSymbol()  # a route coloured by time or speed
    layer = symbol.symbolLayer(0)
    stroke = symbol.color()
    width = round(0.26 * MM_TO_PX, 2)
    if hasattr(layer, "strokeColor"):
        stroke = layer.strokeColor()
    if hasattr(layer, "strokeWidth"):
        width = _px(layer.strokeWidth(), layer.strokeWidthUnit())
    elif hasattr(layer, "width"):
        width = _px(layer.width(), layer.widthUnit())
    opacity = round(symbol.opacity() * symbol.color().alphaF(), 3)
    # An outline-only polygon must not hide the map under a solid fill.
    hollow = (isinstance(layer, QgsSimpleFillSymbolLayer)
              and layer.brushStyle() == Qt.BrushStyle.NoBrush)
    dash = []
    if hasattr(layer, "useCustomDashPattern") and layer.useCustomDashPattern() and width:
        # MapLibre measures dashes in line widths.
        dash = [round(_px(d, layer.customDashPatternUnit()) / width, 2)
                for d in layer.customDashVector()]
    return {
        "color": _hex(symbol.color()),
        "stroke": _hex(stroke),
        "width": width,
        "size": _px(layer.size(), layer.sizeUnit()) if hasattr(layer, "size") else 8,
        "opacity": 0 if hollow else opacity,
        "dash": dash,
    }


def _match(values: list, fallback: str, classed: bool):
    """A plain value, or a MapLibre expression that picks one by class index."""
    if not classed:
        return values[0]
    out = ["match", ["get", CLASS_KEY]]
    for i, value in enumerate(values):
        out += [i, value]
    return out + [fallback]


def _styles_for(geometry: str, paints: list, classed: bool = False) -> list:
    fills = _match([p["color"] for p in paints], "#999999", classed)
    strokes = _match([p["stroke"] for p in paints], "#666666", classed)
    width = max(p["width"] for p in paints)
    opacity = max(p["opacity"] for p in paints)
    if geometry == "polygon":
        return [
            {"type": "fill", "paint": {"fill-color": fills, "fill-opacity": opacity}},
            {"type": "line", "paint": {"line-color": strokes, "line-width": width}},
        ]
    if geometry == "line":
        paint = {"line-color": fills, "line-width": width, "line-opacity": opacity}
        if paints[0].get("dash"):
            paint["line-dasharray"] = paints[0]["dash"]
        # Round caps turn very short dashes into dots, as they do in QGIS.
        layout = {"line-cap": "round", "line-join": "round"}
        return [{"type": "line", "paint": paint, "layout": layout}]
    return [
        {
            "type": "circle",
            "paint": {
                "circle-color": fills,
                "circle-radius": max(p["size"] for p in paints) / 2,
                "circle-opacity": opacity,
                "circle-stroke-color": strokes,
                "circle-stroke-width": width,
            },
        }
    ]


def _geometry_kind(layer) -> str:
    flat = QgsWkbTypes.geometryType(layer.wkbType())
    name = str(getattr(flat, "name", flat)).lower()
    if "polygon" in name or flat == QgsWkbTypes.PolygonGeometry:
        return "polygon"
    if "line" in name or flat == QgsWkbTypes.LineGeometry:
        return "line"
    return "point"


def style_for(layer) -> tuple:
    """Return (MapLibre styles, classifier). Unknown renderers fall back to grey."""
    renderer = layer.renderer()
    kind = _geometry_kind(layer)
    classifier = {}
    paints = []
    if isinstance(renderer, QgsSingleSymbolRenderer):
        return _styles_for(kind, [_symbol_paint(renderer.symbol())]), {}
    if isinstance(renderer, QgsCategorizedSymbolRenderer):
        for category in renderer.categories():
            paints.append(_symbol_paint(category.symbol()))
        classifier = {
            "kind": "category",
            "field": renderer.classAttribute(),
            "values": {str(c.value()): i for i, c in enumerate(renderer.categories())},
        }
    elif isinstance(renderer, QgsGraduatedSymbolRenderer):
        for item in renderer.ranges():
            paints.append(_symbol_paint(item.symbol()))
        classifier = {
            "kind": "range",
            "field": renderer.classAttribute(),
            "ranges": [(r.lowerValue(), r.upperValue()) for r in renderer.ranges()],
        }
    if not paints:
        return _styles_for(kind, [_default_paint()]), {}
    return _styles_for(kind, paints, classed=True), classifier


def _default_paint() -> dict:
    return {"color": "#999999", "stroke": "#666666", "width": 1, "size": 8, "opacity": 1}


def _label_field(layer) -> tuple:
    """The label field, colour and size, if the layer has simple labels on a plain field."""
    if not layer.labelsEnabled():
        return "", "#343231", 12
    labeling = layer.labeling()
    if not isinstance(labeling, QgsVectorLayerSimpleLabeling):
        return "", "#343231", 12
    settings = labeling.settings()
    if settings.isExpression or layer.fields().indexOf(settings.fieldName) < 0:
        return "", "#343231", 12
    text_format = settings.format()
    return settings.fieldName, text_format.color().name(), round(text_format.size() * 1.33)


@dataclass
class LayerJob:
    public_id: str
    name: str
    source: object
    transform: object
    field_names: list
    popup_fields: list
    styles: list
    classifier: dict
    simplify: float = 0.0
    precision: int = PRECISION
    label_field: str = ""
    label_color: str = "#343231"
    label_size: int = 12
    role: str = ""
    output: dict = field(default_factory=dict)


def prepare(layer: QgsVectorLayer, public_id: str, options: dict, project) -> LayerJob:
    styles, classifier = style_for(layer)
    popup = [f for f in options.get("popup_fields", []) if layer.fields().indexOf(f) >= 0]
    label_field, label_color, label_size = _label_field(layer)
    return LayerJob(
        public_id=public_id,
        name=layer.name(),
        source=QgsVectorLayerFeatureSource(layer),
        transform=QgsCoordinateTransform(
            layer.crs(), QgsCoordinateReferenceSystem(WGS84), project
        ),
        field_names=[f.name() for f in layer.fields()],
        popup_fields=popup,
        styles=styles,
        classifier=classifier,
        simplify=float(options.get("simplify", 0.0)),
        precision=int(options.get("precision", PRECISION)),
        label_field=label_field,
        label_color=label_color,
        label_size=label_size,
        role=roles.role_of(layer),
    )


def _class_index(value, classifier: dict):
    if classifier.get("kind") == "category":
        return classifier["values"].get(str(value))
    if classifier.get("kind") == "range" and isinstance(value, (int, float)):
        for i, (low, high) in enumerate(classifier["ranges"]):
            if low <= value <= high:
                return i
    return None


def _label_point(geometry: QgsGeometry) -> list:
    point = geometry.pointOnSurface().asPoint()
    return [round(point.x(), 5), round(point.y(), 5)]


def to_geojson(job: LayerJob, feedback=None) -> tuple:
    """Return (GeoJSON bytes, label items). Safe in a background task."""
    wanted = set(job.popup_fields)
    class_field = job.classifier.get("field", "")
    if class_field in job.field_names:
        wanted.add(class_field)
    if job.label_field:
        wanted.add(job.label_field)
    request = QgsFeatureRequest()
    request.setSubsetOfAttributes([job.field_names.index(f) for f in wanted])
    features, labels = [], []
    for feature in job.source.getFeatures(request):
        if feedback is not None and feedback.isCanceled():
            break
        if not feature.hasGeometry():
            continue
        geometry = QgsGeometry(feature.geometry())
        if job.transform.isValid() and not job.transform.isShortCircuited():
            geometry.transform(job.transform)
        if job.simplify > 0:
            geometry = geometry.simplify(job.simplify)
        if geometry.isEmpty():
            continue
        # A journey's M values say when someone was there; a map doesn't need them.
        if QgsWkbTypes.hasM(geometry.wkbType()):
            geometry.get().dropMValue()
        properties = {name: _plain(feature[name]) for name in job.popup_fields}
        if class_field:
            index = _class_index(feature[class_field], job.classifier)
            if index is not None:
                properties[CLASS_KEY] = index
        features.append(
            {
                "type": "Feature",
                "properties": properties,
                "geometry": json.loads(geometry.asJson(job.precision)),
            }
        )
        if job.label_field and len(labels) < MAX_LABELS:
            text = feature[job.label_field]
            if text not in (None, ""):
                labels.append([*_label_point(geometry), str(text)])
    collection = {"type": "FeatureCollection", "features": features}
    return json.dumps(collection, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), labels


def _plain(value):
    """A value JSON can hold. NULLs and dates from QGIS become simple text."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "isNull") and value.isNull():
        return None
    return str(value)
