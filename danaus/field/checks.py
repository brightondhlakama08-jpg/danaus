# SPDX-License-Identifier: GPL-2.0-or-later
"""Checks for field data, and fixes that are safe to make with one click.

Fixes only change the copy held here. Removed rows are remembered with the reason, and
every fix can be undone until the clean layer is saved.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
)

from .coords import usable
from .survey import WGS84, Survey

SWAPPED = "swapped"
MISSING = "missing"
DUPLICATE = "duplicate"
TEST = "test"
OUTSIDE = "outside"
KINDS = (MISSING, SWAPPED, DUPLICATE, TEST, OUTSIDE)
FIXABLE = (SWAPPED, DUPLICATE, TEST)
BY_HAND = "by hand"

# "TEST please ignore", "test_2", "Testing": yes. "Contest hall", "Testament": no.
_TEST = re.compile(r"(?<![^\W_])(test(s|ed|ing|er)?)(?![^\W\d_])", re.IGNORECASE)
_FAR = 1.0  # degrees from the other points before a swap is suspected without a boundary


@dataclass
class Finding:
    kind: str
    rows: list = field(default_factory=list)  # positions in survey.rows
    checked: bool = True  # False when the survey or map lacks what this check needs

    @property
    def ok(self) -> bool:
        return self.checked and not self.rows


def boundary_shape(layer) -> QgsGeometry | None:
    """All of a boundary layer's areas as one shape in latitude and longitude."""
    if layer is None:
        return None
    change = QgsCoordinateTransform(
        layer.crs(), QgsCoordinateReferenceSystem(WGS84), QgsProject.instance())
    shapes = []
    for feature in layer.getFeatures():
        if not feature.hasGeometry():
            continue
        shape = QgsGeometry(feature.geometry())
        try:
            shape.transform(change)
        except QgsCsException:
            continue
        shapes.append(shape if shape.isGeosValid() else shape.makeValid())
    whole = QgsGeometry.unaryUnion(shapes) if shapes else None
    return whole if whole is not None and not whole.isEmpty() else None


class Cleaner:
    """A survey, what is wrong with it, and what has been done about it."""

    def __init__(self, survey: Survey, boundary=None):
        self.survey = survey
        self.removed = {}  # position: why
        self.kept = set()  # (check, position) the user has looked at and accepted
        self._undo = []
        self._area = None
        self.set_boundary(boundary)

    def set_boundary(self, layer) -> None:
        shape = boundary_shape(layer)
        self._area = None
        if shape is not None:
            self._area = QgsGeometry.createGeometryEngine(shape.constGet())
            self._area.prepareGeometry()

    # Looking ---------------------------------------------------------------------------

    def inside(self, lat: float, lon: float) -> bool | None:
        """Whether a place is in the boundary. None when there is no boundary."""
        if self._area is None:
            return None
        point = QgsGeometry.fromPointXY(QgsPointXY(lon, lat))
        return self._area.intersects(point.constGet())

    def active(self) -> list:
        return [i for i in range(len(self.survey.rows)) if i not in self.removed]

    def clean_rows(self) -> list:
        return [self.survey.rows[i] for i in self.active()]

    def findings(self) -> list:
        """One finding for each check, in the order they are best fixed."""
        rows = self.survey.rows
        active = self.active()
        swapped = self._swapped(active)
        missing = [i for i in active
                   if i not in swapped and not usable(rows[i].lat, rows[i].lon)]
        repeats, has_id = self._repeats(active)
        names = self.survey.name_columns
        tests = [i for i in active
                 if any(_TEST.search(str(rows[i].values[c] or "")) for c in names)]
        settled = {*swapped, *missing, *(i for i in tests if (TEST, i) not in self.kept)}
        outside = [i for i in active if i not in settled
                   and self.inside(rows[i].lat, rows[i].lon) is False]
        found = {
            MISSING: Finding(MISSING, missing),
            SWAPPED: Finding(SWAPPED, swapped),
            DUPLICATE: Finding(DUPLICATE, repeats, has_id),
            TEST: Finding(TEST, tests, bool(names)),
            OUTSIDE: Finding(OUTSIDE, outside, self._area is not None),
        }
        for finding in found.values():
            finding.rows = [i for i in finding.rows if (finding.kind, i) not in self.kept]
        return [found[k] for k in KINDS]

    def _swapped(self, active: list) -> list:
        """Rows that make sense only with latitude and longitude the other way round."""
        rows = self.survey.rows
        places = [(rows[i].lat, rows[i].lon) for i in active if usable(rows[i].lat, rows[i].lon)]
        middle = None
        if len(places) >= 3:
            middle = tuple(sorted(p[axis] for p in places)[len(places) // 2] for axis in (0, 1))
        out = []
        for i in active:
            lat, lon = rows[i].lat, rows[i].lon
            if lat is None or lon is None or not usable(lon, lat):
                continue
            if self._area is not None and self.inside(lat, lon):
                continue
            if self._area is not None and self.inside(lon, lat):
                out.append(i)
            elif middle:
                now = math.dist((lat, lon), middle)
                if now > _FAR and math.dist((lon, lat), middle) < now / 5:
                    out.append(i)
            elif not usable(lat, lon):
                out.append(i)
        return out

    def _repeats(self, active: list) -> tuple:
        column = self.survey.id_column
        if column < 0:
            return [], False
        seen, out = set(), []
        for i in active:
            key = str(self.survey.rows[i].values[column] or "").strip()
            if key and key in seen:
                out.append(i)
            seen.add(key)
        return out, True

    # Fixing ----------------------------------------------------------------------------

    def _remember(self) -> None:
        self._undo.append((
            [(r.lat, r.lon, list(r.values)) for r in self.survey.rows],
            dict(self.removed), set(self.kept)))

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    def undo(self) -> None:
        if not self._undo:
            return
        places, self.removed, self.kept = self._undo.pop()
        for row, (lat, lon, values) in zip(self.survey.rows, places):
            row.lat, row.lon, row.values = lat, lon, values

    def fix(self, kind: str) -> int:
        """Make the one-click fix for a check. Returns how many rows changed."""
        if kind not in FIXABLE:
            raise ValueError(kind)
        rows = next(f.rows for f in self.findings() if f.kind == kind)
        if not rows:
            return 0
        self._remember()
        for i in rows:
            if kind == SWAPPED:
                row = self.survey.rows[i]
                self.survey.place(row, row.lon, row.lat)
            else:
                self.removed[i] = kind
        return len(rows)

    def set_location(self, position: int, lat: float, lon: float) -> None:
        self._remember()
        self.survey.place(self.survey.rows[position], lat, lon)

    def remove(self, position: int) -> None:
        self._remember()
        self.removed[position] = BY_HAND

    def keep(self, position: int) -> None:
        """The user has checked this row and it is right."""
        kinds = [f.kind for f in self.findings() if position in f.rows]
        if kinds:
            self._remember()
            self.kept.update((k, position) for k in kinds)
