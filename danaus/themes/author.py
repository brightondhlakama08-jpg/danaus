# SPDX-License-Identifier: GPL-2.0-or-later
"""Write a theme's files: QGIS styles, the page layout for PDF reports, and its picture.

The theme builder uses this to save a theme, and scripts/build_themes.py uses it to make
the themes that come with the plugin, so both are made the same way.
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import tempfile
from pathlib import Path

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFillSymbol,
    QgsGeometry,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemPicture,
    QgsLayoutItemScaleBar,
    QgsLayoutItemShape,
    QgsLayoutMeasurement,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsMapRendererCustomPainterJob,
    QgsMapSettings,
    QgsPrintLayout,
    QgsProject,
    QgsRasterLayer,
    QgsReadWriteContext,
    QgsRectangle,
    QgsSingleSymbolRenderer,
    QgsTextFormat,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QRectF, QSize, Qt
from qgis.PyQt.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen

from .. import roles
from ..flow import layouts
from . import fonts, styles
from .colour import ensure_contrast
from .layout_units import mm
from .package import LICENCE_FILES, Theme, ThemeError, load_dir

GEOMETRY = {"Boundary": "Polygon", "Zone": "Polygon", "Points": "Point",
            "Route": "LineString", "Lines": "LineString"}
THUMB = QSize(640, 400)
THUMBNAIL = "thumbnail.png"
REPORT = "print/report.qpt"
PAPER = "#FFFFFF"  # reports are printed, so even a dark theme gets dark words on white


def write_styles(theme_dir: Path, data: dict) -> None:
    out = theme_dir / "styles"
    out.mkdir(parents=True, exist_ok=True)
    for role, spec in data["map"]["roles"].items():
        path = theme_dir / spec["qml"]
        if role == "Background":
            layer = background_layer()
            layer.setOpacity(spec["web"].get("opacity", 1.0))
            saturation = data["map"]["basemap"].get("saturation", 0)
            layer.hueSaturationFilter().setSaturation(int(saturation))
        else:
            kind = GEOMETRY[role]
            layer = QgsVectorLayer(f"{kind}?crs=EPSG:4326", role, "memory")
            geometry = {"Polygon": "polygon", "Point": "point", "LineString": "line"}[kind]
            layer.setRenderer(QgsSingleSymbolRenderer(styles.symbol_for(geometry, spec["web"])))
        message, ok = layer.saveNamedStyle(str(path), styles._symbology_only())
        if not ok:
            raise RuntimeError(f"{path}: {message}")
        strip_style(path)


def strip_style(path: Path) -> None:
    """Drop the QGIS version stamp so rebuilding on another QGIS gives the same file."""
    text = path.read_text(encoding="utf-8")
    text = re.sub(r'version="[^"]*"', 'version="3.28"', text, count=1)
    path.write_text(text, encoding="utf-8", newline="\n")


def background_layer() -> QgsRasterLayer:
    """A tiny RGB raster to hold the Background role's raster style."""
    from osgeo import gdal

    name = f"/vsimem/danaus-background-{id(gdal)}.tif"
    dataset = gdal.GetDriverByName("GTiff").Create(name, 4, 4, 3, gdal.GDT_Byte)
    dataset.SetGeoTransform((31.0, 0.01, 0, -17.0, 0, -0.01))
    dataset = None  # closes the file
    return QgsRasterLayer(name, "Background", "gdal")


def text_format(font_family: str, size_pt: float, colour: str, bold=False) -> QgsTextFormat:
    fmt = QgsTextFormat()
    font = QFont(font_family)
    font.setBold(bold)
    fmt.setFont(font)
    fmt.setSize(size_pt)
    fmt.setColor(QColor(colour))
    return fmt


def label(layout, item_id, text, x, y, w, h, fmt) -> QgsLayoutItemLabel:
    item = QgsLayoutItemLabel(layout)
    item.setId(item_id)
    item.setText(text)
    item.setTextFormat(fmt)
    item.attemptMove(QgsLayoutPoint(x, y, mm()))
    item.attemptResize(QgsLayoutSize(w, h, mm()))
    layout.addLayoutItem(item)
    return item


