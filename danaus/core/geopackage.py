# SPDX-License-Identifier: GPL-2.0-or-later
"""Save layers into a GeoPackage without ever replacing what is already in it."""

from __future__ import annotations

from pathlib import Path

from qgis.core import QgsProject, QgsVectorFileWriter, QgsVectorLayer


def layer_names(path: str) -> list:
    """The layers in a file, or an empty list if it can't be read."""
    probe = QgsVectorLayer(str(path), "probe", "ogr")
    if not probe.isValid():
        return []
    return [s.split("!!::!!")[1] for s in probe.dataProvider().subLayers()]


def save(layer: QgsVectorLayer, name: str, path: str) -> QgsVectorLayer:
    """Add the layer to the file under a free name, and open it from there. Raises OSError."""
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "GPKG"
    taken = {n.lower() for n in layer_names(path)} if Path(path).exists() else set()
    table, n = name, 2
    while table.lower() in taken:
        table, n = f"{name} {n}", n + 1
    options.layerName = table
    if any(f.name().lower() == "fid" for f in layer.fields()):
        options.layerOptions = ["FID=gpkg_fid"]  # the survey has its own column called fid
    if taken:
        options.actionOnExistingFile = (
            QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer)
    elif Path(path).exists():
        raise OSError(f"{Path(path).name} exists, but isn't a GeoPackage Danaus can add to.")
    error, message, *_rest = QgsVectorFileWriter.writeAsVectorFormatV3(
        layer, str(path), QgsProject.instance().transformContext(), options)
    if error != QgsVectorFileWriter.WriterError.NoError:
        raise OSError(message or "The layer couldn't be saved.")
    saved = QgsVectorLayer(f"{path}|layername={table}", table, "ogr")
    if not saved.isValid():
        raise OSError("The layer was saved but couldn't be opened again.")
    return saved
