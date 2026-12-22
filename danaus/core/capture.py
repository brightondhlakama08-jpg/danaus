# SPDX-License-Identifier: GPL-2.0-or-later
"""Capture a chapter's map view from the canvas, and apply it back."""

from __future__ import annotations

from qgis.core import QgsCoordinateReferenceSystem, QgsProject, QgsRectangle

from .model import MapView


def canvas_crs(canvas) -> str:
    """The map's coordinate system. A project can have none; QGIS then draws layers in
    their own coordinates, so if they all share one system, that is the map's."""
    crs = canvas.mapSettings().destinationCrs().authid()
    if crs:
        return crs
    shared = {layer.crs().authid() for layer in canvas.layers()}
    return shared.pop() if len(shared) == 1 else ""


def capture_view(canvas, theme: str = "") -> MapView:
    """Read extent, scale, rotation and visible layers from a map canvas."""
    extent = canvas.extent()
    return MapView(
        xmin=extent.xMinimum(),
        ymin=extent.yMinimum(),
        xmax=extent.xMaximum(),
        ymax=extent.yMaximum(),
        crs=canvas_crs(canvas),
        scale=canvas.scale(),
        rotation=canvas.rotation(),
        layers=[layer.id() for layer in canvas.layers()],
        theme=theme,
    )


def map_themes(project: QgsProject | None = None) -> list:
    project = project or QgsProject.instance()
    return list(project.mapThemeCollection().mapThemes())


def apply_view(view: MapView, canvas, project: QgsProject | None = None) -> list:
    """Show a captured view on the canvas. Returns ids of layers no longer in the project."""
    project = project or QgsProject.instance()
    if view.crs:
        canvas.setDestinationCrs(QgsCoordinateReferenceSystem(view.crs))
    canvas.setRotation(view.rotation)
    canvas.setExtent(QgsRectangle(view.xmin, view.ymin, view.xmax, view.ymax))

    missing = [layer_id for layer_id in view.layers if project.mapLayer(layer_id) is None]
    root = project.layerTreeRoot()
    collection = project.mapThemeCollection()
    has_theme = bool(view.theme) and collection.hasMapTheme(view.theme)
    wanted = set(collection.mapThemeVisibleLayerIds(view.theme) if has_theme else view.layers)
    for node in root.findLayers():
        node.setItemVisibilityChecked(node.layerId() in wanted)
    canvas.refresh()
    return missing
