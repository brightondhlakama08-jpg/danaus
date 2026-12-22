# SPDX-License-Identifier: GPL-2.0-or-later
"""Turn a theme's role styles into QGIS symbols, and restyle a project by role.

Applying a theme changes how layers look, never the story or the data. Before
the first theme is applied, each layer's own style is kept in its style manager
as "Before Danaus theme", so the author can always go back.
"""

from __future__ import annotations

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsFillSymbol,
    QgsGeometryGeneratorSymbolLayer,
    QgsLinePatternFillSymbolLayer,
    QgsLineSymbol,
    QgsMapLayer,
    QgsMapLayerStyle,
    QgsMarkerSymbol,
    QgsProperty,
    QgsRasterLayer,
    QgsSingleSymbolRenderer,
    QgsSymbol,
    QgsSymbolLayer,
    QgsVectorLayer,
)
from qgis.PyQt.QtGui import QColor

from .. import roles
from ..constants import LAYER_ROLE_KEY

ORIGINAL_STYLE = "Before Danaus theme"
THEMED_STYLE = "Danaus theme"
THEME_PROPERTY = "danaus/theme"
ROUTE_COLOUR = "danaus/route_colour"  # "time" or "speed" on a journey layer
# One hue each, light to dark, so order still reads without telling colours apart.
ROUTE_RAMPS = {"time": ("#8CC4E8", "#0B3C6F"), "speed": ("#F0B860", "#7A2A08")}
PX_TO_PT = 0.75  # web widths are CSS pixels; QGIS styles use points so print stays sharp
EXPECTED_GEOMETRY = {
    roles.BOUNDARY: "polygon", roles.ZONE: "polygon", roles.POINTS: "point",
    roles.ROUTE: "line", roles.LINES: "line",
}


def _rgba(hex_colour, opacity: float = 1.0) -> str:
    colour = QColor(hex_colour or "#000000")
    return f"{colour.red()},{colour.green()},{colour.blue()},{round(255 * opacity)}"


def _pt(px) -> str:
    return f"{float(px) * PX_TO_PT:.3f}"


def fill_symbol(web: dict) -> QgsFillSymbol:
    fill, stroke = web.get("fill"), web.get("stroke")
    props = {
        "style": "solid" if fill and not web.get("hatch") else "no",
        "color": _rgba(fill, web.get("fill_opacity", 1.0)),
        "outline_style": "solid" if stroke else "no",
        "outline_color": _rgba(stroke),
        "outline_width": _pt(web.get("stroke_width", 1)),
        "outline_width_unit": "Point",
        "joinstyle": "round",
    }
    symbol = QgsFillSymbol.createSimple(props)
    if web.get("hatch"):
        hatch = QgsLinePatternFillSymbolLayer()
        hatch.setLineAngle(45)
        hatch.setDistance(6)
        hatch.setDistanceUnit(_point_unit())
        hatch.setColor(QColor(fill or stroke or "#000000"))
        hatch.setLineWidth(1)
        hatch.setLineWidthUnit(_point_unit())
        symbol.insertSymbolLayer(0, hatch)
    symbol.setOpacity(web.get("opacity", 1.0))
    return symbol


def line_symbol(web: dict) -> QgsLineSymbol:
    width = float(web.get("stroke_width", 1))
    props = {
        "line_color": _rgba(web.get("stroke") or web.get("fill") or "#343231"),
        "line_width": _pt(width),
        "line_width_unit": "Point",
        "capstyle": "round",
        "joinstyle": "round",
    }
    dash = web.get("dash")
    if dash:
        # MapLibre dashes are in line widths; QGIS wants absolute lengths.
        props["use_custom_dash"] = "1"
        props["customdash"] = ";".join(f"{max(d * width, 0.01) * PX_TO_PT:.3f}" for d in dash)
        props["customdash_unit"] = "Point"
    symbol = QgsLineSymbol.createSimple(props)
    symbol.setOpacity(web.get("opacity", 1.0))
    return symbol


def marker_symbol(web: dict) -> QgsMarkerSymbol:
    stroke = web.get("stroke")
    symbol = QgsMarkerSymbol.createSimple({
        "name": "circle",
        "color": _rgba(web.get("fill") or "#00AFF0", web.get("fill_opacity", 1.0)),
        "outline_style": "solid" if stroke else "no",
        "outline_color": _rgba(stroke),
        "outline_width": _pt(web.get("stroke_width", 1)),
        "outline_width_unit": "Point",
        "size": _pt(web.get("marker_size", 8)),
        "size_unit": "Point",
    })
    symbol.setOpacity(web.get("opacity", 1.0))
    return symbol


