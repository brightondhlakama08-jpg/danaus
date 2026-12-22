# SPDX-License-Identifier: GPL-2.0-or-later
"""Learn, the practice project, and the plugin zip."""

import importlib.util
import re
import shutil
import zipfile
from pathlib import Path

import pytest
from qgis.PyQt.QtWidgets import QMessageBox

from danaus import practice
from danaus.ui import learn_dialog
from danaus.ui.learn_dialog import LearnDialog, choose_practice

ROOT = Path(__file__).resolve().parent.parent
RUKATO = ROOT / "tests" / "fixtures" / "rukato"
spec = importlib.util.spec_from_file_location("package", ROOT / "scripts" / "package.py")
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


# Finding the pack ----------------------------------------------------------------------------

@pytest.mark.parametrize("place", ["", "Rukato_practice_pack", "Rukato_practice_pack (1)",
                                   "Rukato_practice_pack/Rukato_practice_pack"])
def test_the_pack_is_found_however_it_was_unzipped(tmp_path, place):
    folder = tmp_path / place
    folder.mkdir(parents=True, exist_ok=True)
    (folder / practice.PROJECT).write_bytes(b"x")
    assert practice.find([str(tmp_path)]) == (folder / practice.PROJECT, None)


def test_the_last_one_opened_comes_first_while_it_exists(tmp_path):
    (tmp_path / practice.PROJECT).write_bytes(b"x")
    mine = tmp_path / "course" / practice.PROJECT
    mine.parent.mkdir()
    mine.write_bytes(b"x")
    assert practice.find([str(tmp_path)], str(mine))[0] == mine
    mine.unlink()
    assert practice.find([str(tmp_path)], str(mine))[0] == tmp_path / practice.PROJECT


def test_nothing_found(tmp_path):
    assert practice.find([str(tmp_path), "", str(tmp_path / "missing")]) == (None, None)


@pytest.fixture
def pack_zip(tmp_path):
    """The pack, zipped as the training page has it: inside one folder."""
    made = tmp_path / "Rukato_practice_pack.zip"
    with zipfile.ZipFile(made, "w") as archive:
        for path in RUKATO.rglob("*"):
            if path.is_file():
                archive.write(path, f"Rukato_practice_pack/{path.relative_to(RUKATO).as_posix()}")
    return made


def test_the_zip_is_unzipped_beside_itself_and_replaces_nothing(pack_zip):
    assert practice.find([str(pack_zip.parent)]) == (None, pack_zip)
    first, second = practice.unzip(pack_zip), practice.unzip(pack_zip)
    assert first.read_bytes() == second.read_bytes() == (RUKATO / practice.PROJECT).read_bytes()
    assert first != second
    assert (first.parent / "data" / "water_points.csv").is_file()
    assert not list(pack_zip.parent.glob(".danaus-*"))


@pytest.mark.parametrize("name", ["../out.txt", "/out.txt", "C:/out.txt", "a\\..\\..\\out.txt"])
def test_a_zip_that_writes_elsewhere_is_refused(tmp_path, name):
    folder = tmp_path / "in"
    folder.mkdir()
    bad = folder / "Rukato_practice_pack.zip"
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr(practice.PROJECT, "x")
        info = zipfile.ZipInfo("placeholder")
        info.filename = name
        archive.writestr(info, "x")
    if "\\" in name:  # Python turns these into / on Windows, and .. is still refused
        assert ".." in name
    with pytest.raises(practice.PackError, match="safe"):
        practice.unzip(bad)
    assert [p.name for p in tmp_path.rglob("*") if p.is_file()] == [bad.name]


def test_a_wrong_or_damaged_zip_is_said_plainly(tmp_path):
    wrong, broken = tmp_path / "a.zip", tmp_path / "b.zip"
    with zipfile.ZipFile(wrong, "w") as archive:
        archive.writestr("holiday.jpg", "x")
    broken.write_bytes(b"PK not a zip")
    with pytest.raises(practice.PackError, match="isn't the Rukato"):
        practice.unzip(wrong)
    with pytest.raises(practice.PackError, match="damaged"):
        practice.unzip(broken)


# The windows ---------------------------------------------------------------------------------

def test_the_guide_works_offline_and_uses_the_real_button_names(qgis_parent):
    dialog = LearnDialog(qgis_parent)
    assert "Your first story" in dialog.guide.toPlainText()
    code = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "danaus").rglob("*.py"))
    # Words the guide shows in bold that aren't buttons of ours: headings, fields, QGIS's own menus.
    ours = set(re.findall(r"\*\*([^*]+)\*\*", learn_dialog.GUIDE.read_text(encoding="utf-8")))
    names = {n.replace("\n", " ").replace("More > ", "").rstrip(":") for n in ours}
    names = {re.sub(r"\s+", " ", n) for n in names if not n.endswith(".")
             or n.endswith("…")} - {"Project > Properties > CRS", "Photo", "Before and after"}
    missing = [n for n in names if f'"{n}"' not in code]
    assert not missing


def test_learn_can_open_the_practice_project(qgis_parent):
    dialog = LearnDialog(qgis_parent)
    dialog.practice_button.click()
    assert dialog.practice_wanted


