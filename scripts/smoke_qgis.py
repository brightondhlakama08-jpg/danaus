# SPDX-License-Identifier: GPL-2.0-or-later
"""Smoke test inside a real QGIS window. Run through scripts/smoke_qgis.bat.

Loads the plugin, opens the panel, records Python warnings and errors, and
saves screenshots of the plugin manager entry, the toolbar and the panel, plus
a JSON report, to DANAUS_SMOKE_OUT. Then it quits QGIS.
"""

import json
import os
import sys
import traceback
import warnings
from pathlib import Path

import qgis.utils
from qgis.core import Qgis, QgsApplication, QgsProject, QgsRasterLayer, QgsSettings
from qgis.PyQt.QtCore import Qt, QThread, QTimer
from qgis.PyQt.QtWidgets import QAbstractItemView, QApplication, QLineEdit

OUT = Path(os.environ["DANAUS_SMOKE_OUT"])
OUT.mkdir(parents=True, exist_ok=True)
report = {"qgis": Qgis.version(), "errors": [], "warnings": [], "log": []}
iface = qgis.utils.iface
warnings.simplefilter("always")


def on_warning(message, category, filename, lineno, file=None, line=None):
    if "danaus" in str(filename).lower():
        report["warnings"].append(f"{category.__name__}: {message} ({filename}:{lineno})")


warnings.showwarning = on_warning


def on_message(message, tag, level):
    report["log"].append([tag, str(level), message[:300]])


def on_exception(kind, error, trace):
    """An error inside a button or a finished task, which QGIS would only show in a dialog."""
    report["errors"].append("".join(traceback.format_exception(kind, error, trace)))


