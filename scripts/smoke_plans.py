# SPDX-License-Identifier: GPL-2.0-or-later
"""The second real-QGIS check: the Monavale demo, and the windows that talk to AFINA.

smoke_qgis.py runs this instead of its own steps when DANAUS_SMOKE_PART is "plans". The server is
the stand-in on this computer, so nothing is sent anywhere.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import qgis.utils
from qgis.core import QgsProject
from qgis.PyQt.QtCore import QThread
from qgis.PyQt.QtWidgets import QApplication

ROOT = Path(os.environ["DANAUS_ROOT"])
sys.path.insert(0, str(ROOT))


def settle(*busy, limit=15) -> bool:
    """Run QGIS until none of the checks in busy is true."""
    for _ in range(limit * 100):
        QApplication.processEvents()
        if not any(check() for check in busy):
            return True
        QThread.msleep(10)
    return False


def premium_theme(folder: Path) -> dict:
    """A made-up premium theme, packed the way AFINA would."""
    from danaus.themes.package import bundled_themes, pack

    source = folder / "source"
    if source.exists():
        shutil.rmtree(source)
    shutil.copytree(bundled_themes()[0].root, source)
    data = json.loads((source / "theme.json").read_text(encoding="utf-8"))
    data.update(id="sample-premium", name="Sample premium theme", tier="premium")
    (source / "theme.json").write_text(json.dumps(data), encoding="utf-8")
    package = pack(source, folder / "sample.danaus-theme")
    return {"package": Path(package).read_bytes(), "info": {
        "id": "sample-premium", "name": "Sample premium theme", "version": data["version"],
        "description": "Made up for this check."}}


def run(iface, out: Path, report: dict, done) -> None:
    from danaus.themes.library import ThemeLibrary
    from danaus.ui import upgrade_dialog
    from danaus.ui.about import AboutDialog
    from danaus.ui.account_dialog import AccountDialog
    from danaus.ui.learn_dialog import LearnDialog
    from danaus.ui.online_dialog import OnlineDialog
    from danaus.ui.publish_dialog import PublishDialog
    from danaus.ui.theme_store import ThemeStoreDialog
    from danaus.ui.voice_dialog import VoiceDialog
    from tests.fake_afina import TOKEN, FakeAfina

    plugin = qgis.utils.plugins["danaus"]
    project = QgsProject.instance()
    window = iface.mainWindow()
    canvas = iface.mapCanvas()

    def shot(widget, name):
        QApplication.processEvents()
        widget.grab().save(str(out / f"{name}.png"))

    def drawn():
        settle(canvas.isDrawing, limit=10)
        for _ in range(30):
            QApplication.processEvents()
            QThread.msleep(10)

    # The demo project
    report["demo_opened"] = project.read(str(ROOT / "tests/data/monavale/monavale.qgz"))
    story = plugin.controller.story
    report["demo_problems"] = story.problems()
    report["demo_photos"] = [Path(c.image.path).is_file() for c in story.chapters]
    report["demo_moods"] = [c.mood.name for c in story.chapters]
    drawn()
    shot(window, "demo-window")
    from danaus.core import capture

    for n in (1, 3, 5):
        capture.apply_view(story.chapters[n].view, canvas, project)
        drawn()
        shot(canvas, f"demo-map-{n + 1}")

    # The windows
    fake = FakeAfina()
    work = Path(tempfile.mkdtemp(prefix="danaus-smoke-theme-"))
    fake.theme = premium_theme(work)
    settings = SimpleNamespace(afina_api_url=fake.url, timeout_s=20, account_authcfg="",
                               map_mode="", ffmpeg_path="", default_theme="", show_footer=True)
    seen = []

    def upgrade(dialog):  # show it, take its picture, and close it, as Not now does
        dialog.show()
        shot(dialog, f"upgrade-{len(seen) + 1}")
        seen.append(dialog.windowTitle())
        dialog.close()

    upgrade_dialog.UpgradeDialog.exec = upgrade

    def signed_in(kind, *args, **more):
        dialog = kind(*args, parent=window, settings=settings, **more)
        shown = dialog.api.token
        dialog.api.token = TOKEN
        dialog.show()
        dialog.home()
        ready = settle(lambda: dialog.task is not None)
        report.setdefault("windows", []).append([kind.__name__, ready, bool(shown)])
        return dialog

    publish = PublishDialog(story, window)
    publish.show()
    shot(publish, "publish")
    publish.reject()

    box = signed_in(AccountDialog)
    shot(box, "account")
    box.reject()

    box = signed_in(OnlineDialog, story, project=project)
    box.badge.setChecked(False)
    box.publish()
    settle(lambda: box.task is not None or box.job is not None)
    box.badge.setChecked(True)
    box.publish()
    ready = settle(lambda: box.task is not None or box.job is not None, limit=40)
    shot(box, "online-published")
    report["published"] = [ready, box.status.text(), box.address.text()]
    box.reject()

    box = signed_in(ThemeStoreDialog, ThemeLibrary(work / "themes"))
    if box.list.count():
        box.list.setCurrentRow(0)
        box.add()
        settle(lambda: box.task is not None)
    shot(box, "theme-store")
    box.reject()

    box = signed_in(VoiceDialog, "The vlei holds the rain and lets it go slowly.")
    box.make()
    settle(lambda: box.task is not None)
    shot(box, "voice")
    box.reject()

    # Learn, and the practice project from wherever the trainee saved it
    for kind, name in ((LearnDialog, "learn"), (AboutDialog, "about")):
        box = kind(window)
        box.show()
        shot(box, name)
        box.reject()
    from danaus.core.settings import Settings

    Settings().practice_project = str(ROOT / "tests/fixtures/rukato/rukato_practice.qgz")
    project.setDirty(False)
    report["plugin_folder"] = str(Path(sys.modules["danaus"].__file__).resolve().parent)
    report["menu"] = [a.text() for m in iface.webMenu().actions() if m.menu()
                      for a in m.menu().actions()]
    # Drawing waits until the online background is gone: no tile requests from a check.
    canvas.setRenderFlag(False)
    plugin.open_practice()
    report["practice"] = [len(project.mapLayers()), project.crs().authid()]
    for layer in list(project.mapLayers().values()):
        if layer.providerType() == "wms":
            project.removeMapLayer(layer.id())
    canvas.setRenderFlag(True)
    canvas.zoomToFullExtent()
    drawn()
    shot(window, "practice")

    report["upgrades"] = seen
    fake.close()
    project.setDirty(False)
    done()