def write_qpt(theme_dir: Path, data: dict) -> None:
    colors = dict(data["tokens"]["colors"])
    for text in ("ink", "muted"):
        colors[text] = ensure_contrast(colors[text], PAPER)
    heading = data["tokens"]["fonts"]["heading"]["family"]
    body = data["tokens"]["fonts"]["body"]["family"]
    project = QgsProject()
    layout = QgsPrintLayout(project)
    layout.initializeDefaults()  # one A4 page
    page = layout.pageCollection().page(0)
    page.setPageSize(QgsLayoutSize(297, 210, mm()))
    layout.setName(f"{data['name']} report")

    band = QgsLayoutItemShape(layout)
    band.setId("accent_band")
    band.setShapeType(QgsLayoutItemShape.Rectangle)
    band.setSymbol(QgsFillSymbol.createSimple(
        {"color": QColor(colors["accent"]).name(), "outline_style": "no"}))
    band.attemptMove(QgsLayoutPoint(0, 0, mm()))
    band.attemptResize(QgsLayoutSize(297, 3, mm()))
    layout.addLayoutItem(band)

    label(layout, "title", "[% @danaus_title %]", 10, 8, 277, 12,
          text_format(heading, 20, colors["ink"], bold=True))
    label(layout, "subtitle", "[% @danaus_subtitle %]", 10, 20, 277, 7,
          text_format(body, 10, colors["muted"]))

    map_item = QgsLayoutItemMap(layout)
    map_item.setId("map")
    map_item.setFrameEnabled(True)
    map_item.setFrameStrokeColor(QColor(colors["muted"]))
    map_item.setFrameStrokeWidth(QgsLayoutMeasurement(0.2, mm()))
    # The extent first: setting it reshapes the item, which must end up this size.
    map_item.setExtent(QgsRectangle(30.9, -17.9, 31.1, -17.7))
    map_item.attemptMove(QgsLayoutPoint(10, 30, mm()))
    map_item.attemptResize(QgsLayoutSize(190, 162, mm()))
    layout.addLayoutItem(map_item)

    label(layout, "chapter_title", "[% @danaus_chapter_title %]", 206, 30, 81, 10,
          text_format(heading, 13, colors["ink"], bold=True))
    label(layout, "chapter_text", "[% @danaus_chapter_text %]", 206, 41, 81, 95,
          text_format(body, 9, colors["ink"]))

    legend = QgsLayoutItemLegend(layout)
    legend.setId("legend")
    legend.setLinkedMap(map_item)
    legend.setTitle("")
    legend.attemptMove(QgsLayoutPoint(206, 138, mm()))
    layout.addLayoutItem(legend)

    north = QgsLayoutItemPicture(layout)
    north.setId("north")
    north.setPicturePath(":/images/north_arrows/layout_default_north_arrow.svg")
    north.setLinkedMap(map_item)
    north.attemptMove(QgsLayoutPoint(188, 32, mm()))
    north.attemptResize(QgsLayoutSize(10, 12, mm()))
    layout.addLayoutItem(north)

    scale = QgsLayoutItemScaleBar(layout)
    scale.setId("scalebar")
    scale.setStyle("Single Box")
    scale.setLinkedMap(map_item)
    scale.applyDefaultSize()
    scale.setTextFormat(text_format(body, 8, colors["ink"]))
    scale.setBackgroundEnabled(True)  # readable over a busy map
    scale.setBackgroundColor(QColor(PAPER))
    scale.attemptMove(QgsLayoutPoint(12, 178, mm()))
    layout.addLayoutItem(scale)

    label(layout, "footer", "[% @danaus_footer %]", 10, 196, 277, 8,
          text_format(body, 7.5, colors["muted"]))

    path = theme_dir / data["print"]["qpt"]
    path.parent.mkdir(parents=True, exist_ok=True)
    if not layout.saveAsTemplate(str(path), QgsReadWriteContext()):
        raise RuntimeError(f"Couldn't write {path}")
    # QGIS stamps its version in the layout; leave it, the file still loads anywhere.


