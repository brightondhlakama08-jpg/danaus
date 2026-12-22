# SPDX-License-Identifier: GPL-2.0-or-later
"""Measure built-in driver metrics inside each chapter's extent.

prepare() runs on the main thread and takes thread-safe copies of what it needs.
measure() can then run in a background task. All geometry stays on this computer.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCoordinateTransformContext,
    QgsDistanceArea,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRasterBandStats,
    QgsRasterLayer,
    QgsRectangle,
    QgsSpatialIndex,
    QgsVectorLayer,
    QgsVectorLayerFeatureSource,
    QgsWkbTypes,
)

# id: (label, unit, what it reads)
FIELD_MEAN = "field_mean"
DENSITY = "density"
SHARE = "share"
PROXIMITY = "proximity"
ROUTE_DISTANCE = "route_distance"
SPEED = "speed"
RASTER_MEAN = "raster_mean"
RELIEF = "relief"
SLOPE = "slope"
CHANGE = "change"
EVENTS = "events"

METRICS = {
    FIELD_MEAN: ("Mean of a field, such as a risk class", "", "vector"),
    DENSITY: ("Features per km²", "per km²", "vector"),
    SHARE: ("Share of the view covered, such as water or green cover", "%", "polygon"),
    PROXIMITY: ("Distance to the nearest feature", "km", "vector"),
    ROUTE_DISTANCE: ("Distance travelled along a route", "km", "line"),
    SPEED: ("Average speed on a route made from points, stops included", "km/h", "line"),
    RASTER_MEAN: ("Mean raster value, such as elevation or a water index", "", "raster"),
    RELIEF: ("Relief: highest minus lowest", "m", "raster"),
    SLOPE: ("Mean slope", "degrees", "raster"),
    CHANGE: ("Change between two layers", "", "two layers"),
    EVENTS: ("Count of events", "events", "vector"),
}

# Set by flow/journeys.py, which can't be imported here without a loop.
JOURNEY_KEY = "danaus/journey"

SLOPE_GRID = 48  # samples per side when estimating slope
MAX_FEATURES = 500_000
WGS84 = "EPSG:4326"


@dataclass
class Source:
    """A thread-safe copy of a layer."""

    name: str
    crs: QgsCoordinateReferenceSystem
    vector: object = None
    raster: object = None
    field_names: tuple = ()
    timed: bool = False  # a journey, whose M values are clock seconds


def is_journey(layer) -> bool:
    return bool(layer.customProperty(JOURNEY_KEY)) and QgsWkbTypes.hasM(layer.wkbType())


def _copy_layer(layer) -> Source | None:
    if isinstance(layer, QgsVectorLayer):
        return Source(
            layer.name(),
            layer.crs(),
            vector=QgsVectorLayerFeatureSource(layer),
            field_names=tuple(f.name() for f in layer.fields()),
            timed=is_journey(layer),
        )
    if isinstance(layer, QgsRasterLayer):
        return Source(layer.name(), layer.crs(), raster=layer.dataProvider().clone())
    return None


@dataclass
class Prepared:
    jobs: list  # (driver, source, second source)
    chapters: list  # (chapter id, QgsRectangle, crs)
    context: QgsCoordinateTransformContext


def prepare(story, project: QgsProject | None = None) -> Prepared:
    """Call on the main thread."""
    project = project or QgsProject.instance()
    jobs = []
    for driver in story.drivers:
        layer = project.mapLayer(driver.layer_id)
        if layer is None:
            continue
        second = project.mapLayer(driver.params.get("layer_after", ""))
        jobs.append((driver, _copy_layer(layer), _copy_layer(second) if second else None))
    chapters = [
        (
            c.id,
            QgsRectangle(c.view.xmin, c.view.ymin, c.view.xmax, c.view.ymax),
            QgsCoordinateReferenceSystem(c.view.crs),
        )
        for c in story.chapters
        if c.view.is_set
    ]
    return Prepared(jobs, chapters, project.transformContext())


def _extent_in(rect, crs, target, context):
    if crs == target:
        return QgsRectangle(rect)
    return QgsCoordinateTransform(crs, target, context).transformBoundingBox(rect)


def _area_km2(rect, crs, context) -> float:
    calc = QgsDistanceArea()
    calc.setSourceCrs(crs, context)
    calc.setEllipsoid("WGS84")
    square_m = calc.measureArea(QgsGeometry.fromRect(rect))
    return calc.convertAreaMeasurement(square_m, _square_km())


def _square_km():
    from qgis.core import Qgis, QgsUnitTypes

    if hasattr(Qgis, "AreaUnit"):
        return Qgis.AreaUnit.SquareKilometers
    return QgsUnitTypes.AreaSquareKilometers


def _features(source: Source, rect, *fields_wanted):
    request = QgsFeatureRequest().setFilterRect(rect)
    request.setLimit(MAX_FEATURES)
    if fields_wanted:
        names = list(source.field_names)
        request.setSubsetOfAttributes([names.index(f) for f in fields_wanted if f in names])
    return source.vector.getFeatures(request)


def field_mean(source, rect, field_name):
    numbers = [
        float(f[field_name])
        for f in _features(source, rect, field_name)
        if isinstance(f[field_name], (int, float)) and not isinstance(f[field_name], bool)
    ]
    return sum(numbers) / len(numbers) if numbers else None


def count_in(source, rect) -> int:
    return sum(1 for f in _features(source, rect) if f.hasGeometry())


def covered_share(source, rect) -> float:
    """Percent of rect covered by polygons, measured in the layer's own CRS."""
    frame = QgsGeometry.fromRect(rect)
    pieces = [
        f.geometry().intersection(frame)
        for f in _features(source, rect)
        if f.hasGeometry() and f.geometry().intersects(frame)
    ]
    pieces = [p for p in pieces if not p.isEmpty()]
    if not pieces:
        return 0.0
    merged = QgsGeometry.unaryUnion(pieces)
    return round(100.0 * merged.area() / frame.area(), 3)


