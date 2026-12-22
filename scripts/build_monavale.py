# SPDX-License-Identifier: GPL-2.0-or-later
"""Build the Monavale Vlei demo project from open data and freely licensed photos.

Run with scripts/qgis-python.bat scripts/build_monavale.py [output_dir] [--cache DIR]

It downloads a small area only: OpenStreetMap features through the OSM API, Sentinel-2 and
Copernicus DEM windows, two built-up tiles, and seven photos. Every source, licence and
photographer goes into SOURCES.md beside the project. The build stops if a photo's licence on
Wikimedia Commons is no longer the one checked when it was chosen.
"""

import argparse
import html
import json
import os
import re
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="danaus-monavale-")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from osgeo import gdal  # noqa: E402
from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsColorRampShader,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsField,
    QgsFillSymbol,
    QgsGeometry,
    QgsLineSymbol,
    QgsMapThemeCollection,
    QgsMarkerSymbol,
    QgsPointXY,
    QgsProject,
    QgsRasterLayer,
    QgsRasterShader,
    QgsRectangle,
    QgsReferencedRectangle,
    QgsSettings,
    QgsSingleBandPseudoColorRenderer,
    QgsVectorFileWriter,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QVariant  # noqa: E402
from qgis.PyQt.QtGui import QColor  # noqa: E402

from danaus import roles  # noqa: E402
from danaus.core import storage  # noqa: E402
from danaus.core.model import (  # noqa: E402
    LAYOUT_FULL,
    LAYOUT_SIDE,
    LAYOUT_SWIPE,
    Chapter,
    Driver,
    Image,
    MapView,
    Story,
)
from danaus.emotion import metrics, scoring  # noqa: E402

gdal.UseExceptions()
for option, value in {
    "GDAL_HTTP_TIMEOUT": "60",
    "GDAL_HTTP_MAX_RETRY": "3",
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
}.items():
    gdal.SetConfigOption(option, value)

AGENT = {"User-Agent": "story-map-demo-builder/1.0"}
UTM = "EPSG:32736"
RAMSAR = (31 + 0 / 60 + 26 / 3600, -(17 + 48 / 60 + 22 / 3600))  # 17°48'22"S 31°00'26"E
WIDE = (30.71, -17.965, 31.09, -17.75)  # the vlei to Lake Chivero
NEAR = (30.985, -17.829, 31.030, -17.787)  # around the vlei
OSM_BOX = (30.990, -17.828, 31.024, -17.792)
FIRST_WATERWAY = "391766778"  # Avondale Stream, beside the vlei
LAKE = "4581656"
SCENES = {
    "wet": ("S2A_36KTF_20250402_0_L2A", "2 April 2025"),
    "dry": ("S2B_36KTF_20251012_0_L2A", "12 October 2025"),
}
STAC = "https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items/"
DEM = "https://copernicus-dem-30m.s3.amazonaws.com/{0}/{0}.tif"
DEM_TILES = ("Copernicus_DSM_COG_10_S18_00_E030_00_DEM", "Copernicus_DSM_COG_10_S18_00_E031_00_DEM")
GHSL = ("https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_BUILT_S_GLOBE_R2023A/"
        "GHS_BUILT_S_E{0}_GLOBE_R2023A_54009_100/V1-0/tiles/"
        "GHS_BUILT_S_E{0}_GLOBE_R2023A_54009_100_V1_0_R12_C22.zip")

