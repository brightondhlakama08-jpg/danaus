# SPDX-License-Identifier: GPL-2.0-or-later
"""Plugin loads, builds its dock and dialogs, and unloads cleanly."""

import configparser
from pathlib import Path

from danaus.core import storage

PLUGIN_DIR = Path(__file__).resolve().parent.parent / "danaus"


def test_metadata_complete():
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(PLUGIN_DIR / "metadata.txt", encoding="utf-8")
    meta = parser["general"]
    for key in (
        "name", "qgisMinimumVersion", "description", "about", "version", "author",
        "email", "repository", "tracker", "icon", "experimental",
    ):
        assert meta.get(key), key
    assert "supportsQt6" not in meta  # QGIS 4 dropped it, and its site asks for it to go
    assert meta["qgisMaximumVersion"] == "4.99"
    assert meta["name"] == "Danaus"
    assert "QGIS" not in meta["name"] and "Claude" not in meta["name"]
    assert meta["experimental"] == "True"
    assert meta["qgisMinimumVersion"] == "3.28"
    assert (PLUGIN_DIR / meta["icon"]).exists()
    assert (PLUGIN_DIR / "LICENSE").read_text().find("GNU GENERAL PUBLIC LICENSE") >= 0


def _alpha(image, x, y):
    return image.pixelColor(x, y).alpha()


def test_plugin_manager_icon_is_the_supplied_64px_png():
    from qgis.PyQt.QtGui import QImage

    parser = configparser.ConfigParser(interpolation=None)
    parser.read(PLUGIN_DIR / "metadata.txt", encoding="utf-8")
    image = QImage(str(PLUGIN_DIR / parser["general"]["icon"]))
    assert (image.width(), image.height()) == (64, 64)


def test_every_detail_level_is_rendered(qgis_app):
    from danaus.ui import brand

    for stem, sizes in (
        ("mark-small", brand.SMALL),
        ("mark-medium", brand.MEDIUM),
        ("mark", brand.FULL),
        ("wordmark", brand.WORDMARK),
        ("name", brand.NAME),
    ):
        for dark in ("", "-reversed"):
            for size in sizes:
                assert (PLUGIN_DIR / "icons" / f"{stem}{dark}-{size}.png").exists()


def test_icons_are_transparent_outside_the_mark_and_drawn_inside(qgis_app):
    from qgis.PyQt.QtGui import QImage

    image = QImage(str(PLUGIN_DIR / "icons" / "mark-small-24.png"))
    assert _alpha(image, 0, 23) == 0  # a corner
    assert _alpha(image, 12, 12) == 0  # inside the D
    assert _alpha(image, 5, 12) > 0  # the stem


def test_size_picks_the_brand_detail_level(qgis_app, monkeypatch):
    from danaus.ui import brand

    seen = []
    monkeypatch.setattr(brand, "_scaled", lambda stem, sizes, width: seen.append(stem) or None)
    brand.mark_pixmap(24, dark=False)
    brand.mark_pixmap(64, dark=False)
    brand.mark_pixmap(128, dark=True)
    assert seen == ["mark-small", "mark-medium", "mark-reversed"]


def test_toolbar_icon_follows_the_theme(qgis_app):
    from danaus.ui import brand

    light = brand.icon(dark=False).pixmap(24, 24).toImage()
    dark = brand.icon(dark=True).pixmap(24, 24).toImage()
    assert light != dark


def test_brand_svgs_match_the_brand_kit():
    """The plugin's marks are the ones scripts/build_brand.py drew into docs/brand."""
    kit = PLUGIN_DIR.parent / "docs" / "brand"
    for name in ("danaus-mark-small.svg", "danaus-mark-medium.svg", "danaus-mark.svg"):
        assert (PLUGIN_DIR / "icons" / name).read_bytes() == (kit / name).read_bytes()
    icons = PLUGIN_DIR / "icons"
    supplied, medium = (icons / n for n in ("danaus-plugin-icon-64.png", "mark-medium-64.png"))
    assert supplied.read_bytes() == medium.read_bytes()