def _distance_km(a, b, crs, context) -> float:
    calc = QgsDistanceArea()
    calc.setSourceCrs(crs, context)
    calc.setEllipsoid("WGS84")
    metres = calc.measureLine(a, b)
    return metres / 1000.0


def nearest_km(source, centre, context):
    index = QgsSpatialIndex()
    geometries = {}
    for feature in source.vector.getFeatures(QgsFeatureRequest().setLimit(MAX_FEATURES)):
        if feature.hasGeometry():
            index.addFeature(feature)
            geometries[feature.id()] = feature.geometry()
    if not geometries:
        return None
    best = None
    for fid in index.nearestNeighbor(centre, 5):
        point = geometries[fid].nearestPoint(QgsGeometry.fromPointXY(centre)).asPoint()
        km = _distance_km(centre, QgsPointXY(point), source.crs, context)
        best = km if best is None else min(best, km)
    return round(best, 3)


def along_route_km(source, centre, context):
    """Distance from the start of the longest route to the point nearest the chapter."""
    route = None
    for feature in source.vector.getFeatures(QgsFeatureRequest().setLimit(MAX_FEATURES)):
        geometry = feature.geometry()
        if geometry and not geometry.isEmpty() and (
            route is None or geometry.length() > route.length()
        ):
            route = geometry
    if route is None:
        return None
    along = route.lineLocatePoint(QgsGeometry.fromPointXY(centre))
    if along < 0:
        return None
    return round(
        _distance_km(
            QgsPointXY(route.interpolate(0).asPoint()),
            QgsPointXY(route.interpolate(along).asPoint()),
            source.crs,
            context,
        ),
        3,
    )


def average_speed(source, rect, context):
    """Kilometres an hour over the pieces of the journeys inside the view."""
    if not source.timed:
        return None
    km = hours = 0.0
    for feature in _features(source, rect):
        for part in feature.geometry().constParts():
            points = list(part.vertices())
            for a, b in zip(points, points[1:]):
                a_xy, b_xy = QgsPointXY(a), QgsPointXY(b)
                if rect.contains(a_xy) and rect.contains(b_xy) and b.m() > a.m():
                    km += _distance_km(a_xy, b_xy, source.crs, context)
                    hours += (b.m() - a.m()) / 3600
    return round(km / hours, 1) if hours else None


