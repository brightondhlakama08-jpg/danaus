# SPDX-License-Identifier: GPL-2.0-or-later
"""Read a survey from KoboToolbox, ODK Central or QField, keeping every row.

QGIS's own CSV import leaves out rows with no location, which are the rows someone
needs to fix. Here they stay, and nothing is ever written back to the original file.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QMetaType, QVariant

from .. import roles
from ..core import geopackage
from .coords import number, usable

WGS84 = "EPSG:4326"
IMAGE = re.compile(r"\.(jpe?g|png|webp|heic|heif|gif|bmp|tiff?)$", re.IGNORECASE)
ID_COLUMNS = ("_uuid", "instanceid", "uuid", "key", "globalid")
NOT_PLACES = ("user", "username", "enumerator", "partner", "device", "collector", "file")
_COMBINED = re.compile(r"-?\d+(\.\d+)?( -?\d+(\.\d+)?){1,3}")
_WHOLE = re.compile(r"-?(0|[1-9]\d{0,17})")
_DECIMAL = re.compile(r"-?(0|[1-9]\d*)\.\d+")


class SurveyError(Exception):
    """The file can't be read. The message is a sentence for the user."""


@dataclass
class Location:
    """Where the coordinates are kept. A survey can ask for more than one."""

    name: str
    lat: int = -1  # column positions; -1 if there is none
    lon: int = -1
    both: int = -1  # "latitude longitude altitude precision" in one column


@dataclass
class Row:
    number: int  # the survey's own _index, or the row's position
    values: list
    lat: float | None = None
    lon: float | None = None


@dataclass
class Survey:
    path: str
    name: str
    columns: list
    rows: list
    locations: list = field(default_factory=list)
    location: int = 0
    kinds: dict = field(default_factory=dict)  # column: QgsField, for layers that have types

    def column(self, *names) -> int:
        """The first column with one of these names, whatever group it is in. -1 if none."""
        short = [re.split(r"[/]|-(?=[^-]*$)", c)[-1].lower() for c in self.columns]
        full = [c.lower() for c in self.columns]
        for name in names:
            for found in (full, short):
                if name in found:
                    return found.index(name)
        return -1

    @property
    def id_column(self) -> int:
        return self.column(*ID_COLUMNS)

    @property
    def name_columns(self) -> list:
        """Columns that name the place, not the person who went there."""
        return [i for i, c in enumerate(self.columns)
                if roles._has(re.sub(r"name$", " name", c.lower()), ("name", "title"))
                and not roles._has(re.sub(r"name$", " name", c.lower()), NOT_PLACES)]

    def label(self, row: Row) -> str:
        """What this row calls itself."""
        return next((str(row.values[i]) for i in self.name_columns if row.values[i]), "")

    def use_location(self, index: int) -> None:
        """Read coordinates from one of the survey's location questions."""
        self.location = index
        if not self.locations:
            return  # a layer with its own points
        place = self.locations[index]
        for row in self.rows:
            row.lat = number(row.values[place.lat]) if place.lat >= 0 else None
            row.lon = number(row.values[place.lon]) if place.lon >= 0 else None
            if (row.lat is None or row.lon is None) and place.both >= 0:
                parts = str(row.values[place.both] or "").split()
                pair = [number(p) for p in parts[:2]]
                if len(pair) == 2 and None not in pair:
                    row.lat, row.lon = pair

    def place(self, row: Row, lat: float, lon: float) -> None:
        """Move a row, and keep its own coordinate columns true."""
        row.lat, row.lon = lat, lon
        if not self.locations:
            return
        columns = self.locations[self.location]
        if columns.lat >= 0:
            row.values[columns.lat] = f"{lat:.6f}"
        if columns.lon >= 0:
            row.values[columns.lon] = f"{lon:.6f}"
        if columns.both >= 0:
            rest = str(row.values[columns.both] or "").split()[2:]
            row.values[columns.both] = " ".join([f"{lat:.6f}", f"{lon:.6f}", *rest])


