# SPDX-License-Identifier: GPL-2.0-or-later
"""Journeys: turn time-stamped points into a route, its stops, and what the player needs.

The ideas follow Anita Graser's Movement data in GIS series and the splitters in
MovingPandas (split at observation gaps, find stops by radius and time). This is an
independent version in plain Python and PyQGIS; no code is copied.

Times are the clock times the author's data shows. Offsets such as +02:00 are dropped,
never converted, so a 09:40 visit is always published as 09:40.
"""

from __future__ import annotations

import calendar
import math
import random
import re
import time as clock
from dataclasses import dataclass, field

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureRequest,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsLineString,
    QgsPoint,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QDate, QDateTime, QMetaType, QTime, QVariant

from .. import roles
from ..core import geopackage
from ..core.model import Chapter, MapView, TimeSetting

JOURNEY_KEY = "danaus/journey"  # set on routes made here: their M values are clock seconds
PROTECTED_KEY = "danaus/journey_protected"  # metres hidden around both ends
WGS84 = "EPSG:4326"
MAX_CHAPTERS = 12
MAX_PUBLISHED_POINTS = 1000
MAX_KMH = 150  # faster than this there and back again means a GPS error
EARTH_M = 6371008.8
ISO = re.compile(
    r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2}))?)?")


@dataclass
class Fix:
    """One observed position."""

    t: float  # clock seconds
    x: float  # longitude
    y: float  # latitude
    name: str = ""


@dataclass
class Stop:
    x: float
    y: float
    arrive: float
    leave: float
    name: str = ""
    km: float | None = None  # travelled since the journey's last stop


@dataclass
class Journey:
    name: str
    parts: list = field(default_factory=list)  # lists of Fix, split where data is missing
    stops: list = field(default_factory=list)


@dataclass
class Options:
    gap_min: float = 0  # split where no point was recorded for longer; 0 never splits
    stop_radius_m: float = 100
    stop_min: float = 30
    hide_m: float = 0  # hide at least this much around both ends


# Time ---------------------------------------------------------------------------------------

def seconds(value) -> float | None:
    """Clock seconds for a QGIS date, a date and time, or ISO text. None if it's neither."""
    if value is None or (hasattr(value, "isNull") and value.isNull()):
        return None
    if isinstance(value, QDateTime):
        d, t = value.date(), value.time()
        parts = (d.year(), d.month(), d.day(), t.hour(), t.minute(), t.second())
    elif isinstance(value, QDate):
        parts = (value.year(), value.month(), value.day(), 0, 0, 0)
    elif isinstance(value, str) and (match := ISO.match(value)):
        parts = tuple(int(p or 0) for p in match.groups())
    else:
        return None
    year, month, day, hour, minute, second = parts
    if not (1 <= month <= 12 and 1 <= day <= calendar.monthrange(year, month)[1]
            and hour < 24 and minute < 60 and second < 61):
        return None
    return float(calendar.timegm((year, month, day, hour, minute, second)))


def iso(t: float) -> str:
    return clock.strftime("%Y-%m-%dT%H:%M:%S", clock.gmtime(t))


def _qdatetime(t: float) -> QDateTime:
    now = clock.gmtime(t)
    return QDateTime(QDate(now.tm_year, now.tm_mon, now.tm_mday),
                     QTime(now.tm_hour, now.tm_min, now.tm_sec))


def time_fields(layer: QgsVectorLayer) -> list:
    """Fields that hold dates or times, by type or by what their first values look like."""
    found = []
    samples = list(layer.getFeatures(
        QgsFeatureRequest().setFlags(QgsFeatureRequest.Flag.NoGeometry).setLimit(20)))
    for item in layer.fields():
        values = [f[item.name()] for f in samples]
        values = [v for v in values if v is not None and str(v) not in ("", "NULL")]
        if values and all(seconds(v) is not None for v in values):
            found.append(item.name())
    return found


# Geometry on the sphere ----------------------------------------------------------------------

def metres(a, b) -> float:
    lat_a, lat_b = math.radians(a.y), math.radians(b.y)
    h = (math.sin((lat_b - lat_a) / 2) ** 2
         + math.cos(lat_a) * math.cos(lat_b) * math.sin(math.radians(b.x - a.x) / 2) ** 2)
    return 2 * EARTH_M * math.asin(min(1.0, math.sqrt(h)))