# file name: (title on Commons, licence checked, credit, alt text, caption)
PHOTOS = {
    "cuckoo-finch.jpg": (
        "Anomalospiza imberbis, Monavale Vlei, Harare, Zimbabwe 1.jpg", "CC BY 4.0",
        "I.C. Riddell",
        "A small yellow and brown bird on a grass stem, with tall green grass behind.",
        "A cuckoo-finch on Monavale Vlei, November 2023."),
    "sedge.jpg": (
        "Scleria foliosa iNaturalist.jpg", "CC BY 4.0", "I.C. Riddell",
        "A thick clump of long, narrow green sedge leaves, some turning brown.",
        "Sedge on Monavale Vlei at the end of the rains, April 2022."),
    "yellow-warbler.jpg": (
        "Iduna natalensis 57998529.jpg", "CC BY 4.0", "I.C. Riddell",
        "A yellow bird singing on a bare branch above tall green grass and purple flowers.",
        "An African yellow warbler beside the vlei in the rains, December 2019."),
    "striped-crake.jpg": (
        "Striped crake (Aenigmatolimnas marginalis) 02.jpg", "CC BY 4.0", "I.C. Riddell",
        "A grey-necked bird with a striped brown back, standing up out of bright green grass.",
        "A striped crake at Monavale, December 2018."),
    "harare-from-the-air.jpg": (
        "Harare skyline.jpg", "CC BY-SA 3.0", "Radozw",
        "Harare from the air: tall buildings in the centre, trees and houses out to the hills.",
        "The centre of Harare from the air, 2005."),
    "water-hyacinth.jpg": (
        "Pontederia crassipes 68803053 in Zimbabwe.jpg", "CC BY 4.0", "I.C. Riddell",
        "Pale purple water hyacinth flowers with yellow centres, among glossy green leaves.",
        "Water hyacinth in the west of Harare, January 2021."),
    "fish-eagle.jpg": (
        "African fish eagle, Haliaeetus vocifer, at Lake Chivero, Harare, Zimbabwe "
        "(21746596178).jpg",
        "CC BY 2.0", "Derek Keats",
        "An African fish eagle with a white head and dark wings taking off from bare branches.",
        "An African fish eagle at Lake Chivero, September 2015."),
}
RAMSAR_PAGE = "https://rsis.ramsar.org/ris/2107"
RIVER_PAGE = ("https://news.mongabay.com/2024/10/"
              "community-led-wetland-restoration-may-hold-key-to-harares-water-crisis/")


def fetch(url: str, cache: Path) -> bytes:
    kept = cache / (re.sub(r"[^A-Za-z0-9]+", "_", url)[-120:])
    if kept.is_file():
        return kept.read_bytes()
    for attempt in range(3):
        try:
            request = urllib.request.Request(url, headers=AGENT)  # noqa: S310
            with urllib.request.urlopen(request, timeout=90) as reply:  # noqa: S310
                data = reply.read()
            break
        except OSError:
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))
    kept.write_bytes(data)
    time.sleep(0.2)  # be gentle with the free services
    return data


# Photos ------------------------------------------------------------------


def photos(out: Path, cache: Path) -> dict:
    (out / "photos").mkdir(exist_ok=True)
    query = urllib.parse.urlencode({
        "action": "query", "format": "json", "prop": "imageinfo", "iiurlwidth": 1280,
        "iiprop": "url|extmetadata",
        "titles": "|".join(f"File:{p[0]}" for p in PHOTOS.values()),
    })
    reply = json.loads(fetch(f"https://commons.wikimedia.org/w/api.php?{query}", cache))
    pages = {p["title"][5:]: p["imageinfo"][0] for p in reply["query"]["pages"].values()
             if "imageinfo" in p}
    found = {}
    for name, (title, licence, credit, alt, caption) in PHOTOS.items():
        info = pages[title]
        now = info["extmetadata"]["LicenseShortName"]["value"]
        if now != licence:
            raise SystemExit(f"{title}: the licence is now {now}, not {licence}. Check it first.")
        # Rewritten without the camera's metadata.
        source = f"/vsimem/{name}"
        gdal.FileFromMemBuffer(source, fetch(info.get("thumburl") or info["url"], cache))
        gdal.Translate(str(out / "photos" / name), source, format="JPEG", resampleAlg="average",
                       width=min(1100, gdal.Open(source).RasterXSize),
                       creationOptions=["QUALITY=80", "WRITE_EXIF_METADATA=NO"])
        found[name] = {
            "image": Image(path=str(out / "photos" / name), alt=alt, caption=caption,
                           credit=f"{credit}, {licence}, Wikimedia Commons"),
            "title": title, "licence": licence, "credit": credit,
            "page": info["descriptionurl"],
            "licence_url": info["extmetadata"]["LicenseUrl"]["value"],
        }
    for stray in (out / "photos").glob("*.aux.xml"):
        stray.unlink()
    return found


# OpenStreetMap -----------------------------------------------------------


def osm(path: str, cache: Path):
    return ET.fromstring(fetch(f"https://api.openstreetmap.org/api/0.6/{path}", cache))  # noqa: S314


def tags(item) -> dict:
    return {t.get("k"): t.get("v") for t in item.findall("tag")}


