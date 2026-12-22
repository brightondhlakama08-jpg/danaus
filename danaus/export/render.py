# SPDX-License-Identifier: GPL-2.0-or-later
"""Render chapter maps with QGIS, at 2x, so they look exactly as they do in QGIS."""

from __future__ import annotations

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsMapRendererParallelJob,
    QgsMapSettings,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsSymbolLayerUtils,
)
from qgis.PyQt.QtCore import QObject, QSize, pyqtSignal
from qgis.PyQt.QtGui import QColor

from .assets import image_bytes

# Logical size 800x500, doubled for sharp screens.
WIDTH, HEIGHT = 1600, 1000
DPI = 192
LEGEND_SIZE = QSize(40, 28)


def settings_for(
    view, project=None, theme: str = "", overrides: dict | None = None
) -> QgsMapSettings:
    """Map settings for a chapter. overrides draws layers in styles the project doesn't have.

    A QGIS map theme keeps its own recorded styles, as it does when published.
    """
    project = project or QgsProject.instance()
    settings = QgsMapSettings()
    collection = project.mapThemeCollection()
    if theme and collection.hasMapTheme(theme):
        settings.setLayers(collection.mapThemeVisibleLayers(theme))
        settings.setLayerStyleOverrides(collection.mapThemeStyleOverrides(theme))
    else:
        layers = [project.mapLayer(i) for i in view.layers]
        settings.setLayers([layer for layer in layers if layer is not None])
        if overrides:
            settings.setLayerStyleOverrides(overrides)
    settings.setDestinationCrs(QgsCoordinateReferenceSystem(view.crs))
    settings.setTransformContext(project.transformContext())
    settings.setOutputSize(QSize(WIDTH, HEIGHT))
    settings.setOutputDpi(DPI)
    settings.setRotation(view.rotation)
    settings.setBackgroundColor(QColor("#FFFFFF"))
    settings.setFlag(QgsMapSettings.Flag.Antialiasing, True)
    settings.setExtent(QgsRectangle(view.xmin, view.ymin, view.xmax, view.ymax))
    return settings


def visible_layers(view, project) -> list:
    """The layers a chapter's map shows, from its map theme if it has one."""
    return list(settings_for(view, project, view.theme).layers())


def picture_shares(view, project, parts: list) -> list:
    """Longitude and latitude as shares of the picture's width and height."""
    settings = settings_for(view, project)
    to_pixel = settings.mapToPixel()
    transform = QgsCoordinateTransform(
        QgsCoordinateReferenceSystem("EPSG:4326"), settings.destinationCrs(), project)
    out = []
    for part in parts:
        shares = []
        for x, y, *_time in part:
            spot = to_pixel.transform(transform.transform(QgsPointXY(x, y)))
            shares.append([round(spot.x() / WIDTH, 4), round(spot.y() / HEIGHT, 4)])
        out.append(shares)
    return out


class RenderQueue(QObject):
    """Render a list of jobs one at a time, without blocking QGIS."""

    rendered = pyqtSignal(str, bytes)  # key, JPEG bytes
    finished = pyqtSignal()

    def __init__(self, jobs: list, parent=None):
        """jobs is a list of (key, QgsMapSettings)."""
        super().__init__(parent)
        self.jobs = list(jobs)
        self.job = None
        self.key = ""
        self.cancelled = False

    def start(self) -> None:
        if self.cancelled or not self.jobs:
            self.finished.emit()
            return
        self.key, settings = self.jobs.pop(0)
        self.job = QgsMapRendererParallelJob(settings)
        self.job.finished.connect(self._done)
        self.job.start()

    def cancel(self) -> None:
        self.cancelled = True
        self.jobs = []
        if self.job is not None:
            self.job.cancel()

    def _done(self) -> None:
        image = self.job.renderedImage()
        self.job = None
        if not self.cancelled:
            self.rendered.emit(self.key, image_bytes(image))
        self.start()


def legend_items(layer) -> list:
    """(label, PNG bytes) for each class in a vector layer's symbology."""
    renderer = layer.renderer() if hasattr(layer, "renderer") else None
    if renderer is None:
        return []
    items = []
    for item in renderer.legendSymbolItems():
        symbol = item.symbol()
        if symbol is None:
            continue
        pixmap = QgsSymbolLayerUtils.symbolPreviewPixmap(symbol, LEGEND_SIZE)
        items.append((item.label() or layer.name(), image_bytes(pixmap.toImage(), "PNG", -1)))
    return items