def length_km(fixes: list) -> float:
    return sum(metres(a, b) for a, b in zip(fixes, fixes[1:])) / 1000


# Reading, hiding, splitting ------------------------------------------------------------------

def read_fixes(layer: QgsVectorLayer, time_field: str, track_field: str = "",
               name_field: str = "", project=None) -> dict:
    """{journey name: fixes in time order}. Rows without a place or a time are skipped."""
    from qgis.core import QgsProject

    transform = QgsCoordinateTransform(
        layer.crs(), QgsCoordinateReferenceSystem(WGS84), project or QgsProject.instance())
    wanted = [n for n in (time_field, track_field, name_field) if n]
    request = QgsFeatureRequest().setSubsetOfAttributes(wanted, layer.fields())
    groups = {}
    for feature in layer.getFeatures(request):
        t = seconds(feature[time_field])
        if t is None or not feature.hasGeometry() or feature.geometry().isEmpty():
            continue
        geometry = QgsGeometry(feature.geometry())
        if transform.isValid() and not transform.isShortCircuited():
            geometry.transform(transform)
        point = geometry.centroid().asPoint()
        track = _text(feature[track_field]) if track_field else ""
        name = _text(feature[name_field]) if name_field else ""
        groups.setdefault(track, []).append(Fix(t, point.x(), point.y(), name))
    out = {}
    for track in sorted(groups):
        fixes = sorted(groups[track], key=lambda f: f.t)
        # Two places at one moment can't both be right; keep the first.
        kept = [f for i, f in enumerate(fixes) if i == 0 or f.t > fixes[i - 1].t]
        if len(kept) > 1:
            out[track] = kept
    return out


def _text(value) -> str:
    if value is None or (hasattr(value, "isNull") and value.isNull()):
        return ""
    return str(value).strip()


def _too_fast(a: Fix, b: Fix) -> bool:
    return metres(a, b) / 1000 > MAX_KMH * (b.t - a.t) / 3600


def leave_out_jumps(groups: dict) -> tuple:
    """(groups without single points nobody could have reached, how many went).

    A point goes if it is too far from its neighbours while they suit each other, so a
    real flight stays. This must come before hide_ends: a wrong first point would put the
    hidden circle in the wrong place and leave the real start showing.
    """
    out, count = {}, 0
    for name, fixes in groups.items():
        kept = list(fixes)
        i = 0
        while len(kept) > 2 and i < len(kept):
            before = kept[i - 1] if i else None
            after = kept[i + 1] if i + 1 < len(kept) else None
            if before is None:
                wrong = _too_fast(kept[0], after) and not _too_fast(after, kept[2])
            elif after is None:
                wrong = _too_fast(before, kept[i]) and not _too_fast(kept[i - 2], before)
            else:
                wrong = (_too_fast(before, kept[i]) and _too_fast(kept[i], after)
                         and not _too_fast(before, after))
            if wrong:
                del kept[i]
                count += 1
                i = max(0, i - 1)
            else:
                i += 1
        out[name] = kept
    return out, count


def hide_ends(fixes: list, distance_m: float, rng=None) -> list:
    """Drop every fix near the first and the last one, whenever it was recorded.

    A clean circle around a home points straight at its centre, so each circle is moved
    by a random amount and made larger to match. At least distance_m stays hidden.
    """
    if distance_m <= 0 or not fixes:
        return list(fixes)
    rng = rng or random.SystemRandom()
    circles = []
    for end in (fixes[0], fixes[-1]):
        angle, shift = rng.uniform(0, 2 * math.pi), rng.uniform(0, distance_m / 2)
        dy = math.degrees(shift * math.sin(angle) / EARTH_M)
        dx = math.degrees(shift * math.cos(angle) / EARTH_M) / max(
            0.01, math.cos(math.radians(end.y)))
        circles.append(Fix(0, end.x + dx, end.y + dy))
    return [f for f in fixes if all(metres(f, c) > distance_m * 1.5 for c in circles)]


def split_gaps(fixes: list, gap_min: float) -> list:
    """Cut the journey where nothing was recorded for longer than gap_min minutes."""
    parts, current = [], fixes[:1]
    for before, now in zip(fixes, fixes[1:]):
        if gap_min and now.t - before.t > gap_min * 60:
            parts.append(current)
            current = []
        current.append(now)
    parts.append(current)
    return [p for p in parts if len(p) > 1]