def route_symbol(web: dict, how: str) -> QgsLineSymbol:
    """A line whose pieces are coloured by when, or how fast, they were travelled.

    A geometry generator cuts the line at each recorded point. M holds clock seconds.
    """
    piece = "geometry_n(segments_to_lines($geometry), @geometry_part_num)"
    start, end = f"m(start_point({piece}))", f"m(end_point({piece}))"
    low, high = ROUTE_RAMPS[how]
    if how == "time":
        share = (f"({start} - m(start_point($geometry))) / "
                 "max(1, m(end_point($geometry)) - m(start_point($geometry)))")
    else:
        # Kilometres an hour, against twice the line's average speed.
        dx = (f"(x(end_point({piece})) - x(start_point({piece}))) "
              f"* cos(radians(y(start_point({piece}))))")
        dy = f"(y(end_point({piece})) - y(start_point({piece})))"
        speed = f"111.2 * sqrt(({dx})^2 + ({dy})^2) / (max(1, {end} - {start}) / 3600)"
        share = f"min(1, ({speed}) / max(0.1, 2 * \"kmh\"))"
    inner = line_symbol({**web, "dash": None, "opacity": 1.0})
    inner.symbolLayer(0).setDataDefinedProperty(
        _property("StrokeColor"),
        QgsProperty.fromExpression(
            f"ramp_color(create_ramp(map(0, '{low}', 1, '{high}')), {share})"))
    generator = QgsGeometryGeneratorSymbolLayer.create(
        {"geometryModifier": "segments_to_lines($geometry)"})
    generator.setSymbolType(_line_type())
    generator.setSubSymbol(inner)
    # Not QgsLineSymbol([generator]): QGIS 3.28 loses a layer given in a list, and crashes.
    symbol = QgsLineSymbol.createSimple({})
    symbol.changeSymbolLayer(0, generator)
    symbol.setOpacity(web.get("opacity", 1.0))
    return symbol


def _property(name: str):
    kinds = getattr(QgsSymbolLayer, "Property", QgsSymbolLayer)
    return getattr(kinds, name, None) or getattr(QgsSymbolLayer, f"Property{name}")


def _line_type():
    from qgis.core import Qgis

    kinds = getattr(Qgis, "SymbolType", None)
    return kinds.Line if kinds is not None else QgsSymbol.Line


def colour_route(theme, layer: QgsVectorLayer, how: str) -> None:
    """Colour a journey by time or speed. An empty choice uses the theme's route style."""
    web = theme.role(roles.ROUTE)["web"]
    _set_property(layer, ROUTE_COLOUR, how)
    symbol = route_symbol(web, how) if how in ROUTE_RAMPS else line_symbol(web)
    layer.setRenderer(QgsSingleSymbolRenderer(symbol))
    layer.triggerRepaint()


def _point_unit():
    from qgis.core import Qgis, QgsUnitTypes

    render_unit = getattr(Qgis, "RenderUnit", None)
    if render_unit is not None and hasattr(render_unit, "Points"):
        return render_unit.Points
    return QgsUnitTypes.RenderPoints


def symbol_for(geometry: str, web: dict):
    if geometry == "polygon":
        return fill_symbol(web)
    if geometry == "line":
        return line_symbol(web)
    return marker_symbol(web)


def _symbology_only():
    categories = getattr(QgsMapLayer, "StyleCategory", QgsMapLayer)
    return categories.Symbology


def keep_original(layer: QgsMapLayer) -> None:
    """Save the layer's own style once, then switch to a style the theme may change."""
    manager = layer.styleManager()
    if ORIGINAL_STYLE not in manager.styles():
        manager.addStyleFromLayer(ORIGINAL_STYLE)
    if manager.currentStyle() != THEMED_STYLE:
        # Start from the layer as it looks now, not from an earlier theme's leftovers.
        if THEMED_STYLE in manager.styles():
            manager.removeStyle(THEMED_STYLE)
        manager.addStyleFromLayer(THEMED_STYLE)
        manager.setCurrentStyle(THEMED_STYLE)


def _set_property(layer: QgsMapLayer, key: str, value) -> None:
    if value:
        layer.setCustomProperty(key, value)
    else:
        layer.removeCustomProperty(key)


def restore_original(layer: QgsMapLayer) -> bool:
    """Go back to the layer's style from before any theme. False if there was none."""
    manager = layer.styleManager()
    if ORIGINAL_STYLE not in manager.styles():
        return False
    # A QGIS style carries custom properties, so an old one would bring back an old role.
    role = roles.role_of(layer)
    manager.setCurrentStyle(ORIGINAL_STYLE)
    _set_property(layer, LAYER_ROLE_KEY, role)
    layer.removeCustomProperty(THEME_PROPERTY)
    layer.triggerRepaint()
    return True


def _apply_background(theme, layer: QgsMapLayer) -> None:
    web = theme.role(roles.BACKGROUND)["web"]
    basemap = theme.data["map"]["basemap"]
    layer.setOpacity(web.get("opacity", basemap.get("opacity", 1.0)))
    if isinstance(layer, QgsRasterLayer) and layer.hueSaturationFilter() is not None:
        layer.hueSaturationFilter().setSaturation(int(basemap.get("saturation", 0)))