def raster_stats(source, rect):
    stats = source.raster.bandStatistics(
        1, QgsRasterBandStats.Stats.All, rect, 250_000
    )
    if not stats.elementCount:
        return None
    return stats


def mean_slope(source, rect, context):
    """Mean slope in degrees, from a grid of samples across the extent."""
    block = source.raster.block(1, rect, SLOPE_GRID, SLOPE_GRID)
    if not block.isValid():
        return None
    step_x = _distance_km(
        QgsPointXY(rect.xMinimum(), rect.center().y()),
        QgsPointXY(rect.xMaximum(), rect.center().y()),
        source.crs,
        context,
    ) * 1000 / SLOPE_GRID
    step_y = _distance_km(
        QgsPointXY(rect.center().x(), rect.yMinimum()),
        QgsPointXY(rect.center().x(), rect.yMaximum()),
        source.crs,
        context,
    ) * 1000 / SLOPE_GRID
    slopes = []
    for row in range(SLOPE_GRID - 1):
        for col in range(SLOPE_GRID - 1):
            z = block.value(row, col)
            zx = block.value(row, col + 1)
            zy = block.value(row + 1, col)
            if any(block.isNoData(r, c) for r, c in ((row, col), (row, col + 1), (row + 1, col))):
                continue
            slopes.append(math.degrees(math.atan(math.hypot((zx - z) / step_x, (zy - z) / step_y))))
    return round(sum(slopes) / len(slopes), 3) if slopes else None


def _vector_area_km2(source, rect, context) -> float:
    return covered_share(source, rect) / 100.0 * _area_km2(rect, source.crs, context)


def measure_one(driver, source, second, rect, crs, context) -> tuple:
    """Return (value, unit) for one driver in one extent."""
    metric = driver.metric
    local = _extent_in(rect, crs, source.crs, context)
    centre = local.center()
    if metric == FIELD_MEAN:
        return field_mean(source, local, driver.field_name), driver.unit
    if metric == DENSITY:
        return round(count_in(source, local) / _area_km2(local, source.crs, context), 3), "per km²"
    if metric == EVENTS:
        return count_in(source, local), "events"
    if metric == SHARE:
        return covered_share(source, local), "%"
    if metric == PROXIMITY:
        return nearest_km(source, centre, context), "km"
    if metric == ROUTE_DISTANCE:
        return along_route_km(source, centre, context), "km"
    if metric == SPEED:
        return average_speed(source, local, context), "km/h"
    if metric == RASTER_MEAN:
        stats = raster_stats(source, local)
        return (round(stats.mean, 3) if stats else None), driver.unit
    if metric == RELIEF:
        stats = raster_stats(source, local)
        return (round(stats.maximumValue - stats.minimumValue, 3) if stats else None), "m"
    if metric == SLOPE:
        return mean_slope(source, local, context), "degrees"
    if metric == CHANGE and second is not None:
        return _change(driver, source, second, rect, crs, context)
    return None, driver.unit


def _change(driver, before, after, rect, crs, context) -> tuple:
    local_a = _extent_in(rect, crs, before.crs, context)
    local_b = _extent_in(rect, crs, after.crs, context)
    if before.raster is not None and after.raster is not None:
        a, b = raster_stats(before, local_a), raster_stats(after, local_b)
        if not (a and b):
            return None, driver.unit
        return round(b.mean - a.mean, 4), driver.unit
    a = _vector_area_km2(before, local_a, context)
    b = _vector_area_km2(after, local_b, context)
    return round(b - a, 4), "km²"


def measure(prepared: Prepared, feedback=None) -> dict:
    """{driver_id: {chapter_id: (value, unit, source name)}}. Safe in a background task."""
    out = {}
    total = max(1, len(prepared.jobs) * len(prepared.chapters))
    done = 0
    for driver, source, second in prepared.jobs:
        results = out.setdefault(driver.id, {})
        if source is None:
            continue
        for chapter_id, rect, crs in prepared.chapters:
            if feedback is not None and feedback.isCanceled():
                return out
            value, unit = measure_one(driver, source, second, rect, crs, prepared.context)
            results[chapter_id] = (value, unit, source.name)
            done += 1
            if feedback is not None:
                feedback.setProgress(100 * done / total)
    return out