def test_old_name_is_gone_outside_the_changelog_and_migration():
    """The rename is complete: the previous name appears only where it must."""
    import re

    allowed = {
        "CHANGELOG.md",
        "PLAN-danaus.md",
        "danaus/core/migrate_legacy.py",
        "tests/test_migrate_legacy.py",
        "tests/test_plugin_ui.py",
        "danaus/metadata.txt",  # its changelog= entry
    }
    root = PLUGIN_DIR.parent
    skip = {".git", ".venv", ".venv-ltr", "node_modules", "danaus-handoff", ".qgis-settings",
            "dist", "test-results", "fixtures", "__pycache__", ".pytest_cache", ".ruff_cache",
            "sound_sources"}
    files = [
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and not skip.intersection(path.relative_to(root).parts)
    ]
    hits = []
    for name in files:
        path = root / name
        binary = path.suffix in (".png", ".jpg", ".m4a", ".woff2")
        if name in allowed or not path.is_file() or binary:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if re.search("ngano", text, re.I) or re.search("ngano", name, re.I):
            hits.append(name)
    assert hits == []
    metadata = (PLUGIN_DIR / "metadata.txt").read_text(encoding="utf-8")
    before_changelog = metadata.split("changelog=")[0]
    assert "ngano" not in before_changelog.lower()


def test_product_name_never_contains_qgis():
    from danaus.constants import DESCRIPTION, PRODUCT_NAME

    assert PRODUCT_NAME == "Danaus" and "qgis" not in PRODUCT_NAME.lower()
    assert DESCRIPTION == "Story maps for QGIS"


def _contrast(a, b):
    from qgis.PyQt.QtGui import QColor

    def lum(hex_):
        c = QColor(hex_)
        vals = [c.redF(), c.greenF(), c.blueF()]
        vals = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in vals]
        return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]

    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_ink_stays_readable_on_light_and_dark_themes(qgis_app):
    from qgis.PyQt.QtGui import QColor, QPalette
    from qgis.PyQt.QtWidgets import QApplication

    from danaus.ui import brand

    original = QApplication.palette()
    try:
        for window in ("#2B2B2B", "#F0F0F0"):
            palette = QPalette(original)
            palette.setColor(QPalette.ColorRole.Window, QColor(window))
            QApplication.setPalette(palette)
            assert _contrast(brand.ink(), window) >= 4.5
            assert _contrast(brand.muted(), window) >= 4.5
            assert brand.is_dark() == (window == "#2B2B2B")
    finally:
        QApplication.setPalette(original)


def test_plugin_load_dock_and_unload(qgis_iface, project, settings, sample_story):
    import danaus

    settings.show_welcome = False
    plugin = danaus.classFactory(qgis_iface)
    plugin.initGui()
    storage.save_to_project(sample_story, project)
    plugin.action.setChecked(True)
    dock = plugin.dock
    assert dock is not None
    assert plugin.controller.story == sample_story
    assert dock.title_edit.text() == "Harare wetlands"
    assert dock.chapter_list.count() == 2
    assert dock.make_button.text() == "Make my story"
    assert [dock.add_button.text(), dock.publish_button.text()] == ["Add chapter", "Publish"]

    plugin.unload()
    assert plugin.dock is None and plugin.action is None


def test_dialogs_build(qgis_parent, settings, sample_story):
    from danaus.ui.about import AboutDialog
    from danaus.ui.chapter_editor import ChapterEditor
    from danaus.ui.settings_dialog import SettingsDialog
    from danaus.ui.story_editor import NewStoryDialog, StoryEditor
    from danaus.ui.welcome import WelcomeDialog

    for dlg in (
        WelcomeDialog(qgis_parent),
        AboutDialog(qgis_parent),
        SettingsDialog(qgis_parent),
        NewStoryDialog(qgis_parent),
        StoryEditor(sample_story, qgis_parent),
        ChapterEditor(sample_story.chapters[0], qgis_parent),
    ):
        dlg.show()
        dlg.close()

    dlg = SettingsDialog(qgis_parent, settings)
    assert "end" in dlg.footer.text()  # a note: the choice is made when publishing online


def test_no_hardcoded_product_name_in_user_text():
    """Rule: a rename is one change. User-facing Python strings use PRODUCT_NAME."""
    import re

    allowed = {"DanausPlugin", "DanausDock"}
    hits = []
    for path in list((PLUGIN_DIR / "ui").glob("*.py")) + [PLUGIN_DIR / "plugin.py"]:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("#") or "setObjectName" in line:
                continue
            for literal in re.findall(r"""["'][^"']*Danaus[^"']*["']""", line):
                if not any(a in literal for a in allowed):
                    hits.append(f"{path.name}:{n}: {literal}")
    assert hits == []


def test_metadata_name_matches_constant():
    from danaus.constants import PRODUCT_NAME

    parser = configparser.ConfigParser(interpolation=None)
    parser.read(PLUGIN_DIR / "metadata.txt", encoding="utf-8")
    assert parser["general"]["name"] == PRODUCT_NAME