def _apply_vector(theme, layer: QgsVectorLayer, role: str) -> str:
    geometry = roles._geometry(layer)
    style = theme.role(role)
    colour_field = ""
    renderer = layer.renderer()
    if role == roles.POINTS and isinstance(renderer, QgsCategorizedSymbolRenderer):
        colour_field = renderer.classAttribute()
    how = "web"
    if geometry == EXPECTED_GEOMETRY.get(role) and theme.path(style["qml"]).is_file():
        _message, ok = layer.loadNamedStyle(str(theme.path(style["qml"])), _symbology_only())
        how = "qml" if ok else "web"
    if how == "web":
        layer.setRenderer(QgsSingleSymbolRenderer(symbol_for(geometry, style["web"])))
    route_colour = layer.customProperty(ROUTE_COLOUR, "")
    if role == roles.ROUTE and geometry == "line" and route_colour in ROUTE_RAMPS:
        colour_route(theme, layer, route_colour)
    if colour_field and layer.fields().indexOf(colour_field) >= 0:
        base = layer.renderer().symbol() if hasattr(layer.renderer(), "symbol") else None
        roles.colour_points_by(layer, colour_field, theme.palette, base=base)
    return how


def can_style(layer: QgsMapLayer) -> bool:
    """True if a theme has a style for this layer: it has a role and something to draw."""
    role = roles.role_of(layer)
    if not role:
        return False
    if role == roles.BACKGROUND:
        return True
    return isinstance(layer, QgsVectorLayer) and bool(roles._geometry(layer))


def _style(theme, layer: QgsMapLayer) -> str:
    role = roles.role_of(layer)
    if role == roles.BACKGROUND:
        _apply_background(theme, layer)
        return "background"
    return _apply_vector(theme, layer, role)


def apply_theme(theme, layers) -> dict:
    """Restyle each layer by its role. Returns {layer id: how it was styled}.

    Layers without a role, and tables, are left alone.
    """
    result = {}
    for layer in layers:
        if not can_style(layer):
            result[layer.id()] = "skipped"
            continue
        keep_original(layer)
        result[layer.id()] = _style(theme, layer)
        layer.setCustomProperty(THEME_PROPERTY, f"{theme.id}@{theme.version}")
        layer.triggerRepaint()
    return result


def applied_theme(layer: QgsMapLayer) -> str:
    """The id of the theme this layer is styled by, or an empty string."""
    return str(layer.customProperty(THEME_PROPERTY, "") or "").partition("@")[0]


def one_colour(theme, layer: QgsVectorLayer) -> None:
    """Stop colouring by a field: the theme's plain style, or the layer's own first symbol."""
    renderer = layer.renderer()
    if not isinstance(renderer, QgsCategorizedSymbolRenderer):
        return
    symbols = [c.symbol().clone() for c in renderer.categories()]
    if symbols:
        layer.setRenderer(QgsSingleSymbolRenderer(symbols[0]))
    if theme is not None:
        _style(theme, layer)
    layer.triggerRepaint()


# Trying a theme without touching the project ----------------------------------------------

def styled_copies(theme, layers) -> dict:
    """{layer id: a copy of the layer in this theme}. The project's own layers don't change."""
    copies = {}
    for layer in layers:
        if not layer.isValid() or not can_style(layer):
            continue
        copy = layer.clone()
        _style(theme, copy)
        copies[layer.id()] = copy
    return copies


def style_overrides(copies: dict) -> dict:
    """{layer id: style XML}, for QgsMapSettings.setLayerStyleOverrides."""
    out = {}
    for layer_id, copy in copies.items():
        style = QgsMapLayerStyle()
        style.readFromLayer(copy)
        out[layer_id] = style.xmlData()
    return out


# Undo -------------------------------------------------------------------------------------

def snapshot(layers) -> dict:
    """Every style of each layer, so that applying or removing a theme can be undone."""
    out = {}
    for layer in layers:
        manager = layer.styleManager()
        live = QgsMapLayerStyle()
        live.readFromLayer(layer)
        out[layer.id()] = {
            "current": manager.currentStyle(),
            "names": list(manager.styles()),
            "live": live.xmlData(),
        }
    return out


def restore_snapshot(project, saved: dict) -> None:
    """Put layers back as snapshot() found them. Layers since removed are skipped."""
    for layer_id, state in saved.items():
        layer = project.mapLayer(layer_id)
        if layer is None:
            continue
        role = roles.role_of(layer)
        manager = layer.styleManager()
        if state["current"] not in manager.styles():
            manager.addStyle(state["current"], QgsMapLayerStyle(state["live"]))
        manager.setCurrentStyle(state["current"])
        QgsMapLayerStyle(state["live"]).writeToLayer(layer)
        for name in (ORIGINAL_STYLE, THEMED_STYLE):
            if name in manager.styles() and name not in state["names"]:
                manager.removeStyle(name)
        _set_property(layer, LAYER_ROLE_KEY, role)
        layer.triggerRepaint()