def nodes(root) -> dict:
    return {n.get("id"): (float(n.get("lon")), float(n.get("lat"))) for n in root.findall("node")}


def refs(way) -> list:
    return [n.get("ref") for n in way.findall("nd")]


def near_features(cache: Path) -> tuple:
    root = osm("map?bbox={},{},{},{}".format(*OSM_BOX), cache)
    at = nodes(root)
    roads, buildings = [], []
    kinds = {"trunk", "primary", "secondary", "tertiary", "residential", "unclassified"}
    for way in root.findall("way"):
        about, points = tags(way), [at[r] for r in refs(way) if r in at]
        if about.get("highway") in kinds and len(points) > 1:
            roads.append((points, [about.get("name", ""), about["highway"]]))
        elif about.get("building") and len(points) > 3 and points[0] == points[-1]:
            buildings.append((points, [about["building"]]))
    return roads, buildings


def downstream(cache: Path) -> list:
    """Follow the mapped waterway from the vlei until OpenStreetMap has no next piece.

    The mapped stream begins further up, so the line is cut to start where it passes the vlei.
    """
    way_id, seen, line = FIRST_WATERWAY, set(), []
    while way_id:
        seen.add(way_id)
        root = osm(f"way/{way_id}/full", cache)
        at, ids = nodes(root), refs(root.find("way"))
        line += [at[i] for i in ids][1 if line else 0:]
        way_id = next(
            (w.get("id") for w in osm(f"node/{ids[-1]}/ways", cache).findall("way")
             if tags(w).get("waterway") and w.get("id") not in seen and refs(w)[-1] != ids[-1]),
            None,
        )
    whole = QgsGeometry.fromPolylineXY([QgsPointXY(*p) for p in line])
    start = whole.lineLocatePoint(QgsGeometry.fromPointXY(QgsPointXY(*RAMSAR)))
    kept, gone = [whole.interpolate(start).asPoint()], 0.0
    for a, b in zip(line, line[1:]):
        gone += QgsPointXY(*a).distance(QgsPointXY(*b))
        if gone > start:
            kept.append(QgsPointXY(*b))
    return [(p.x(), p.y()) for p in kept]


def lake(cache: Path) -> QgsGeometry:
    root = osm(f"relation/{LAKE}/full", cache)
    at = nodes(root)
    ways = {w.get("id"): w for w in root.findall("way")}
    rings = {"outer": [], "inner": []}
    for role, found in rings.items():
        lines = [QgsGeometry.fromPolylineXY([QgsPointXY(*at[r]) for r in refs(ways[m.get("ref")])])
                 for m in root.find("relation").findall("member")
                 if m.get("type") == "way" and (m.get("role") or "outer") == role]
        found += lines
    shape = QgsGeometry.polygonize(rings["outer"])
    if rings["inner"]:
        shape = shape.difference(QgsGeometry.polygonize(rings["inner"]))
    return shape.simplify(0.00005)


def write_layer(path: Path, name: str, kind: str, fields: list, rows: list) -> None:
    layer = QgsVectorLayer(f"{kind}?crs=EPSG:4326", name, "memory")
    layer.dataProvider().addAttributes([QgsField(f, QVariant.String) for f in fields])
    layer.updateFields()
    made = []
    for shape, values in rows:
        if not isinstance(shape, QgsGeometry):
            points = [QgsPointXY(*p) for p in shape]
            shape = (QgsGeometry.fromPolygonXY([points]) if kind == "Polygon"
                     else QgsGeometry.fromPolylineXY(points) if kind == "LineString"
                     else QgsGeometry.fromPointXY(points[0]))
        feature = QgsFeature(layer.fields())
        feature.setGeometry(shape)
        feature.setAttributes(values)
        made.append(feature)
    layer.dataProvider().addFeatures(made)
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.layerName = name
    options.actionOnExistingFile = (
        QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer if path.exists()
        else QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile)
    error = QgsVectorFileWriter.writeAsVectorFormatV3(
        layer, str(path), QgsProject.instance().transformContext(), options)
    if error[0] != QgsVectorFileWriter.WriterError.NoError:
        raise SystemExit(f"{name}: {error[1]}")


# Rasters -----------------------------------------------------------------