def read(path: str, table: str = "") -> Survey:
    """Open a CSV or a GeoPackage. Raises SurveyError."""
    file = Path(path)
    if not file.is_file():
        raise SurveyError("That file doesn't exist.")
    kind = file.suffix.lower()
    if kind in (".csv", ".tsv", ".txt"):
        return _read_csv(file)
    if kind == ".gpkg":
        return _read_layer(file, table)
    if kind in (".xlsx", ".xls"):
        raise SurveyError("This is a spreadsheet. Export the survey again as CSV.")
    raise SurveyError("Choose a CSV file, or a GeoPackage from QField.")


def tables(path: str) -> list:
    """The point layers in a GeoPackage."""
    out = []
    for name in geopackage.layer_names(path):
        layer = QgsVectorLayer(f"{path}|layername={name}", name, "ogr")
        if layer.isValid() and roles._geometry(layer) == "point":
            out.append(name)
    return out


# CSV ----------------------------------------------------------------------------------------

def _read_csv(file: Path) -> Survey:
    raw = file.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    header = text.partition("\n")[0]
    delimiter = max(",;\t", key=header.count)
    csv.field_size_limit(10_000_000)
    try:
        lines = [line for line in csv.reader(text.splitlines(keepends=True), delimiter=delimiter)
                 if any(cell.strip() for cell in line)]
    except csv.Error as exc:
        raise SurveyError("This file isn't a CSV that can be read.") from exc
    if len(lines) < 2:
        raise SurveyError("This file has no rows.")
    columns = _unique(lines[0])
    width = len(columns)
    survey = Survey(str(file), file.stem, columns, [
        Row(n, [cell.strip() for cell in (line + [""] * width)[:width]])
        for n, line in enumerate(lines[1:], 1)])
    survey.locations = _locations(survey)
    if not survey.locations:
        raise SurveyError(
            "There are no location columns. Look for names ending in _latitude and "
            "_longitude, and export the survey again if they are missing.")
    index = survey.column("_index")
    numbers = [str(r.values[index]) for r in survey.rows] if index >= 0 else []
    if numbers and all(n.isdigit() for n in numbers) and len(set(numbers)) == len(numbers):
        for row, n in zip(survey.rows, numbers):
            row.number = int(n)
    survey.use_location(0)
    return survey


def _unique(names: list) -> list:
    """Column names a GeoPackage accepts: none empty, none the same but for capitals."""
    out, seen = [], set()
    for n, name in enumerate(names, 1):
        base = name.strip() or f"column_{n}"
        candidate, extra = base, 2
        while candidate.lower() in seen:
            candidate, extra = f"{base}_{extra}", extra + 1
        seen.add(candidate.lower())
        out.append(candidate)
    return out


def _stem(name: str) -> str:
    return re.sub(r"(^|/)_", r"\1", name).strip("_-. /")


def _locations(survey: Survey) -> list:
    names = [c.lower() for c in survey.columns]
    found = {}
    for lat_word, lon_words in (("latitude", ("longitude",)), ("lat", ("lon", "lng", "long"))):
        for i, name in enumerate(names):
            if name != lat_word and not re.search(rf"[_\-./ ]{lat_word}$", name):
                continue
            start = name[: -len(lat_word)]
            j = next((names.index(start + w) for w in lon_words if start + w in names), -1)
            if j >= 0:
                stem = _stem(start)
                found.setdefault(stem, Location(stem or "location", i, j))
    for i, name in enumerate(names):
        values = [str(r.values[i]) for r in survey.rows if r.values[i]]
        if values and all(_COMBINED.fullmatch(v) for v in values[:50]):
            stem = _stem(name)
            if stem in found:
                found[stem].both = i
            elif roles._has(name, ("gps", "location", "geopoint", "point", "coordinates")):
                found[stem] = Location(stem, both=i)
    used = {k: sum(bool(str(r.values[p.lat if p.lat >= 0 else p.both]).strip())
                   for r in survey.rows) for k, p in found.items()}
    return [found[k] for k in sorted(found, key=lambda k: -used[k])]


