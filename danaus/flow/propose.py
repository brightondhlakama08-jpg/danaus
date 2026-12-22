# SPDX-License-Identifier: GPL-2.0-or-later
"""Propose chapters from what the project already says matters.

In order: spatial bookmarks, selected features, map themes, then a split of the
extent into parts that hold data. The first source with results wins.
"""

from __future__ import annotations

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeatureRequest,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)

from ..core.model import Chapter, MapView

MAX_CHAPTERS = 8
GRID = 2  # the extent splits into GRID x GRID parts


def _view(rect: QgsRectangle, crs, layers: list, theme: str = "") -> MapView:
    return MapView(
        xmin=rect.xMinimum(),
        ymin=rect.yMinimum(),
        xmax=rect.xMaximum(),
        ymax=rect.yMaximum(),
        crs=crs.authid(),
        layers=list(layers),
        theme=theme,
    )


def from_bookmarks(project, layers: list) -> list:
    chapters = []
    for bookmark in project.bookmarkManager().bookmarks():
        extent = bookmark.extent()
        rect = QgsRectangle(extent)
        chapters.append(
            Chapter(title=bookmark.name(), view=_view(rect, extent.crs(), layers))
        )
    return chapters


def from_selection(project, layer_objects: list, layers: list) -> list:
    chapters = []
    for layer in layer_objects:
        if not isinstance(layer, QgsVectorLayer) or not layer.selectedFeatureCount():
            continue
        request = QgsFeatureRequest().setFilterFids(layer.selectedFeatureIds())
        for feature in layer.getFeatures(request):
            if not feature.hasGeometry():
                continue
            rect = feature.geometry().boundingBox()
            if rect.isEmpty():
                rect.grow(0.01 if layer.crs().isGeographic() else 500)
            rect.scale(1.5)
            chapters.append(
                Chapter(
                    title=f"{layer.name()} {len(chapters) + 1}",
                    view=_view(rect, layer.crs(), layers),
                )
            )
    return chapters


def from_themes(project, full: QgsRectangle, crs) -> list:
    collection = project.mapThemeCollection()
    return [
        Chapter(
            title=name,
            view=_view(full, crs, collection.mapThemeVisibleLayerIds(name), theme=name),
        )
        for name in collection.mapThemes()
    ]


def combined_extent(project, layer_objects: list, crs) -> QgsRectangle:
    full = QgsRectangle()  # null until something is added to it
    context = project.transformContext()
    for layer in layer_objects:
        extent = layer.extent()
        if extent.isEmpty() and extent.isNull():
            continue
        if layer.crs() != crs:
            extent = QgsCoordinateTransform(layer.crs(), crs, context).transformBoundingBox(extent)
        full.combineExtentWith(extent)
    return full


def from_split(project, layer_objects: list, full: QgsRectangle, crs, layers: list) -> list:
    """An overview, then each part of the extent that holds features."""
    if full.isNull() or full.isEmpty():
        return []
    chapters = [Chapter(title="Overview", view=_view(full, crs, layers))]
    step_x, step_y = full.width() / GRID, full.height() / GRID
    context = project.transformContext()
    for row in range(GRID):
        for col in range(GRID):
            cell = QgsRectangle(
                full.xMinimum() + col * step_x,
                full.yMaximum() - (row + 1) * step_y,
                full.xMinimum() + (col + 1) * step_x,
                full.yMaximum() - row * step_y,
            )
            if _has_data(layer_objects, cell, crs, context):
                chapters.append(
                    Chapter(title=f"Area {len(chapters)}", view=_view(cell, crs, layers))
                )
    return chapters


def _has_data(layer_objects, cell, crs, context) -> bool:
    for layer in layer_objects:
        if not isinstance(layer, QgsVectorLayer):
            return True  # a raster covers its whole extent
        local = cell
        if layer.crs() != crs:
            local = QgsCoordinateTransform(crs, layer.crs(), context).transformBoundingBox(cell)
        request = QgsFeatureRequest().setFilterRect(local).setLimit(1)
        if next(layer.getFeatures(request), None) is not None:
            return True
    return False


def propose(project: QgsProject, layer_ids: list, crs=None) -> tuple:
    """Return (chapters, source name) for the chosen layers."""
    crs = crs or project.crs()
    if not crs.isValid():
        crs = QgsCoordinateReferenceSystem("EPSG:4326")
    objects = [project.mapLayer(i) for i in layer_ids if project.mapLayer(i) is not None]
    chapters = from_bookmarks(project, layer_ids)
    if chapters:
        return chapters[:MAX_CHAPTERS], "bookmarks"
    chapters = from_selection(project, objects, layer_ids)
    if chapters:
        return chapters[:MAX_CHAPTERS], "selected features"
    full = combined_extent(project, objects, crs)
    chapters = from_themes(project, full, crs)
    if chapters:
        return chapters[:MAX_CHAPTERS], "map themes"
    return from_split(project, objects, full, crs, layer_ids)[:MAX_CHAPTERS], "a split of the map"


# Names that suggest what a layer measures: (words, metric, effect, label).
DRIVER_HINTS = (
    (("flood", "hazard", "fire", "incident", "battle", "risk"), "density", "tense"),
    (("wetland", "water", "lake", "river", "forest", "green", "park"), "share", "hopeful"),
    (("building", "built", "settlement", "urban"), "density", "tense"),
)


def suggest_drivers(project, layer_ids: list) -> list:
    """Suggest drivers from layer names. The user checks them before any mood is worked out."""
    from ..core.model import Driver

    out = []
    for layer_id in layer_ids:
        layer = project.mapLayer(layer_id)
        if not isinstance(layer, QgsVectorLayer):
            continue
        name = layer.name().lower()
        for words, metric, effect in DRIVER_HINTS:
            if not any(w in name for w in words):
                continue
            is_polygon = layer.geometryType() == _polygon()
            chosen = metric if metric != "share" or is_polygon else "density"
            out.append(Driver(metric=chosen, label=layer.name(), layer_id=layer_id, effect=effect))
            break
    return out


def _polygon():
    from qgis.core import Qgis, QgsWkbTypes

    if hasattr(Qgis, "GeometryType"):
        return Qgis.GeometryType.Polygon
    return QgsWkbTypes.PolygonGeometry