def window(sources, out, box, cell: float, cache: Path, **more) -> None:
    """Read a small part of a large picture. A finished part is kept for the next run."""
    name = Path(str(out)).name
    kept, part = cache / name, cache / f"part_{name}"
    if not kept.is_file():
        gdal.Warp(str(part), sources, dstSRS=UTM, outputBounds=box, outputBoundsSRS="EPSG:4326",
                  xRes=cell, yRes=cell, resampleAlg="bilinear", **more)
        part.replace(kept)
    gdal.FileFromMemBuffer(f"/vsimem/copy_{name}", kept.read_bytes())
    gdal.CopyFile(f"/vsimem/copy_{name}", str(out))


SMALL = ["COMPRESS=DEFLATE", "PREDICTOR=2", "TILED=YES"]
PICTURE = ["COMPRESS=JPEG", "PHOTOMETRIC=YCBCR", "JPEG_QUALITY=80", "TILED=YES"]


def sentinel(out: Path, cache: Path, pool) -> None:
    items = {s: json.loads(fetch(STAC + scene, cache)) for s, (scene, _day) in SCENES.items()}
    waiting = []
    for season, item in items.items():
        assets = item["assets"]
        for part, box, cell in (("wide", WIDE, 20), ("near", NEAR, 10)):
            waiting.append(pool.submit(
                window, f"/vsicurl/{assets['visual']['href']}", out / f"{season}_{part}.tif",
                box, cell, cache, creationOptions=PICTURE,
                srcNodata="None"))  # very dark water is a colour here, not a gap
        for band in ("nir", "swir16"):
            waiting.append(pool.submit(
                window, f"/vsicurl/{assets[band]['href']}", f"/vsimem/{season}_{band}.tif",
                WIDE, 20, cache, outputType=gdal.GDT_Float32))
    for job in waiting:
        job.result()
    for season, item in items.items():
        about = item["properties"]
        bands = []
        for band in ("nir", "swir16"):
            bands.append(gdal.Open(f"/vsimem/{season}_{band}.tif").ReadAsArray())
        # Newer scenes carry an offset of 1000, unless the archive already took it off.
        baseline = float(about.get("s2:processing_baseline", "0"))
        offset = 1000 if baseline >= 4 and not about.get("earthsearch:boa_offset_applied") else 0
        nir, swir = (b - offset for b in bands)
        index = (nir - swir) / (nir + swir).clip(1)
        save(index.clip(-1, 1), f"/vsimem/{season}_nir.tif", out / f"moisture_{season}.tif")


def save(values, like: str, path: Path) -> None:
    """Whole hundredths, so the file stays small."""
    model = gdal.Open(like)
    made = gdal.GetDriverByName("GTiff").Create(
        str(path), model.RasterXSize, model.RasterYSize, 1, gdal.GDT_Int16, SMALL)
    made.SetGeoTransform(model.GetGeoTransform())
    made.SetProjection(model.GetProjection())
    band = made.GetRasterBand(1)
    band.WriteArray((values * 100).round().astype("int16"))
    band.SetNoDataValue(-32768)
    made.FlushCache()


def built_up(out: Path, cache: Path) -> None:
    """Share of each 100 m cell that is built, in percent."""
    for year in (1990, 2020):
        url = GHSL.format(year)
        archive = f"/vsimem/built_{year}.zip"
        gdal.FileFromMemBuffer(archive, fetch(url, cache))
        inside = next(n for n in gdal.ReadDir(f"/vsizip/{archive}") if n.endswith(".tif"))
        held = f"/vsimem/built_{year}.tif"
        window(f"/vsizip/{archive}/{inside}", held, WIDE, 100, cache, outputType=gdal.GDT_Float32)
        save(gdal.Open(held).ReadAsArray().clip(0, 10000) / 10000, held,
             out / f"built_{year}.tif")


def elevation(out: Path, cache: Path) -> None:
    window([f"/vsicurl/{DEM.format(t)}" for t in DEM_TILES], out / "elevation.tif", WIDE, 30,
           cache, outputType=gdal.GDT_Int16, creationOptions=SMALL)


# The project -------------------------------------------------------------


def ramp(layer: QgsRasterLayer, stops: list) -> None:
    shade = QgsColorRampShader(stops[0][0], stops[-1][0])
    shade.setColorRampType(QgsColorRampShader.Type.Interpolated)
    shade.setColorRampItemList(
        [QgsColorRampShader.ColorRampItem(v, QColor(*c), label) for v, c, label in stops])
    shader = QgsRasterShader()
    shader.setRasterShaderFunction(shade)
    layer.setRenderer(QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, shader))


