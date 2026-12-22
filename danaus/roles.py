# SPDX-License-Identifier: GPL-2.0-or-later
"""Layer roles: what each layer is for, so a theme can style it.

A role lives in the layer's custom property "danaus/role", which travels with
the project. One layer has one role.
"""

from __future__ import annotations

import re

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsMapLayer,
    QgsRendererCategory,
    QgsSymbol,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtGui import QColor

from .constants import LAYER_ROLE_KEY

BOUNDARY = "Boundary"
ZONE = "Zone"
POINTS = "Points"
ROUTE = "Route"
LINES = "Lines"
BACKGROUND = "Background"
ROLES = (BOUNDARY, ZONE, POINTS, ROUTE, LINES, BACKGROUND)

BOUNDARY_WORDS = ("boundary", "boundaries", "border", "ward", "district", "province",
                  "admin", "park", "village", "area", "extent", "outline")
ROUTE_WORDS = ("route", "trip", "journey", "track", "path", "trail", "walk", "itinerary")
BACKGROUND_PROVIDERS = ("wms", "wcs", "arcgismapserver", "xyzvectortiles", "vectortile",
                        "mbtilesvectortiles", "arcgisvectortileservice")
SENSITIVE_WORDS = ("shelter", "safe house", "safehouse", "safe_house", "survivor", "refuge",
                   "gbv", "hiding")

PERSON_WORDS = ("person", "people", "respondent", "enumerator", "patient", "phone",
                "household", "survivor", "staff", "ranger", "driver", "user", "username")

# AFINA Classic's colour-blind-safe order. Phase 3 reads it from the active theme.
DEFAULT_PALETTE = ("#6E9A44", "#E3B23C", "#B7441D", "#0090C8", "#7A5A9E")
OTHER_COLOUR = "#9A948A"
MAX_CATEGORIES = 8

# Words that should keep their meaning in colour: good first, then warning, then bad.
GOOD = ("working", "functional", "good", "yes", "ok", "complete", "completed", "done",
        "protected", "safe", "active", "open")
WARNING = ("needs_repair", "needs repair", "repair", "partial", "partly", "fair", "slow",
           "in_progress", "in progress", "pending", "seasonal", "maybe")
BAD = ("broken", "not_working", "not working", "dry", "bad", "poor", "no", "failed",
       "closed", "abandoned", "unsafe")


def role_of(layer: QgsMapLayer) -> str:
    value = layer.customProperty(LAYER_ROLE_KEY, "")
    return value if value in ROLES else ""


def set_role(layer: QgsMapLayer, role: str) -> None:
    if role not in ROLES:
        raise ValueError(f"Unknown role: {role}")
    layer.setCustomProperty(LAYER_ROLE_KEY, role)


