# SPDX-License-Identifier: GPL-2.0-or-later
"""Build the files of the bundled themes from each theme.json.

Run with scripts/qgis-python.bat scripts/build_themes.py
For each theme in danaus/themes/bundled/ this writes:
  styles/<role>.qml   from the role's web style
  print/report.qpt    an A4 landscape layout in the theme's fonts and colours
  thumbnail.png       the Rukato practice data in the theme (offline, no basemap)
  fonts/              Jost and its OFL licence, when the theme uses Jost
theme.json is the source and is never changed by this script.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="danaus-themes-")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from qgis.core import QgsApplication, QgsProject, QgsRectangle, QgsVectorLayer  # noqa: E402
from qgis.PyQt.QtGui import QFontDatabase  # noqa: E402

from danaus import roles  # noqa: E402
from danaus.themes import author, styles  # noqa: E402
from danaus.themes.package import BUNDLED_DIR, load_dir  # noqa: E402

FONT_SOURCE = ROOT / "third_party" / "jost"
PRACTICE = ROOT / "tests" / "fixtures" / "rukato" / "rukato_practice.qgz"


def copy_fonts(theme_dir: Path, data: dict) -> None:
    files = {f["file"] for f in data["tokens"]["fonts"].values() if f.get("file")}
    for name in files:
        target = theme_dir / name
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(FONT_SOURCE / Path(name).name, target)
        shutil.copyfile(FONT_SOURCE / "OFL.txt", target.parent / "OFL.txt")


def write_thumbnail(theme_dir: Path, data: dict, theme) -> None:
    project = QgsProject()
    project.read(str(PRACTICE))
    layers = [node.layer() for node in project.layerTreeRoot().findLayers()
              if node.layer() is not None and node.isVisible()]
    csv = PRACTICE.parent / "data" / "water_points.csv"
    water = QgsVectorLayer(
        f"file:///{csv.as_posix()}?delimiter=,&xField=_gps_longitude&yField=_gps_latitude"
        "&crs=EPSG:4326", "water_points", "delimitedtext")
    roles.set_role(water, roles.POINTS)
    project.addMapLayer(water)
    shown = [water] + [lyr for lyr in layers if roles.role_of(lyr) != roles.BACKGROUND
                       and lyr.name() != "services"]
    styles.apply_theme(theme, shown)
    roles.colour_points_by(water, "status", theme.palette, base=water.renderer().symbol())
    extent = QgsRectangle()
    for layer in shown:
        if roles.role_of(layer) == roles.BOUNDARY:
            extent.combineExtentWith(layer.extent())
    extent = (extent.buffered(extent.width() * 0.04) if not extent.isEmpty()
              else shown[0].extent())
    image = author.draw(data, shown, extent, project.crs(),
                        kicker="RUKATO WARD 7 · PRACTICE DATA",
                        title="Water points we can count on")
    image.save(str(theme_dir / data["thumbnail"]), "PNG")


def main() -> int:
    app = QgsApplication([], False)
    app.initQgis()
    QFontDatabase.addApplicationFont(str(FONT_SOURCE / "Jost-Variable.ttf"))
    built = []
    for theme_dir in sorted(p for p in BUNDLED_DIR.iterdir() if (p / "theme.json").is_file()):
        data = json.loads((theme_dir / "theme.json").read_text(encoding="utf-8"))
        copy_fonts(theme_dir, data)
        author.write_styles(theme_dir, data)
        author.write_qpt(theme_dir, data)
        (theme_dir / data["thumbnail"]).write_bytes(b"")  # placeholder so the package loads
        theme = load_dir(theme_dir)
        write_thumbnail(theme_dir, data, theme)
        load_dir(theme_dir)  # the finished package must be valid
        built.append(data["id"])
    print("built:", ", ".join(built))
    app.exitQgis()
    return 0


if __name__ == "__main__":
    sys.exit(main())