MOISTURE = [(-30, (166, 97, 26), "Dry"), (0, (245, 239, 220), "0"), (35, (1, 102, 94), "Moist")]
BUILT = [(0, (255, 255, 255, 0), "0%"), (8, (254, 217, 142, 170), "8%"),
         (45, (153, 52, 4, 220), "45% or more")]


def make_project(out: Path, pictures: dict) -> None:
    project = QgsProject.instance()
    project.setFileName(str(out / "monavale.qgz"))
    project.setTitle("Monavale Vlei")
    project.setCrs(QgsCoordinateReferenceSystem(UTM))
    project.setFilePathStorage(project.filePathStorage().__class__.Relative)
    data = out / "data"

    def add(layer, role, theme=None):
        if not layer.isValid():
            raise SystemExit(f"{layer.name()} did not open")
        project.addMapLayer(layer, False)
        project.layerTreeRoot().addLayer(layer)
        roles.set_role(layer, role)
        if theme:
            ramp(layer, theme)
        return layer

    def vector(name, title, role):
        return add(QgsVectorLayer(f"{data / 'monavale.gpkg'}|layername={name}", title), role)

    def raster(name, title, theme=None):
        return add(QgsRasterLayer(str(data / f"{name}.tif"), title), roles.BACKGROUND, theme)

    wet_day, dry_day = SCENES["wet"][1], SCENES["dry"][1]
    site = vector("site", "Monavale Vlei Ramsar site", roles.POINTS)
    site.renderer().setSymbol(QgsMarkerSymbol.createSimple(
        {"name": "circle", "color": "#E3B23C", "outline_color": "#1E1A17", "size": "4.5"}))
    river = vector("downstream", "Stream and river to Lake Chivero", roles.ROUTE)
    river.renderer().setSymbol(QgsLineSymbol.createSimple(
        {"line_color": "#38B6FF", "line_width": "0.9", "capstyle": "round"}))
    water = vector("lake", "Lake Chivero", roles.BOUNDARY)
    water.renderer().setSymbol(QgsFillSymbol.createSimple(
        {"color": "0,144,200,70", "outline_color": "#38B6FF", "outline_width": "0.5"}))
    roads = vector("roads", "Roads", roles.LINES)
    roads.renderer().setSymbol(QgsLineSymbol.createSimple(
        {"line_color": "#FFFFFF", "line_width": "0.35"}))
    buildings = vector("buildings", "Buildings", roles.ZONE)
    buildings.renderer().setSymbol(QgsFillSymbol.createSimple(
        {"color": "#B7441D", "outline_style": "no"}))
    moist = {s: raster(f"moisture_{s}", f"Water index, {d}", MOISTURE)
             for s, d in (("wet", wet_day), ("dry", dry_day))}
    built = {y: raster(f"built_{y}", f"Built-up share, {y}", BUILT) for y in (1990, 2020)}
    view = {f"{s}_{p}": raster(f"{s}_{p}", f"Satellite picture, {d}{extra}")
            for s, d in (("wet", wet_day), ("dry", dry_day))
            for p, extra in (("near", ", close"), ("wide", ""))}
    height = raster("elevation", "Elevation")

    def shown(name, *layers):
        record = QgsMapThemeCollection.MapThemeRecord()
        record.setLayerRecords([QgsMapThemeCollection.MapThemeLayerRecord(y) for y in layers])
        project.mapThemeCollection().insert(name, record)
        return [y.id() for y in layers]

    sat = [view["wet_near"], view["wet_wide"]]
    themes = {
        "The vlei": shown("The vlei", site, river, roads, buildings, *sat),
        "After the rains": shown("After the rains", site, river, moist["wet"]),
        "Dry season": shown("Dry season", site, river, moist["dry"]),
        "Built-up 1990": shown("Built-up 1990", site, river, built[1990], view["dry_wide"]),
        "Built-up 2020": shown("Built-up 2020", site, river, built[2020], view["dry_wide"]),
        "Downstream": shown("Downstream", site, river, water, view["wet_wide"]),
    }
    to_utm = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"),
                                    QgsCoordinateReferenceSystem(UTM), project)

    def look(theme, lon, lat, wide_m):
        centre = to_utm.transform(QgsPointXY(lon, lat))
        x, y = wide_m / 2, wide_m * 0.36
        return MapView(centre.x() - x, centre.y() - y, centre.x() + x, centre.y() + y, UTM,
                       layers=themes[theme], theme=theme)

    lon, lat = RAMSAR
    chapters = [
        Chapter(title="A wetland inside a city", place_name="Monavale, Harare",
                view=look("The vlei", lon, lat - 0.004, 3400), layout=LAYOUT_FULL,
                image=pictures["sedge.jpg"]["image"]),
        Chapter(title="Wet season, dry season", place_name="Monavale, Harare",
                view=look("After the rains", lon, lat - 0.004, 5200), layout=LAYOUT_SWIPE,
                swipe_theme_before="After the rains", swipe_theme_after="Dry season",
                show_legend=True, image=pictures["yellow-warbler.jpg"]["image"]),
        Chapter(title="Birds in the long grass", place_name="Monavale, Harare",
                view=look("The vlei", 31.0083, -17.8095, 2000), layout=LAYOUT_SIDE,
                image=pictures["striped-crake.jpg"]["image"]),
        Chapter(title="The city grew around it", place_name="North-west Harare",
                view=look("Built-up 2020", lon - 0.01, lat - 0.01, 12000), layout=LAYOUT_SWIPE,
                swipe_theme_before="Built-up 1990", swipe_theme_after="Built-up 2020",
                show_legend=True, image=pictures["harare-from-the-air.jpg"]["image"]),
        Chapter(title="Where the water goes", place_name="West of Harare",
                view=look("Downstream", 30.9131, -17.8601, 14000), layout=LAYOUT_SIDE,
                image=pictures["water-hyacinth.jpg"]["image"]),
        Chapter(title="The lake at the end", place_name="Lake Chivero",
                view=look("Downstream", 30.815, -17.902, 13000), layout=LAYOUT_FULL,
                image=pictures["fish-eagle.jpg"]["image"]),
    ]
    alts = (
        "Satellite picture of open green land with houses and roads on every side.",
        "Two maps of the water index: green after the rains, brown in the dry season.",
        "Close satellite picture of the vlei, with a marker on the Ramsar site.",
        "Two maps of built-up land around the vlei: 1990, and a denser 2020.",
        "Satellite picture with a blue line running south-west from the vlei across Harare.",
        "Satellite picture of Lake Chivero, with the blue line of the river reaching it.",
    )
    for chapter, alt in zip(chapters, alts):
        chapter.map_alt = alt
    chapters[1].map_caption = f"Left: {wet_day}. Right: {dry_day}."
    chapters[3].map_caption = "Left: 1990. Right: 2020."

    story = Story(language="en", chapters=chapters, theme_id="afina-classic")
    story.drivers = [
        Driver(metric=metrics.CHANGE, label="Built-up change, 1990 to 2020",
               layer_id=built[1990].id(), params={"layer_after": built[2020].id()},
               unit="percentage points", effect="tense"),
        Driver(metric=metrics.CHANGE, label="Water index lost by the dry season",
               layer_id=moist["dry"].id(), params={"layer_after": moist["wet"].id()},
               unit="points", effect="tense", weight=0.5),
        Driver(metric=metrics.ROUTE_DISTANCE, label="Distance downstream", layer_id=river.id(),
               effect="tense"),
    ]
    prepared = metrics.prepare(story, project)
    measured = metrics.measure(prepared)
    scoring.score_story(story, measured)
    values = [[measured[d.id][c.id][0] for c in chapters] for d in story.drivers]
    write_words(story, built, moist, values, pictures, height, river)
    storage.save_to_project(story, project)

    project.mapThemeCollection().applyTheme("The vlei", project.layerTreeRoot(),
                                            _tree_model(project))
    first = chapters[0].view
    project.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(
        QgsRectangle(first.xmin, first.ymin, first.xmax, first.ymax), project.crs()))
    # QGIS would write this computer's user name into the file.
    QgsSettings().setValue("core/projects/anonymize_saved_projects", True)
    details = project.metadata()
    details.setAuthor("AFINA Environmental and Marketing Consultants")
    project.setMetadata(details)
    if not project.write():
        raise SystemExit(project.error())