def sample_layers() -> list:
    """A small made-up ward with every layer role, for pictures of a theme. Top first."""
    def layer(kind, name, role, shapes, field=""):
        made = QgsVectorLayer(f"{kind}?crs=EPSG:4326{field}", name, "memory")
        for shape in shapes:
            wkt, *values = shape if isinstance(shape, tuple) else (shape,)
            feature = QgsFeature(made.fields())
            feature.setGeometry(QgsGeometry.fromWkt(wkt))
            feature.setAttributes(list(values))
            made.dataProvider().addFeatures([feature])
        made.updateExtents()
        roles.set_role(made, role)
        return made

    points = [(2, 6, "good"), (3.4, 7.6, "good"), (5.2, 3.2, "good"), (7.6, 6.9, "good"),
              (4.4, 5.4, "warning"), (8.3, 4.3, "warning"), (6.3, 8.0, "poor"),
              (2.8, 3.3, "poor")]
    return [
        layer("Point", "Points", roles.POINTS,
              [(f"Point({x} {y})", kind) for x, y, kind in points],
              "&field=status:string"),
        layer("LineString", "Route", roles.ROUTE,
              ["LineString(1.2 2.2, 2.6 4.4, 4.6 4.6, 6.2 6.2, 8.8 7.6)"]),
        layer("Polygon", "Boundary", roles.BOUNDARY,
              ["Polygon((0.4 2.4, 2 0.6, 5.4 1.2, 8.6 0.8, 9.7 4.4, 9 8.6, 5.6 9.4, 1.8 8.8, "
               "0.4 2.4))"]),
        layer("LineString", "Lines", roles.LINES,
              ["LineString(0.6 7, 3 6.6, 5 7.4, 9.4 6)", "LineString(5.2 1.2, 5 4, 6.6 9.2)"]),
        layer("Polygon", "Zone", roles.ZONE,
              ["Polygon((5.4 2.4, 8.2 2.2, 8.8 4.8, 6.8 5.8, 5.2 4.6, 5.4 2.4))"]),
    ]


def draw_sample(data: dict, size: QSize = THUMB) -> QImage:
    """A picture of a theme that may not be saved yet, on the made-up ward."""
    theme = Theme(data=data, root=Path("unsaved-theme"))  # no files, so web styles are used
    layers = sample_layers()
    styles.apply_theme(theme, layers)
    roles.colour_points_by(layers[0], "status", theme.palette,
                           base=layers[0].renderer().symbol())
    return draw(data, layers, QgsRectangle(0, 0, 10, 10), layers[0].crs(), size,
                kicker="SAMPLE MAP", title="Where our water is")