def finish():
    (OUT / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    iface.actionExit().trigger()


def plugin_manager_shot():
    """Open the plugin manager on the Danaus entry, take a picture, close it."""
    def grab():
        dialog = next(
            (w for w in QApplication.topLevelWidgets()
             if w.isVisible() and type(w).__name__ == "QgsPluginManager"),
            QApplication.activeModalWidget() or QApplication.activeWindow(),
        )
        try:
            search = next(
                (e for e in dialog.findChildren(QLineEdit) if e.isVisible() and e.isEnabled()), None
            )
            if search is not None:
                search.setText("Danaus")
            QApplication.processEvents()
            for view in dialog.findChildren(QAbstractItemView):
                if view.isVisible() and view.model() and view.model().rowCount():
                    view.setCurrentIndex(view.model().index(0, 0))
                    view.clicked.emit(view.model().index(0, 0))
                    break
            QApplication.processEvents()
            QTimer.singleShot(1200, lambda: (dialog.grab().save(str(OUT / "plugin-manager.png")),
                                            dialog.close()))
        except Exception:
            report["errors"].append(traceback.format_exc())
            dialog.close()

    QTimer.singleShot(2500, grab)
    iface.actionManagePlugins().trigger()


def inspect():
    try:
        plugin = qgis.utils.plugins["danaus"]
        report["dock_visible"] = plugin.dock.isVisible()
        report["dock_title"] = plugin.dock.windowTitle()
        iface.mainWindow().grab().save(str(OUT / "qgis-window.png"))
        plugin.dock.grab().save(str(OUT / "dock-real.png"))
        toolbar = plugin.toolbar
        toolbar.grab().save(str(OUT / "toolbar.png"))
        report["toolbar_tooltip"] = plugin.action.toolTip()
        report["menu"] = [a.text() for a in iface.webMenu().actions()]
    except Exception:
        report["errors"].append(traceback.format_exc())
    QTimer.singleShot(500, plugin_manager_shot)
    QTimer.singleShot(6000, theme_shots)


def theme_shots():
    """Open the practice project, then try themes once the map has its layers."""
    try:
        project = QgsProject.instance()
        practice = Path(os.environ["DANAUS_ROOT"]) / "tests" / "fixtures" / "rukato"
        project.read(str(practice / "rukato_practice.qgz"))
        for layer in list(project.mapLayers().values()):
            if isinstance(layer, QgsRasterLayer):  # no tile requests from a smoke test
                project.removeMapLayer(layer.id())
        iface.mapCanvas().zoomToFullExtent()
        guarded(use_theme, 2000)
    except Exception:
        report["errors"].append(traceback.format_exc())
        QgsProject.instance().setDirty(False)
        finish()


def use_theme():
    """Use a theme with one click, then open the theme preview."""
    try:
        from danaus.ui.theme_preview import ThemePreviewDialog

        plugin = qgis.utils.plugins["danaus"]
        project = QgsProject.instance()
        iface.mapCanvas().zoomToFullExtent()
        plugin.controller.story.intro.title = "Water points we can count on"
        plugin.add_chapter()
        plugin.dock.theme.tiles.tiles["story-arc"].click()
        practice = Path(os.environ["DANAUS_ROOT"]) / "tests" / "fixtures" / "rukato"
        report["view"] = str(plugin.controller.story.chapters[0].view)
        report["problems"] = plugin.controller.story.problems()
        report["theme_status"] = plugin.dock.theme.status.text()
        dialog = ThemePreviewDialog(
            plugin.controller.story, plugin.controller.story.chapters[0].view,
            iface.mainWindow(), library=plugin.dock.theme.library)
        report["web_engine"] = dialog.web is not None
        dialog.show()
        if dialog.web is not None:
            loads = report.setdefault("page_loads", [])
            dialog.web.loadFinished.connect(loads.append)

        def first():
            iface.mainWindow().grab().save(str(OUT / "theme-applied.png"))
            plugin.dock.widget().widget().grab().save(str(OUT / "theme-dock.png"))
            dialog.show_theme("survey")

        def second():
            report["preview_status"] = dialog.status.text()
            # grab() can't see web content, which the graphics card draws, so take this
            # window from the screen instead.
            dialog.raise_()
            dialog.activateWindow()
            QApplication.processEvents()
            dialog.screen().grabWindow(int(dialog.winId())).save(str(OUT / "theme-preview.png"))
            if dialog.web is not None:
                dialog.web.page().toPlainText(
                    lambda text: report.__setitem__("page_text", text[:400]))
            guarded(third, 1000)

        def third():
            dialog.reject()
            plugin.undo.stack.undo()
            report["after_undo"] = plugin.dock.theme.status.text()
            guarded(route, 500)

        def route():
            """Make a route for each data collector from the practice survey."""
            from qgis.core import QgsVectorLayer

            from danaus.ui.journey_dialog import JourneyDialog

            csv = (Path(os.environ["DANAUS_ROOT"]) / "tests" / "fixtures" / "rukato" / "data"
                   / "water_points.csv")
            survey = QgsVectorLayer(
                f"{csv.as_uri()}?delimiter=,&xField=_gps_longitude&yField=_gps_latitude"
                "&crs=EPSG:4326&detectTypes=yes", "water_points", "delimitedtext")
            project.addMapLayer(survey)
            real = JourneyDialog.exec

            def answer(box):
                box.layer.setCurrentIndex(box.layer.findText("water_points"))
                report["time_fields"] = [box.time.itemText(i) for i in range(box.time.count())]
                box.track.setCurrentIndex(box.track.findText("username"))
                box.place.setCurrentIndex(box.place.findText("wp_name"))
                box._read()
                box.file.setFilePath("")  # a temporary layer; leave no file behind
                box.colour.setCurrentIndex(1)
                box.person.setChecked(False)
                box.show()
                QApplication.processEvents()
                box.grab().save(str(OUT / "route-dialog.png"))
                report["route_summary"] = f"{box.layer.currentText()}: {box.summary.text()}"
                return box.DialogCode.Accepted if box.ok.isEnabled() else box.DialogCode.Rejected

            JourneyDialog.exec = answer
            try:
                plugin.make_route()
            finally:
                JourneyDialog.exec = real
            report["stops"] = [f"{c.title} {c.time.start} {c.travelled_km}"
                               for c in plugin.controller.story.chapters]
            report["layout_note"] = plugin.dock.theme.layout_note.text()
            guarded(last, 3000)

        def last():
            iface.mainWindow().grab().save(str(OUT / "route.png"))
            plugin.dock.widget().widget().grab().save(str(OUT / "route-dock.png"))
            guarded(builder, 200)

        def builder():
            """Make a theme from a logo's colours, and open what the author would see."""
            from danaus.themes import design
            from danaus.ui.compare_dialog import CompareDialog
            from danaus.ui.publish_dialog import PublishDialog
            from danaus.ui.theme_ai_dialog import ThemeAiDialog
            from danaus.ui.theme_builder import ThemeBuilder

            box = ThemeBuilder(plugin.dock.theme.library, "afina-classic", iface.mainWindow())
            box.show()
            for n in range(box.tabs.count()):
                box.tabs.setCurrentIndex(n)
                QApplication.processEvents()
                box.grab().save(str(OUT / f"builder-{n + 1}.png"))
            after = design.apply(box.data, design.from_colours(["#C8102E", "#F2C53D", "#1B1B1B"]))
            for name, window in (
                ("compare", CompareDialog(box.data, after, "From your logo.", box)),
                ("ask-logo", ThemeAiDialog(True, box)),
                ("publish", PublishDialog(plugin.controller.story, iface.mainWindow(),
                                          project=project)),
            ):
                window.show()
                QApplication.processEvents()
                window.grab().save(str(OUT / f"{name}.png"))
                window.reject()
            box.replace(after)
            report["builder_checks"] = [w[0].text() for w in box.check_lines.values()]
            box.reject()
            guarded(field_data, 200)

        def field_data():
            """Check the practice survey, fix it all, and put the clean layer on the map."""
            from danaus.field import checks, coords
            from danaus.ui.field_data_dialog import FieldDataDialog

            box = FieldDataDialog(iface.mainWindow(), project)
            box.open(str(practice / "data" / "water_points.csv"))
            box.show()
            QApplication.processEvents()
            box.grab().save(str(OUT / "field-data.png"))
            for kind in checks.FIXABLE:
                box.fix_buttons[kind].click()
            # Any place in the district will do. The real ones are the learners' exercise.
            pair = coords.split_pair("S 18° 46.000 E 31° 57.000")
            box.show_buttons[checks.MISSING].click()
            first = True
            while checks.MISSING in box.show_buttons:
                box.lat.setText(pair[0])
                box.lon.setText(pair[1])
                box._convert()
                QApplication.processEvents()
                if first:
                    first = False
                    box.grab().save(str(OUT / "field-data-form.png"))
                box._place()
            QApplication.processEvents()
            box.grab().save(str(OUT / "field-data-clean.png"))
            report["field_status"] = box.status.text()
            target = OUT / "clean.gpkg"
            if target.exists():
                target.unlink()
            box.save_to(str(target))
            layer, box.saved = box.saved, None
            box.cleaner = None
            box.reject()
            for shown in list(project.mapLayers().values()):
                if shown.name().startswith("water_points"):
                    project.removeMapLayer(shown.id())
            plugin.add_clean_layer(layer)
            report["clean_layer"] = [layer.featureCount(), layer.renderer().classAttribute()]
            iface.mapCanvas().setExtent(iface.mapCanvas().mapSettings().layerExtentToOutputExtent(
                layer, layer.extent()))
            iface.mapCanvas().refresh()
            guarded(reporting, 1500)

        def reporting():
            """Fill in and review a partner report against a stand-in server on this computer."""
            from types import SimpleNamespace

            from danaus.core.model import Chapter, Image
            from danaus.ui.reporting_dialog import ReportingDialog

            iface.mainWindow().grab().save(str(OUT / "field-data-map.png"))
            sys.path.insert(0, os.environ["DANAUS_ROOT"])
            from tests.fake_afina import TOKEN, FakeAfina

            closed = ReportingDialog(lambda: plugin.controller.story, None, iface.mainWindow())
            closed.show()
            QApplication.processEvents()
            closed.grab().save(str(OUT / "reporting-closed.png"))
            closed.reject()
            fake = FakeAfina()
            layer = next(x for x in project.mapLayers().values() if x.name() == "water_points")
            from danaus.core import capture

            chapter = Chapter(
                title="Ward 2 this quarter", body_html="<p>We repaired four wells in March.</p>",
                view=capture.capture_view(iface.mapCanvas()),
                image=Image(path=str(practice / "media/photos/WP-203_protected_well.jpg"),
                            alt="A protected well with a cover", caption="Village 13 well"))
            story = plugin.controller.story
            story.chapters.append(chapter)
            box = ReportingDialog(
                lambda: story, None, iface.mainWindow(), project,
                SimpleNamespace(afina_api_url=fake.url, timeout_s=20, account_authcfg=""))
            box.show()
            QApplication.processEvents()
            box.grab().save(str(OUT / "reporting-sign-in.png"))
            box.api.token = TOKEN

            def settle():
                for _ in range(1000):
                    QApplication.processEvents()
                    if box.task is None and box.job is None:
                        return
                    QThread.msleep(10)

            box.load_reports()
            settle()
            box.grab().save(str(OUT / "reporting-list.png"))
            box.open_report()
            settle()
            box.chapter.setCurrentIndex(box.chapter.findData(chapter.id))
            box.editors["wells"].setText("4")
            box.editors["ward"].setCurrentIndex(2)
            box.layer_combos["points"].setCurrentIndex(
                box.layer_combos["points"].findData(layer.id()))
            QApplication.processEvents()
            box.grab().save(str(OUT / "reporting-form.png"))
            box.review()
            settle()
            QApplication.processEvents()
            box.grab().save(str(OUT / "reporting-review.png"))
            report["reporting"] = [box.status.text(), box.review_lines, len(fake.uploads())]
            box.reject()
            fake.close()
            story.chapters.remove(chapter)
            guarded(pdf, 200)

        def pdf():
            from danaus.export.report import ReportJob

            path = OUT / "report.pdf"
            if path.exists():
                path.unlink()
            job = ReportJob(plugin.controller.story, str(path), project)
            plugin._smoke_job = job  # keep it alive until it finishes

            def done(result):
                report["pdf"] = result if isinstance(result, str) else path.stat().st_size
                project.setDirty(False)
                finish()

            job.finished.connect(done)
            job.failed.connect(lambda *why: done(" ".join(map(str, why))))
            job.start()

        guarded(first, 4000)
        guarded(second, 10000)
    except Exception:
        report["errors"].append(traceback.format_exc())
        QgsProject.instance().setDirty(False)
        finish()


def guarded(step, delay):
    def run():
        try:
            step()
        except Exception:
            report["errors"].append(traceback.format_exc())
            QgsProject.instance().setDirty(False)
            finish()

    QTimer.singleShot(delay, run)


def set_scheme():
    """Force QGIS light or dark for screenshots, whatever Windows itself is using."""
    scheme = os.environ.get("DANAUS_SMOKE_SCHEME", "")
    hints = QApplication.styleHints()
    if scheme == "light" and hasattr(hints, "setColorScheme"):
        hints.setColorScheme(Qt.ColorScheme.Light)
    report["scheme"] = scheme


def start():
    set_scheme()
    try:
        QgsApplication.messageLog().messageReceived.connect(on_message)
        sys.excepthook = on_exception
        QgsSettings().setValue("danaus/show_welcome", False)
        report["load"] = qgis.utils.loadPlugin("danaus")
        report["start"] = qgis.utils.startPlugin("danaus")
        plugin = qgis.utils.plugins["danaus"]
        plugin.action.setChecked(True)
    except Exception:
        report["errors"].append(traceback.format_exc())
    if os.environ.get("DANAUS_SMOKE_PART") == "plans":
        guarded(plans, 2500)
    else:
        QTimer.singleShot(2500, inspect)


def plans():
    sys.path.insert(0, str(Path(os.environ["DANAUS_ROOT"]) / "scripts"))
    import smoke_plans

    smoke_plans.run(iface, OUT, report, finish)


# Hard stop so a failure can never leave QGIS open.
QTimer.singleShot(80000, finish)
iface.initializationCompleted.connect(start)
QTimer.singleShot(8000, lambda: "load" in report or start())