def test_the_training_page_waits_for_a_real_address(qgis_parent, monkeypatch):
    dialog = LearnDialog(qgis_parent)
    assert dialog.training_button.isEnabled() == learn_dialog.training_ready()
    monkeypatch.setattr(learn_dialog, "TRAINING_URL", "https://example.org/learn")
    opened = []
    monkeypatch.setattr(learn_dialog.QDesktopServices, "openUrl",
                        lambda url: opened.append(url.toString()))
    dialog = LearnDialog(qgis_parent)
    dialog.training_button.click()
    assert opened == ["https://example.org/learn"]


def test_a_zipped_pack_is_unzipped_only_on_a_yes(qgis_parent, pack_zip, monkeypatch):
    monkeypatch.setattr(learn_dialog, "usual_folders", lambda: [str(pack_zip.parent)])
    answers = [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: answers.pop(0))
    assert choose_practice(qgis_parent) is None
    assert list(pack_zip.parent.iterdir()) == [pack_zip]
    assert practice.is_ours(choose_practice(qgis_parent))


def test_opening_it_asks_about_unsaved_work_and_sets_the_map(qgis_app, monkeypatch, tmp_path,
                                                             settings):
    from qgis.core import QgsProject

    from danaus import plugin as plugin_module

    folder = tmp_path / "Rukato_practice_pack"
    shutil.copytree(RUKATO, folder)
    said, allowed = [], [False, True]
    project = QgsProject.instance()

    class Iface:
        def mainWindow(self): return None
        def newProject(self, prompt):
            said.append(("new", prompt))
            return allowed.pop(0)
        def addProject(self, path): return project.read(path)
        def mapCanvas(self): return self
        def zoomToFullExtent(self): said.append("zoom")
        def setChecked(self, on): said.append(("panel", on))

    plugin = plugin_module.DanausPlugin(Iface())
    plugin.action = Iface()
    monkeypatch.setattr(plugin, "_message", lambda text, level: said.append(text))
    monkeypatch.setattr(learn_dialog, "usual_folders", lambda: [str(tmp_path)])
    monkeypatch.setattr(plugin_module, "Settings", lambda: settings)
    project.clear()
    plugin.open_practice()  # the user pressed Cancel
    assert said == [("new", True)] and not project.mapLayers()
    plugin.open_practice()
    assert project.crs().authid() == "EPSG:3857"
    assert len(project.mapLayers()) == 6
    assert Path(settings.practice_project) == folder / practice.PROJECT
    assert "made up" in said[-1]
    project.clear()


# The zip -------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def files():
    if package.git() is None:
        pytest.skip("git isn't here")
    return package.contents()


def test_the_zip_meets_the_sites_rules(files, tmp_path):
    assert package.problems(files) == []
    size = package.write(files, tmp_path / "a.zip")
    assert size < package.MAX_BYTES
    with zipfile.ZipFile(tmp_path / "a.zip") as archive:
        names = archive.namelist()
        assert archive.testzip() is None
    assert {n.split("/")[0] for n in names} == {"danaus"}
    assert "danaus/ai/library.json" in names
    package.write(files, tmp_path / "b.zip")
    assert (tmp_path / "a.zip").read_bytes() == (tmp_path / "b.zip").read_bytes()


@pytest.mark.parametrize("name, said", [
    ("danaus/.secret", "belong"), ("danaus/tests/test_a.py", "belong"),
    ("danaus/run.exe", "refuses"), ("other/a.py", "outside"),
    ("danaus/data/rukato_answer.gpkg", "private"),
])
def test_files_that_must_not_ship_stop_the_build(files, name, said):
    assert any(said in p for p in package.problems({**files, name: b""}))


@pytest.mark.parametrize("old, new, said", [
    ("name=Danaus", "name=Danaus for QGIS", "QGIS"), ("version=0.2.0", "version=two", "version"),
    ("category=Web", "category=Stories", "category"),
    ("server=False", "server=False\nsupportsQt6=True", "supportsQt6"),
    ("tracker=[TRACKER URL]", "tracker=http://example.org", "https"),
])
def test_metadata_mistakes_stop_the_build(files, old, new, said):
    text = files["danaus/metadata.txt"].decode("utf-8").replace("\r\n", "\n")
    if old not in text:
        pytest.skip("the real address is in place")
    changed = {**files, "danaus/metadata.txt": text.replace(old, new).encode("utf-8")}
    assert any(said in p for p in package.problems(changed))


def test_placeholders_block_a_release_but_not_a_draft(files, tmp_path, capsys):
    if not package.placeholders(package.metadata(files)):
        pytest.skip("every address is real")
    assert package.main(["--out", str(tmp_path)]) == 1
    assert not list(tmp_path.iterdir())
    assert package.main(["--draft", "--out", str(tmp_path)]) == 0
    assert next(tmp_path.iterdir()).name.endswith("-draft.zip")


def test_borrowed_work_is_credited(files):
    notice = files["danaus/THIRD_PARTY.txt"].decode("utf-8")
    assert "MapLibre contributors" in notice and "Lucide" in notice and "Jost" in notice
    player = files["danaus/export/assets/player/danaus-player.js"].decode("utf-8")
    assert "MapLibre contributors" in player[:200]