def suggest_gap(groups: dict) -> float:
    """Minutes. GPS logs split at an hour or more; a list of visits never splits."""
    steps = sorted(b.t - a.t for fixes in groups.values() for a, b in zip(fixes, fixes[1:]))
    if not steps:
        return 0
    median = steps[len(steps) // 2] / 60
    return 0 if median > 15 else max(60, round(median * 10))


def find_stops(fixes: list, radius_m: float, min_minutes: float) -> list:
    """Places where the journey stayed within radius_m of one point for min_minutes."""
    stops, i = [], 0
    while i < len(fixes):
        j = i
        while j + 1 < len(fixes) and metres(fixes[i], fixes[j + 1]) <= radius_m:
            j += 1
        if j > i and fixes[j].t - fixes[i].t >= min_minutes * 60:
            stay = fixes[i:j + 1]
            stops.append(Stop(
                x=sum(f.x for f in stay) / len(stay), y=sum(f.y for f in stay) / len(stay),
                arrive=stay[0].t, leave=stay[-1].t,
                name=next((f.name for f in stay if f.name), "")))
            i = j + 1
        else:
            i += 1
    return stops


def _add_distances(journey: Journey) -> None:
    """Kilometres from stop to stop along the recorded parts; gaps add nothing."""
    before = None
    for stop in journey.stops:
        if before is not None:
            total = 0.0
            for part in journey.parts:
                total += length_km([f for f in part if before.arrive <= f.t <= stop.arrive])
            stop.km = round(total, 1)
        before = stop


def build(groups: dict, options: Options, rng=None) -> list:
    """Journeys with their parts and stops. Ones hidden completely are left out."""
    journeys = []
    protect = options.hide_m > 0
    for name, fixes in groups.items():
        kept = hide_ends(fixes, options.hide_m, rng)
        # Hiding must cut the line too, or it would run straight across the hidden place.
        shown = {id(f) for f in kept}
        runs, current = [], []
        for fix in fixes:
            if id(fix) in shown:
                current.append(fix)
            elif current:
                runs.append(current)
                current = []
        if current:
            runs.append(current)
        parts = [p for run in runs for p in split_gaps(run, options.gap_min)]
        if not parts:
            continue
        number = len(journeys) + 1
        # A tracked person's name must not travel with the route.
        label = f"Journey {number}" if protect or not name else name
        journey = Journey(label, parts)
        for part in parts:
            journey.stops += find_stops(part, options.stop_radius_m, options.stop_min)
        if not journey.stops and sum(len(p) for p in parts) <= MAX_CHAPTERS:
            # A short list of visits: each place is a stop.
            journey.stops = [Stop(f.x, f.y, f.t, f.t, f.name) for p in parts for f in p]
        _add_distances(journey)
        journeys.append(journey)
    return journeys


# The route layer -----------------------------------------------------------------------------

def _kind(name: str):
    """A field type. QGIS 3.38 moved from QVariant types to QMetaType ones."""
    if Qgis.QGIS_VERSION_INT >= 33800:
        return getattr(QMetaType.Type, name)
    return getattr(QVariant, {"QString": "String", "QDateTime": "DateTime"}.get(name, name))


def _fields() -> QgsFields:
    fields = QgsFields()
    for name, kind in (("journey", "QString"), ("start", "QDateTime"), ("end", "QDateTime"),
                       ("points", "Int"), ("km", "Double"), ("minutes", "Double"),
                       ("kmh", "Double")):
        fields.append(QgsField(name, _kind(kind)))
    return fields


def route_layer(journeys: list, name: str, path: str = "", hide_m: float = 0) -> QgsVectorLayer:
    """A LineStringM layer: one line per part, with clock seconds as M. Raises OSError.

    With a path it is saved to a GeoPackage; without one it is a temporary layer.
    """
    layer = QgsVectorLayer(f"LineStringM?crs={WGS84}", name, "memory")
    layer.dataProvider().addAttributes(list(_fields()))
    layer.updateFields()
    features = []
    for journey in journeys:
        for part in journey.parts:
            feature = QgsFeature(layer.fields())
            line = QgsLineString([QgsPoint(f.x, f.y, m=f.t) for f in part])
            feature.setGeometry(QgsGeometry(line))
            km, minutes = length_km(part), (part[-1].t - part[0].t) / 60
            feature.setAttributes([
                journey.name, _qdatetime(part[0].t), _qdatetime(part[-1].t), len(part),
                round(km, 3), round(minutes, 1), round(km / (minutes / 60), 2)])
            features.append(feature)
    layer.dataProvider().addFeatures(features)
    layer.updateExtents()
    if path:
        layer = geopackage.save(layer, name, path)
    roles.set_role(layer, roles.ROUTE)
    layer.setCustomProperty(JOURNEY_KEY, True)
    if hide_m:
        layer.setCustomProperty(PROTECTED_KEY, float(hide_m))
    _set_temporal(layer)
    return layer


def _set_temporal(layer: QgsVectorLayer) -> None:
    """Let QGIS's own Temporal Controller play the journeys."""
    properties = layer.temporalProperties()
    modes = getattr(Qgis, "VectorTemporalMode", None)
    if modes is None:
        return
    properties.setMode(modes.FeatureDateTimeStartAndEndFromFields)
    properties.setStartField("start")
    properties.setEndField("end")
    properties.setIsActive(True)


# Chapters ------------------------------------------------------------------------------------

def chapters(journeys: list, layer_ids: list) -> tuple:
    """(chapters for the stops in time order, number of stops left out).

    Too many stops keep the longest ones. The text stays the author's to write.
    """
    stops = [(stop, journey) for journey in journeys for stop in journey.stops]
    longest = sorted(stops, key=lambda s: s[0].leave - s[0].arrive, reverse=True)[:MAX_CHAPTERS]
    kept = sorted(longest, key=lambda s: s[0].arrive)
    out = []
    for n, (stop, journey) in enumerate(kept, 1):
        facts = [f"Arrived {iso(stop.arrive)[11:16]}"]
        if stop.km is not None:
            facts.append(f"{stop.km:g} km from the last stop")
        out.append(Chapter(
            title=stop.name or f"Stop {n}",
            view=_view(stop, journey, layer_ids),
            time=TimeSetting(mode="date", start=iso(stop.arrive)),
            travelled_km=stop.km,
            facts=facts,
        ))
    return out, len(stops) - len(kept)


def _view(stop: Stop, journey: Journey, layer_ids: list) -> MapView:
    """The stop and the way there, from the last stop or the start, with room around it."""
    earlier = [s for s in journey.stops if s.arrive < stop.arrive]
    since = earlier[-1].arrive if earlier else journey.parts[0][0].t
    seen = [f for part in journey.parts for f in part if since <= f.t <= stop.arrive]
    xs, ys = [f.x for f in seen] + [stop.x], [f.y for f in seen] + [stop.y]
    margin = max(0.01, 0.2 * max(max(xs) - min(xs), max(ys) - min(ys)))
    return MapView(min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin,
                   WGS84, 0, 0, list(layer_ids))


# Publishing ----------------------------------------------------------------------------------

def is_journey(layer) -> bool:
    return (isinstance(layer, QgsVectorLayer) and bool(layer.customProperty(JOURNEY_KEY))
            and QgsWkbTypes.hasM(layer.wkbType()))


def published_tracks(layer: QgsVectorLayer) -> list:
    """[(name, parts)], where a part is a list of (longitude, latitude, clock seconds)."""
    names = {}
    transform = QgsCoordinateTransform(
        layer.crs(), QgsCoordinateReferenceSystem(WGS84), layer.transformContext())
    index = layer.fields().indexOf("journey")
    for feature in layer.getFeatures():
        if not feature.hasGeometry():
            continue
        geometry = QgsGeometry(feature.geometry())
        if transform.isValid() and not transform.isShortCircuited():
            geometry.transform(transform)
        name = _text(feature[index]) if index >= 0 else ""
        for part in geometry.constParts():
            points = [(v.x(), v.y(), v.m()) for v in part.vertices() if not math.isnan(v.m())]
            if len(points) > 1:
                names.setdefault(name, []).append(points)
    out = []
    for name, parts in names.items():
        parts.sort(key=lambda p: p[0][2])
        step = max(1, math.ceil(sum(len(p) for p in parts) / MAX_PUBLISHED_POINTS))
        thin = [p[:-1:step] + p[-1:] for p in parts]  # always keep where a part ends
        out.append((name or f"Journey {len(out) + 1}", thin))
    return out