def _tree_model(project):
    from qgis.core import QgsLayerTreeModel

    make_project.model = QgsLayerTreeModel(project.layerTreeRoot())
    return make_project.model


def mean(layer, view: MapView) -> float:
    box = QgsRectangle(view.xmin, view.ymin, view.xmax, view.ymax)
    return layer.dataProvider().bandStatistics(1, extent=box).mean


def write_words(story, built, moist, values, pictures, height, river) -> None:
    """The words take their numbers from the layers, so the two can't disagree."""
    one, two, three, four, five, six = story.chapters
    start = next(river.getFeatures()).geometry()
    ends = [start.interpolate(0).asPoint(), start.interpolate(start.length()).asPoint()]
    high, low = (height.dataProvider().sample(_utm(p), 1)[0] for p in ends)
    km = values[2]
    wet, dry = (mean(moist[s], two.view) / 100 for s in ("wet", "dry"))
    before, after = (mean(built[y], four.view) for y in (1990, 2020))
    print(f"index {wet:.2f} {dry:.2f} built {before:.1f} {after:.1f} km {km} m {high} {low}")

    story.intro.title = "Monavale Vlei: the wetland Harare drinks from"
    story.intro.subtitle = "A small grassland, a thirsty city, and the stream between them"
    story.intro.author = "Danaus demo project"
    story.intro.date = "December 2025"
    story.intro.cover = pictures["cuckoo-finch.jpg"]["image"]
    one.body_html = (
        "<p>A vlei is a shallow grassland that holds water in the rains. This one lies among the "
        "houses of north-west Harare.</p><p>Monavale became a Ramsar site, a wetland of "
        "international importance, on 3 May 2013. Its record lists what the vlei does: it stores "
        "water, cleans it, and lets it sink into the ground.</p>")
    two.body_html = (
        "<p>Drag the line across the map. Green is moist; brown is dry.</p><p>In early April, as "
        f"the rains end, the water index over this view averages {wet:.2f}. By mid-October it is "
        f"{dry:.2f}. The index reads the water in plants and soil, not open water.</p>")
    three.body_html = (
        "<p>This striped crake was photographed on the vlei in December 2018, in the rains. It is "
        "a shy bird of wet grass.</p><p>The Ramsar record also names the Cape clawless otter, "
        "which is near threatened, among the animals the wetland supports.</p>")
    four.body_html = (
        "<p>Drag the line to go from 1990 to 2020. The darker the orange, the more of the "
        f"land is built on. In this view, buildings covered about "
        f"{before:.0f}% of the land in 1990 and about {after:.0f}% in 2020.</p><p>These are "
        "estimates made from satellite pictures, in squares 100 metres wide.</p>")
    five.body_html = (
        "<p>From the vlei the water runs south-west. OpenStreetMap calls the first part the "
        "Avondale Stream; the river it feeds is widely called the Marimba.</p><p>Here, about "
        f"{km[4]:.0f} km downstream by the mapped line, the water hyacinth in the photo was "
        "growing. It spreads fast in water rich in nutrients.</p>")
    six.body_html = (
        f"<p>After about {_length(river):.0f} km and a drop of about {round(high - low, -1):.0f} "
        "metres, the mapped river reaches Lake Chivero, Harare's main source of water.</p>"
        "<p>What happens on a small wetland in the suburbs does not stay there.</p>")
    story.closing.credits = "Photos: " + "; ".join(
        f"{p['image'].caption.split(',')[0]} by {p['credit']} ({p['licence']})"
        for p in pictures.values()) + "."
    story.closing.data_sources = (
        "Map data © OpenStreetMap contributors (ODbL). Contains modified Copernicus Sentinel data "
        "2025. Elevation: Copernicus DEM GLO-30, © DLR e.V. 2010-2014 and © Airbus Defence and "
        "Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA. Built-up "
        "land: GHS-BUILT-S R2023A, European Commission, Joint Research Centre (CC BY 4.0). Site: "
        "Ramsar Sites Information Service, site 2107.")
    story.sources = [RAMSAR_PAGE, RIVER_PAGE]