def draw(data: dict, layers: list, extent, crs: QgsCoordinateReferenceSystem,
         size: QSize = THUMB, kicker: str = "", title: str = "", chapters=()) -> QImage:
    """A small likeness of the story page: its layout, colours and fonts around a map."""
    colors = data["tokens"]["colors"]
    heading = data["tokens"]["fonts"]["heading"]["family"]
    body = data["tokens"]["fonts"]["body"]["family"]
    chapters = chapters or ("Where the water is", "What is broken", "What comes next")
    image = QImage(THUMB, QImage.Format.Format_ARGB32)
    image.fill(QColor(colors["background"]))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    side = 230 if data["layout"] in ("sidebar", "report") else 0
    map_rect = QRectF(side, 0, THUMB.width() - side, THUMB.height())
    if not side:
        map_rect = QRectF(0, 0, THUMB.width(), THUMB.height())

    settings = QgsMapSettings()
    settings.setLayers(layers)
    settings.setDestinationCrs(crs)
    settings.setOutputSize(QSize(int(map_rect.width()), int(map_rect.height())))
    settings.setBackgroundColor(QColor(colors["surface"]))
    settings.setExtent(extent)
    painter.save()
    painter.translate(map_rect.topLeft())
    job = QgsMapRendererCustomPainterJob(settings, painter)
    job.start()
    job.waitForFinished()
    painter.restore()

    ink, muted, accent = (QColor(colors[k]) for k in ("ink", "muted", "accent"))
    if not side:
        card = QRectF(24, THUMB.height() - 156, 330, 132)
        painter.setPen(Qt.PenStyle.NoPen)
        surface = QColor(colors["background"])
        surface.setAlpha(238)
        painter.setBrush(surface)
        path = QPainterPath()
        radius = min(32, data["tokens"].get("radius_px", 12))
        path.addRoundedRect(card, radius, radius)
        painter.drawPath(path)
        text_left, text_top = card.left() + 20, card.top() + 16
    else:
        painter.fillRect(QRectF(0, 0, side, THUMB.height()), QColor(colors["surface"]))
        text_left, text_top = 22, 26
    painter.setPen(accent)
    painter.setFont(_font(body, 9, bold=True, spacing=True))
    painter.drawText(int(text_left), int(text_top + 10), kicker)
    painter.setPen(ink)
    painter.setFont(_font(heading, 19, bold=True))
    painter.drawText(QRectF(text_left, text_top + 18, 300 if side == 0 else side - 40, 64),
                     int(Qt.TextFlag.TextWordWrap), title)
    painter.setFont(_font(body, 10))
    painter.setPen(muted)
    painter.drawText(int(text_left), int(text_top + 100), data["name"])
    if side:
        y = text_top + 140
        for n, title in enumerate(chapters):
            active = n == 1
            if active:
                painter.fillRect(QRectF(0, y - 18, 4, 30), accent)
            painter.setPen(ink if active else muted)
            painter.setFont(_font(body, 10, bold=active))
            painter.drawText(int(text_left), int(y), f"{n + 1}  {title}")
            y += 38
    _layout_marks(painter, data["layout"], QColor(colors["background"]), ink, accent, muted)
    painter.end()
    if size != THUMB:
        image = image.scaled(size, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    return image


def _layout_marks(painter, layout: str, background, ink, accent, muted) -> None:
    """What sets the wide layouts apart: a slider, a time bar, or numbered stops."""
    width, height = THUMB.width(), THUMB.height()
    if layout == layouts.SWIPE:
        painter.setPen(QPen(background, 6))
        painter.drawLine(430, 0, 430, height)
        painter.setPen(QPen(ink, 2))
        painter.drawLine(430, 0, 430, height)
        painter.setBrush(background)
        painter.drawEllipse(QRectF(414, height / 2 - 16, 32, 32))
        painter.drawLine(424, height // 2, 436, height // 2)
    elif layout in (layouts.TIMELINE, layouts.FIELDTOUR):
        bar = QRectF(380, height - 60, width - 404, 40)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(bar, 6, 6)
        middle = bar.center().y()
        painter.setPen(QPen(muted, 3))
        painter.drawLine(int(bar.left() + 16), int(middle), int(bar.right() - 16), int(middle))
        painter.setPen(QPen(background, 2))
        stops = 1 if layout == layouts.TIMELINE else 4
        for n in range(stops):
            x = bar.left() + (110 if stops == 1 else 22 + n * (bar.width() - 44) / (stops - 1))
            painter.setBrush(accent if n < 2 else muted)
            painter.drawEllipse(QRectF(x - 9, middle - 9, 18, 18))


def _font(family: str, size: float, bold=False, spacing=False) -> QFont:
    font = QFont(family)
    font.setPointSizeF(size)
    font.setBold(bold)
    if spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
    return font


# Saving a theme ---------------------------------------------------------------------------

def theme_id_for(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:36].strip("-")
    return slug if len(slug) >= 3 else f"theme-{slug or 'mine'}"


def free_id(name: str, taken) -> str:
    """An id made from the name that no other theme here has."""
    first = theme_id_for(name)
    made, number = first, 2
    while made in taken:
        made, number = f"{first}-{number}", number + 1
    return made


def next_version(version: str) -> str:
    major, minor, patch = version.split(".")
    return f"{major}.{minor}.{int(patch) + 1}"


def carried_files(data: dict) -> set:
    """Fonts and sounds the theme uses, which are copied rather than made."""
    names = {f.get("file") for f in data["tokens"]["fonts"].values()}
    names.add((data.get("sound") or {}).get("ambient"))
    names |= {m.get("sound") for m in (data.get("moods") or {}).values()}
    return {n for n in names if n}


def write(data: dict, folder: Path, sources: dict) -> Theme:
    """Write a whole theme package into an empty folder and check it.

    sources maps each carried file's name in the package to the file to copy.
    """
    data = copy.deepcopy(data)
    for role in data["map"]["roles"]:
        data["map"]["roles"][role]["qml"] = f"styles/{role.lower()}.qml"
    data["print"] = {"qpt": REPORT}
    data["thumbnail"] = THUMBNAIL
    carried = carried_files(data)
    data["files"] = sorted(
        {"theme.json", THUMBNAIL, REPORT, *carried,
         *(spec["qml"] for spec in data["map"]["roles"].values())})
    folder.mkdir(parents=True, exist_ok=True)
    for name in sorted(carried):
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copyfile(sources[name], target)
        except (KeyError, OSError) as exc:
            raise ThemeError(f"A file this theme uses can't be found: {name}") from exc
        licence = Path(sources[name]).parent / "OFL.txt"
        if licence.is_file() and "fonts/OFL.txt" in LICENCE_FILES and name.startswith("fonts/"):
            shutil.copyfile(licence, target.parent / "OFL.txt")
    (folder / "theme.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    write_styles(folder, data)
    fonts.load(Theme(data=data, root=folder))
    write_qpt(folder, data)
    draw_sample(data).save(str(folder / THUMBNAIL), "PNG")
    return load_dir(folder, "installed")


def save(data: dict, library, sources: dict) -> Theme:
    """Add the theme to the library, through the same checks as a downloaded one."""
    from .package import EXTENSION, pack

    work = Path(tempfile.mkdtemp(prefix="danaus-builder-"))
    try:
        write(data, work / "theme", sources)
        return library.install(pack(work / "theme", work / f"theme{EXTENSION}"))
    finally:
        shutil.rmtree(work, ignore_errors=True)