# GeoPackage ---------------------------------------------------------------------------------

def _read_layer(file: Path, table: str) -> Survey:
    names = tables(str(file))
    if not names:
        raise SurveyError("There is no layer of points in this GeoPackage.")
    table = table if table in names else names[0]
    layer = QgsVectorLayer(f"{file}|layername={table}", table, "ogr")
    wanted = [i for i in range(layer.fields().count())
              if i not in layer.dataProvider().pkAttributeIndexes()]
    fields = [layer.fields().at(i) for i in wanted]
    to_wgs84 = QgsCoordinateTransform(
        layer.crs(), QgsCoordinateReferenceSystem(WGS84), QgsProject.instance())
    survey = Survey(str(file), table, [f.name() for f in fields], [],
                    kinds={f.name(): QgsField(f) for f in fields})
    for n, feature in enumerate(layer.getFeatures(), 1):
        row = Row(n, [_plain(feature[i]) for i in wanted])
        if feature.hasGeometry() and not feature.geometry().isEmpty():
            try:
                point = to_wgs84.transform(feature.geometry().centroid().asPoint())
                row.lat, row.lon = point.y(), point.x()
            except QgsCsException:
                pass  # shown as a row with no location
        survey.rows.append(row)
    if not survey.rows:
        raise SurveyError("This layer has no rows.")
    return survey


def _plain(value):
    if value is None or (hasattr(value, "isNull") and value.isNull()):
        return None
    return value


# Photos -------------------------------------------------------------------------------------

def photo_names(values) -> list:
    """File names of the pictures in one row, from names, paths or web addresses."""
    out = []
    for value in values:
        if not isinstance(value, str):
            continue
        name = re.split(r"[\\/]", value.strip().partition("?")[0])[-1]
        if IMAGE.search(name) and name not in out:
            out.append(name)
    return out


# The clean layer ----------------------------------------------------------------------------

def _type(name: str):
    if Qgis.versionInt() >= 33800:
        return getattr(QMetaType.Type, name)
    return getattr(QVariant, {"QString": "String"}.get(name, name))


def _guess(values: list) -> str:
    """The type of a CSV column. Codes such as 0771 stay text, so no digit is lost."""
    texts = [str(v) for v in values if v not in ("", None)]
    if texts and all(_WHOLE.fullmatch(t) for t in texts):
        return "LongLong"
    if texts and all(_WHOLE.fullmatch(t) or _DECIMAL.fullmatch(t) for t in texts):
        return "Double"
    return "QString"


def to_layer(survey: Survey, rows: list, name: str) -> QgsVectorLayer:
    """A temporary point layer of these rows. Rows with no location have no point."""
    layer = QgsVectorLayer(f"Point?crs={WGS84}", name, "memory")
    fields, convert = [], []
    casts = {"LongLong": int, "Double": float, "QString": str}
    for i, column in enumerate(survey.columns):
        if column in survey.kinds:
            fields.append(survey.kinds[column])
            convert.append(None)
        else:
            kind = _guess([r.values[i] for r in rows])
            fields.append(QgsField(column, _type(kind)))
            convert.append(casts[kind])
    layer.dataProvider().addAttributes(fields)
    layer.updateFields()
    features = []
    for row in rows:
        feature = QgsFeature(layer.fields())
        feature.setAttributes([
            None if value in ("", None) else (cast(value) if cast else value)
            for value, cast in zip(row.values, convert)])
        if usable(row.lat, row.lon):
            feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(row.lon, row.lat)))
        features.append(feature)
    layer.dataProvider().addFeatures(features)
    layer.updateExtents()
    return layer