def _utm(point):
    return QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"),
                                  QgsCoordinateReferenceSystem(UTM),
                                  QgsProject.instance()).transform(QgsPointXY(point))


def _length(river) -> float:
    line = next(river.getFeatures()).geometry()
    line.transform(QgsCoordinateTransform(river.crs(), QgsCoordinateReferenceSystem(UTM),
                                          QgsProject.instance()))
    return line.length() / 1000


def write_sources(out: Path, pictures: dict) -> None:
    rows = "\n".join(
        f"| `photos/{name}` | {html.unescape(p['title'])} | {p['credit']} | "
        f"[{p['licence']}]({p['licence_url']}) | [Commons page]({p['page']}) |"
        for name, p in pictures.items())
    (out / "SOURCES.md").write_text(f"""# Monavale Vlei: sources and licences

Built by `scripts/build_monavale.py`. Run it again to download everything afresh.
These files keep their own licences, listed here. The plugin's GPL does not cover them.

## Photos

Each was made smaller and saved without its camera data. Nothing else was changed.

| File | Title | Photographer | Licence | Source |
| --- | --- | --- | --- | --- |
{rows}

## Map data

| File | What it is | Licence and credit |
| --- | --- | --- |
| `data/monavale.gpkg`: roads, buildings, downstream, lake | OpenStreetMap, through its API | \
[ODbL 1.0](https://opendatacommons.org/licenses/odbl/), © OpenStreetMap contributors |
| `data/monavale.gpkg`: site | [Ramsar site 2107]({RAMSAR_PAGE}), point 17°48'22"S 31°00'26"E | \
Ramsar Sites Information Service |
| `data/wet_*.tif`, `data/moisture_wet.tif` | Sentinel-2 scene `{SCENES['wet'][0]}`, \
{SCENES['wet'][1]} | Contains modified Copernicus Sentinel data 2025 |
| `data/dry_*.tif`, `data/moisture_dry.tif` | Sentinel-2 scene `{SCENES['dry'][0]}`, \
{SCENES['dry'][1]} | Contains modified Copernicus Sentinel data 2025 |
| `data/elevation.tif` | Copernicus DEM GLO-30 | Produced using Copernicus WorldDEM-30 © DLR e.V. \
2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the \
European Union and ESA; all rights reserved |
| `data/built_1990.tif`, `data/built_2020.tif` | GHS-BUILT-S R2023A, share of each 100 m square | \
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), European Commission, Joint Research \
Centre |

`moisture_*.tif` is (B08 - B11) / (B08 + B11), times 100. It reads water in plants and soil.

## Facts in the story

- Ramsar status, date, and what the wetland does: [Ramsar site 2107]({RAMSAR_PAGE}).
- The Marimba River and Lake Chivero as Harare's main water source: [Mongabay]({RIVER_PAGE}).
- Every number about water, buildings, distance and height is measured from the files above.

## Known limits

- OpenStreetMap has no outline for the vlei, so the project shows the Ramsar point, not a boundary.
- The wet-season picture is from the end of the rains. Earlier scenes were too cloudy.
""", encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", default=str(ROOT / "tests" / "data" / "monavale"))
    parser.add_argument("--cache", default=tempfile.mkdtemp(prefix="monavale-"))
    args = parser.parse_args()
    out, cache = Path(args.output).resolve(), Path(args.cache).resolve()
    data = out / "data"
    data.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    (data / "monavale.gpkg").unlink(missing_ok=True)

    app = QgsApplication([], True)
    app.initQgis()
    pictures = photos(out, cache)
    print("photos")
    roads, houses = near_features(cache)
    store = data / "monavale.gpkg"
    write_layer(store, "roads", "LineString", ["name", "kind"], roads)
    write_layer(store, "buildings", "Polygon", ["kind"], houses)
    write_layer(store, "downstream", "LineString", ["name"],
                [(downstream(cache), ["Monavale to Lake Chivero"])])
    write_layer(store, "lake", "MultiPolygon", ["name"], [(lake(cache), ["Lake Chivero"])])
    write_layer(store, "site", "Point", ["name"], [([RAMSAR], ["Monavale Vlei"])])
    print("map data")
    with ThreadPoolExecutor(4) as pool:
        rest = [pool.submit(built_up, data, cache), pool.submit(elevation, data, cache)]
        sentinel(data, cache, pool)
        for job in rest:
            job.result()
    print("rasters")
    make_project(out, pictures)
    write_sources(out, pictures)
    print(f"done: {out}", flush=True)
    QgsProject.instance().clear()
    os._exit(0)  # QGIS can crash while closing from a script; everything is written


if __name__ == "__main__":
    main()