def _words(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", text.lower()) + " "


def _has(text: str, words) -> bool:
    """True if a word, or a phrase, appears. Single words also match plurals: wards, parks."""
    padded = _words(text)
    tokens = padded.split()
    for word in words:
        if " " in word.strip():
            if _words(word) in padded:
                return True
        elif any(token in (word, word + "s", word + "es") for token in tokens):
            return True
    return False


def _geometry(layer: QgsVectorLayer) -> str:
    kind = QgsWkbTypes.geometryType(layer.wkbType())
    name = str(getattr(kind, "name", kind)).lower()
    if "polygon" in name or kind == getattr(QgsWkbTypes, "PolygonGeometry", None):
        return "polygon"
    if "line" in name or kind == getattr(QgsWkbTypes, "LineGeometry", None):
        return "line"
    if "point" in name or kind == getattr(QgsWkbTypes, "PointGeometry", None):
        return "point"
    return ""


def suggest_role(layer: QgsMapLayer) -> str:
    """A sensible role from provider, geometry and name. Empty for tables."""
    provider = layer.providerType().lower() if layer.providerType() else ""
    if not isinstance(layer, QgsVectorLayer) or provider in BACKGROUND_PROVIDERS:
        return BACKGROUND
    geometry = _geometry(layer)
    if geometry == "polygon":
        return BOUNDARY if _has(layer.name(), BOUNDARY_WORDS) else ZONE
    if geometry == "line":
        return ROUTE if _has(layer.name(), ROUTE_WORDS) else LINES
    if geometry == "point":
        return POINTS
    return ""


def assign_missing(layers) -> list:
    """Give layers without a role their suggested one. Returns the layers changed."""
    changed = []
    for layer in layers:
        if role_of(layer):
            continue
        role = suggest_role(layer)
        if role:
            set_role(layer, role)
            changed.append(layer)
    return changed


def _follows_people(layer: QgsVectorLayer) -> bool:
    names = [layer.name()] + [f.name() for f in layer.fields()]
    return any(_has(name, PERSON_WORDS) for name in names)


def sensitive_warning(layer: QgsMapLayer) -> str:
    """A warning if a layer may show places people need kept hidden."""
    if not isinstance(layer, QgsVectorLayer):
        return ""
    if role_of(layer) == ROUTE:
        if layer.customProperty("danaus/journey_protected") or not _follows_people(layer):
            return ""
        return (
            "This route may follow a person, and its ends can lead to their home. Make it "
            "again with Make a route from points and hide the start and end."
        )
    if role_of(layer) != POINTS:
        return ""
    names = [layer.name()] + [f.name() for f in layer.fields()]
    if not any(_has(name, SENSITIVE_WORDS) for name in names):
        return ""
    return (
        "This layer may show places such as shelters or safe houses. Never show these as "
        "points. Show them as a Zone at ward level instead."
    )


def _rank(value) -> tuple:
    text = str(value).strip().lower()
    for rank, words in enumerate((GOOD, WARNING, BAD)):
        if text in words:
            return (rank, text)
    return (3, text)


def label_for(value) -> str:
    text = str(value).replace("_", " ").strip()
    return text[:1].upper() + text[1:] if text else "No value"


def ordered_values(layer: QgsVectorLayer, field_name: str) -> list:
    """Distinct values, with good, warning and bad words first, then the rest by name."""
    index = layer.fields().indexOf(field_name)
    values = [v for v in layer.uniqueValues(index) if v is not None and str(v) != "NULL"]
    return sorted(values, key=_rank)


def _recolour(symbol, colour: str) -> None:
    """Fill with the class colour. A white outline keeps a theme's accent ring from
    adding a second, misleading colour to every point."""
    symbol.setColor(QColor(colour))
    for layer in symbol.symbolLayers():
        if hasattr(layer, "setStrokeColor"):
            layer.setStrokeColor(QColor("#FFFFFF"))


def colour_points_by(layer: QgsVectorLayer, field_name: str, palette=DEFAULT_PALETTE,
                     base=None) -> int:
    """Style a layer by one field with a colour-blind-safe palette. Returns category count.

    Colours are never repeated: values past the palette's length share one grey
    "Other" class rather than reusing a colour readers would confuse. A base
    symbol, such as a theme's marker, keeps its shape and size.
    """
    if layer.fields().indexOf(field_name) < 0:
        raise ValueError(f"No field called {field_name}")
    values = ordered_values(layer, field_name)
    room = min(len(palette), MAX_CATEGORIES)
    base = base.clone() if base is not None else QgsSymbol.defaultSymbol(layer.geometryType())
    categories = []
    for i, value in enumerate(values[:room]):
        symbol = base.clone()
        _recolour(symbol, palette[i])
        categories.append(QgsRendererCategory(value, symbol, label_for(value)))
    if len(values) > room or not values:
        other = base.clone()
        _recolour(other, OTHER_COLOUR)
        categories.append(QgsRendererCategory(None, other, "Other"))
    layer.setRenderer(QgsCategorizedSymbolRenderer(field_name, categories))
    layer.triggerRepaint()
    return len(categories)
