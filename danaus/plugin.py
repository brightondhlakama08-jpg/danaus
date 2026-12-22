# SPDX-License-Identifier: GPL-2.0-or-later
"""Plugin entry point: toolbar, menu and the main panel."""

from __future__ import annotations

import contextlib
import copy
import tempfile
from pathlib import Path

from qgis.core import Qgis, QgsCoordinateReferenceSystem, QgsProject
from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import QAction, QDialog, QFileDialog, QMessageBox

from .constants import PRODUCT_NAME
from .core import capture, log, migrate_legacy, storage, tasks, templates
from .core.model import EMOTION_FACTS, Chapter
from .core.settings import Settings
from .ui import brand
from .ui.brand import tr

MENU = f"&{PRODUCT_NAME}"


class DanausPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.toolbar = None
        self.learn_actions = []
        self.dock = None
        self.controller = None
        self.undo = None
        self.pipeline = None
        self.library = None

    # QGIS plugin interface ---------------------------------------------

    def initGui(self):  # noqa: N802
        migrate_legacy.migrate_settings()
        self.action = QAction(brand.icon(), tr(PRODUCT_NAME), self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.setToolTip(tr("Open the {name} panel").format(name=PRODUCT_NAME))
        self.action.toggled.connect(self._toggle_dock)
        # Its own toolbar, so the icon isn't lost in a crowded Plugins toolbar.
        self.toolbar = self.iface.addToolBar(tr(PRODUCT_NAME))
        self.toolbar.setObjectName("DanausToolbar")
        self.toolbar.addAction(self.action)
        self.iface.addPluginToWebMenu(MENU, self.action)
        for text, slot in ((tr("Learn…"), self.learn),
                           (tr("Open practice project…"), self.open_practice)):
            action = QAction(text, self.iface.mainWindow())
            action.triggered.connect(lambda _checked=False, run=slot: run())
            self.iface.addPluginToWebMenu(MENU, action)
            self.learn_actions.append(action)

    def unload(self):
        if self.dock is not None:
            self.dock.roles.disconnect_project()
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        if self.controller is not None:
            self.controller.disconnect_project()
            self.controller = None
        for action in self.learn_actions:
            self.iface.removePluginWebMenu(MENU, action)
            action.deleteLater()
        self.learn_actions = []
        if self.action is not None:
            self.iface.removePluginWebMenu(MENU, self.action)
            if self.toolbar is not None:
                self.iface.mainWindow().removeToolBar(self.toolbar)
                self.toolbar.deleteLater()
                self.toolbar = None
            self.action.deleteLater()
            self.action = None
        self.toolbar = None

    # Dock ----------------------------------------------------------------

    def _ensure_dock(self):
        if self.dock is not None:
            return
        from .ui.controller import StoryController
        from .ui.dock import DanausDock
        from .ui.undo import StoryUndo

        self.controller = StoryController()
        self.undo = StoryUndo(self.controller)
        self.dock = DanausDock(self.iface.mainWindow())
        self.dock.setWindowIcon(brand.icon())
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.dock.visibilityChanged.connect(self._dock_visibility)

        self.controller.storyChanged.connect(self._refresh)
        self.controller.projectChanged.connect(self.undo.clear)
        d = self.dock
        d.titleEdited.connect(self._set_title)
        d.chaptersReordered.connect(self._reorder)
        d.makeStoryRequested.connect(self.make_my_story)
        d.cancelRequested.connect(self._cancel_flow)
        d.chipClicked.connect(self.regenerate)
        d.reviewRequested.connect(self.review_drafts)
        d.addChapterRequested.connect(self.add_chapter)
        d.publishRequested.connect(self.publish)
        d.editChapterRequested.connect(self.edit_chapter)
        d.goToChapterRequested.connect(self.go_to_chapter)
        d.whyMoodRequested.connect(self.why_mood)
        d.recaptureRequested.connect(self.recapture)
        d.duplicateRequested.connect(self.duplicate_chapter)
        d.deleteRequested.connect(self.delete_chapter)
        d.moveRequested.connect(self.move_chapter)
        d.theme.themeChosen.connect(self.apply_theme)
        d.theme.previewRequested.connect(self.preview_themes)
        d.theme.restoreRequested.connect(self.restore_map_styles)
        d.theme.layoutChosen.connect(self.choose_layout)
        d.theme.builderRequested.connect(self.build_theme)
        d.theme.storeRequested.connect(self.more_themes)

        self.undo_action = d.add_menu_action(tr("Undo"), self.undo.stack.undo)
        self.redo_action = d.add_menu_action(tr("Redo"), self.undo.stack.redo)
        self.undo.stack.canUndoChanged.connect(self.undo_action.setEnabled)
        self.undo.stack.canRedoChanged.connect(self.redo_action.setEnabled)
        self.undo_action.setEnabled(False)
        self.redo_action.setEnabled(False)
        d.add_menu_action(
            tr("Write with AI…"), lambda: self.write_with_ai(), separator_before=True
        )
        d.add_menu_action(tr("Review AI drafts…"), self.review_drafts)
        d.add_menu_action(tr("Check field data…"), self.check_field_data, separator_before=True)
        d.add_menu_action(tr("Make a route from points…"), self.make_route)
        d.add_menu_action(tr("Partner reporting…"), self.partner_reporting)
        self.dock.more_menu.addSeparator()
        d.add_menu_action(tr("Suggest sounds"), self._suggest_sounds)
        d.add_menu_action(tr("Mood drivers…"), self.edit_drivers)
        d.add_menu_action(tr("Update moods"), self.update_moods)
        d.add_menu_action(tr("Preview in browser"), self.preview)
        d.add_menu_action(tr("Opening and closing…"), self.edit_story)
        d.add_menu_action(tr("New story…"), self.new_story)
        d.add_menu_action(tr("Import story (JSON)…"), self.import_json, separator_before=True)
        d.add_menu_action(tr("Export story (JSON)…"), self.export_json)
        d.add_menu_action(tr("Your account…"), self.show_account, separator_before=True)
        d.add_menu_action(tr("Settings…"), self.open_settings)
        d.add_menu_action(tr("Learn…"), self.learn, separator_before=True)
        d.add_menu_action(tr("Open practice project…"), self.open_practice)
        d.add_menu_action(tr("Welcome"), self.show_welcome)
        d.add_menu_action(tr("About {name}").format(name=PRODUCT_NAME), self.show_about)
        self._load_chips()
        self._refresh()

    def _load_chips(self):
        from .ai import library

        self.library = library.load()
        facts = self.controller.story.emotion_mode == EMOTION_FACTS
        self.dock.set_chips(library.chips(self.library, facts))

    def _toggle_dock(self, checked: bool):
        self._ensure_dock()
        self.dock.setUserVisible(checked)
        if checked and Settings().show_welcome:
            self.show_welcome()

    def _dock_visibility(self, visible: bool):
        if self.action is not None and self.action.isChecked() != visible:
            self.action.blockSignals(True)
            self.action.setChecked(visible)
            self.action.blockSignals(False)

    def _refresh(self, select_id: str = ""):
        if self.dock is not None:
            current = select_id or self.dock.selected_chapter_id()
            self.dock.show_story(self.controller.story, current)
            if self.library is not None:
                self._sync_chips()

    def _sync_chips(self):
        """Mood chips disappear in facts mode, such as an ESIA story."""
        from .ai import library

        facts = self.controller.story.emotion_mode == EMOTION_FACTS
        wanted = [p["title"] for p in library.chips(self.library, facts)]
        if wanted != [chip.text() for chip in self.dock.chips]:
            self._load_chips()

    # Story actions -----------------------------------------------------

    def _set_title(self, title: str):
        if title != self.controller.story.intro.title:
            self.undo.edit(tr("Change title"), lambda s: setattr(s.intro, "title", title))

    def _reorder(self, ids: list):
        def change(story):
            by_id = {c.id: c for c in story.chapters}
            if sorted(ids) == sorted(by_id):
                story.chapters = [by_id[i] for i in ids]

        self.undo.edit(tr("Reorder chapters"), change)

    def add_chapter(self):
        number = len(self.controller.story.chapters) + 1
        chapter = Chapter(
            title=tr("Chapter {}").format(number),
            view=capture.capture_view(self.iface.mapCanvas()),
        )
        self.undo.edit(tr("Add chapter"), lambda s: s.chapters.append(chapter))
        self._check_view(chapter.view)
        self._refresh(chapter.id)

    def edit_chapter(self, chapter_id: str):
        from .ui.chapter_editor import ChapterEditor

        original = self.controller.story.chapter(chapter_id)
        if original is None:
            return
        working = copy.deepcopy(original)
        story_language = self.controller.story.language
        dialog = ChapterEditor(working, self.iface.mainWindow(), story_language)

        def recapture():
            theme = working.view.theme
            working.view = capture.capture_view(self.iface.mapCanvas(), theme)
            dialog.show_captured()

        dialog.recaptureRequested.connect(recapture)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._replace_chapter(working, tr("Edit chapter"))

    def _replace_chapter(self, chapter: Chapter, text: str):
        def change(story):
            story.chapters[story.index_of(chapter.id)] = chapter

        self.undo.edit(text, change)
        self._refresh(chapter.id)

    def go_to_chapter(self, chapter_id: str):
        chapter = self.controller.story.chapter(chapter_id)
        if chapter is None or not chapter.view.is_set:
            self._message(tr("This chapter has no map view yet."), Qgis.MessageLevel.Info)
            return
        missing = capture.apply_view(chapter.view, self.iface.mapCanvas())
        if missing:
            self._message(
                tr("{} layers in this view are no longer in the project.").format(len(missing)),
                Qgis.MessageLevel.Warning,
            )

    def recapture(self, chapter_id: str):
        original = self.controller.story.chapter(chapter_id)
        if original is None:
            return
        working = copy.deepcopy(original)
        working.view = capture.capture_view(self.iface.mapCanvas(), original.view.theme)
        self._replace_chapter(working, tr("Recapture map view"))
        self._check_view(working.view)

    def _check_view(self, view):
        """Say how to fix a view that can't be used, while the author is still on the map."""
        if not view.crs and view.layers:
            self._message(
                tr("This chapter has no map view, because your project has no coordinate "
                   "system. Choose one in Project > Properties > CRS, then use Recapture the "
                   "map view."),
                Qgis.MessageLevel.Warning,
            )

    def duplicate_chapter(self, chapter_id: str):
        story = self.controller.story
        original = story.chapter(chapter_id)
        if original is None:
            return
        twin = original.duplicate()
        twin.title = tr("{} (copy)").format(original.title)
        index = story.index_of(chapter_id) + 1
        self.undo.edit(tr("Duplicate chapter"), lambda s: s.chapters.insert(index, twin))
        self._refresh(twin.id)

    def delete_chapter(self, chapter_id: str):
        # Delete has undo, so it needs no confirmation dialog.
        def change(story):
            story.chapters = [c for c in story.chapters if c.id != chapter_id]

        self.undo.edit(tr("Delete chapter"), change)
        self._message(tr("Chapter deleted. Undo is in the More menu."), Qgis.MessageLevel.Info)

    def move_chapter(self, chapter_id: str, step: int):
        index = self.controller.story.index_of(chapter_id)
        target = index + step
        if index < 0 or not 0 <= target < len(self.controller.story.chapters):
            return
        self.undo.edit(tr("Move chapter"), lambda s: s.move_chapter(index, target))
        self._refresh(chapter_id)

    def edit_story(self):
        from .ui.story_editor import StoryEditor

        working = copy.deepcopy(self.controller.story)
        if StoryEditor(working, self.iface.mainWindow()).exec() == QDialog.DialogCode.Accepted:

            def change(story):
                story.intro = working.intro
                story.closing = working.closing

            self.undo.edit(tr("Edit opening and closing"), change)

    def new_story(self):
        from .ui.story_editor import NewStoryDialog

        dialog = NewStoryDialog(self.iface.mainWindow())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if self.controller.story.chapters:
            answer = QMessageBox.question(
                self.iface.mainWindow(),
                tr("New story"),
                tr("Replace the story in this project with a new one?"),
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.controller.replace(templates.new_story(dialog.template_id()))
        self.undo.clear()

    def edit_drivers(self):
        from .ui.why_mood import DriversDialog

        working = copy.deepcopy(self.controller.story)
        if DriversDialog(working, self.iface.mainWindow()).exec() == QDialog.DialogCode.Accepted:
            self.undo.edit(
                tr("Change mood drivers"), lambda s: setattr(s, "drivers", working.drivers)
            )
            self.update_moods()

    def update_moods(self, on_done=None, on_fail=None):
        """Measure the drivers in the background, then score every chapter."""
        from .emotion import metrics
        from .emotion.task import EmotionTask

        story = self.controller.story
        if not story.drivers:
            self._message(
                tr("Choose mood drivers first, in the More menu."), Qgis.MessageLevel.Info
            )
            return
        self.emotion_task = EmotionTask(metrics.prepare(story))
        self.emotion_task.measured.connect(lambda data: self._moods_ready(data, on_done))

        def failed(message):
            text = tr("Couldn't work out the moods. {}").format(message)
            if on_fail:
                on_fail(text)
            else:
                self._message(text, Qgis.MessageLevel.Warning)

        self.emotion_task.failed.connect(failed)
        tasks.start(self.emotion_task)

    def _moods_ready(self, measured: dict, on_done=None):
        from .emotion import scoring

        def change(story):
            scoring.score_story(story, measured)
            for chapter in story.chapters:
                chapter.facts = scoring.facts_lines(chapter)

        self.undo.edit(tr("Update moods"), change)
        self._show_suggestions()
        if on_done:
            on_done()

    def why_mood(self, chapter_id: str):
        from .ui.why_mood import WhyMoodDialog

        original = self.controller.story.chapter(chapter_id)
        if original is None:
            return
        working = copy.deepcopy(original)
        dialog = WhyMoodDialog(working, self.controller.story, self.iface.mainWindow())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._replace_chapter(working, tr("Change mood"))

    # Make my story -----------------------------------------------------

    def make_my_story(self):
        from .flow import make_story, propose
        from .ui.make_story_dialog import MakeStoryDialog

        project = QgsProject.instance()
        story = self.controller.story
        visible = [layer.id() for layer in self.iface.mapCanvas().layers()]
        dialog = MakeStoryDialog(
            self.iface.mainWindow(), project, visible or None, len(story.chapters)
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        layer_ids = dialog.chosen_layers()
        drivers = dialog.chosen_drivers()

        def chapters_step(done, fail):
            if not self.controller.story.chapters:
                chapters, source = propose.propose(project, layer_ids)
                if not chapters:
                    fail(tr("The chosen layers have no data to make chapters from."))
                    return
                self.undo.edit(tr("Propose chapters"), lambda s: s.chapters.extend(chapters))
                log.info(f"Proposed {len(chapters)} chapters from {source}")
            if drivers and not self.controller.story.drivers:
                self.undo.edit(tr("Add mood drivers"), lambda s: s.drivers.extend(drivers))
            done()

        def moods_step(done, fail):
            if not self.controller.story.drivers:
                fail(tr("No mood drivers yet, so chapters have no mood."))
                return
            self.update_moods(done, fail)

        def draft_step(done, fail):
            self._draft(done, fail)

        def sound_step(done, fail):
            self._suggest_sounds()
            done()

        def finish(ok):
            self.pipeline = None
            drafted = bool(self.controller.story.pending_drafts())
            if not ok:
                text = tr("Stopped. Your work so far is saved.")
            elif drafted:
                text = tr("Your draft is ready to review.")
            else:
                text = tr("Chapters are ready, but no AI draft was written this time.")
            self.dock.hide_progress(text)
            self._show_suggestions()

        self.pipeline = make_story.Pipeline(
            [
                make_story.Step(tr(make_story.STEP_CHAPTERS), chapters_step),
                make_story.Step(tr(make_story.STEP_MOODS), moods_step, optional=True),
                make_story.Step(tr(make_story.STEP_DRAFT), draft_step, optional=True),
                make_story.Step(tr(make_story.STEP_SOUND), sound_step, optional=True),
            ],
            on_step=self.dock.show_progress,
            on_note=lambda text: self._message(text, Qgis.MessageLevel.Warning),
            on_finish=finish,
        )
        self.pipeline.start()

    def _suggest_sounds(self):
        """Add ambience where it fits. The author can swap or mute it in the Sound tab."""
        from .audio import suggest

        project = QgsProject.instance()

        def names(chapter):
            layers = (project.mapLayer(i) for i in chapter.view.layers)
            return [layer.name() for layer in layers if layer is not None]

        self.undo.edit(tr("Suggest sounds"), lambda s: suggest.apply_suggestions(s, names))

    def _cancel_flow(self):
        if self.pipeline is not None:
            self.pipeline.cancel()
        for name in ("emotion_task", "ai_task"):
            task = getattr(self, name, None)
            if task is not None:
                with contextlib.suppress(RuntimeError):  # the task may have finished
                    task.cancel()

    def _show_suggestions(self):
        from .flow import make_story

        story = self.controller.story
        self.dock.show_suggestions(make_story.suggestions(story), bool(story.pending_drafts()))

    def _draft(self, done, fail, extra: str = ""):
        """Draft the story. The first time on a project, show what will be sent."""
        story = self.controller.story
        if not story.ai_agreed:
            from .ui.ai_dialog import AiDialog

            dialog = AiDialog(story, "", self.iface.mainWindow(), extra=extra)
            dialog.resultReady.connect(
                lambda result, action, language, model: self._ai_result(
                    result, action, language, model, review=False
                )
            )
            dialog.privacyAgreed.connect(self._remember_privacy)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                done()
            else:
                fail(tr("No AI draft was written. You can write the story yourself."))
            return
        self._draft_directly(done, fail, extra)

    def _draft_directly(self, done, fail, extra: str):
        from .ai import client, context, prompts, task
        from .core import secrets

        story = self.controller.story
        settings = Settings()
        try:
            key = secrets.read(secrets.ANTHROPIC, settings)
        except secrets.SecretStoreError as exc:
            fail(str(exc))
            return
        privacy = context.Privacy(**story.ai_privacy)
        snap = context.snapshot(story)

        def request(feedback):
            text = context.render(context.compute(snap, privacy, feedback))
            return client.build_request(
                prompts.DRAFT_STORY,
                text,
                settings.draft_model,
                settings.fast_model,
                settings.anthropic_url,
                story.language,
                author_guidance=story.ai_instructions,
                extra=extra,
            )

        self.ai_task = task.AiTask(
            tr("Writing a draft"), request, key, task.qgis_transport(settings.timeout_s)
        )

        def finished(result):
            self._ai_result(
                result, prompts.DRAFT_STORY, story.language, settings.draft_model, review=False
            )
            done()

        self.ai_task.finished_ok.connect(finished)
        self.ai_task.failed.connect(lambda kind, message: fail(tr(message)))
        tasks.start(self.ai_task)

    def _remember_privacy(self, privacy: dict):
        def change(story):
            story.ai_agreed = True
            story.ai_privacy = privacy

        self.undo.edit(tr("Remember privacy choices"), change)

    def regenerate(self, prompt_id: str):
        """A chip: redraft in one click. Pending drafts change; accepted text doesn't."""
        from .ai import library
        from .flow import make_story

        prompt = library.by_id(self.library, prompt_id)
        if prompt is None:
            return
        if not self.controller.story.chapters:
            self._message(tr("Make your story first."), Qgis.MessageLevel.Info)
            return

        def finish(ok):
            self.pipeline = None
            self.dock.hide_progress(tr("New draft ready.") if ok else tr("Stopped."))
            self._show_suggestions()

        def draft(done, fail):
            self._draft(done, fail, library.instruction(prompt))

        self.pipeline = make_story.Pipeline(
            [make_story.Step(tr(make_story.STEP_DRAFT), draft)],
            on_step=self.dock.show_progress,
            on_note=lambda text: self._message(text, Qgis.MessageLevel.Warning),
            on_finish=finish,
        )
        self.pipeline.start()

    def write_with_ai(self, chapter_id: str = ""):
        from .ui.ai_dialog import AiDialog

        dialog = AiDialog(
            self.controller.story, self.dock.selected_chapter_id(), self.iface.mainWindow()
        )
        dialog.resultReady.connect(self._ai_result)
        dialog.exec()

    def _ai_result(
        self, result: dict, action: str, language: str, model: str, review: bool = True
    ):
        """Store a reply as drafts. Make my story leaves them for the panel to offer."""
        from .ai import prompts, validate

        if action == prompts.SUGGEST_LAYOUT:
            self._offer_layout(result["layout"], result["reason"])
            return
        if action == prompts.SUGGEST_ORDER:
            order, reason = result["order"], result["reason"]
            answer = QMessageBox.question(
                self.iface.mainWindow(),
                tr("Suggested order"),
                tr("Use this chapter order?\n\n{}").format(reason),
            )
            if answer == QMessageBox.StandardButton.Yes:
                self.undo.edit(tr("Reorder chapters"), lambda s: validate.apply_order(s, order))
            return
        self.undo.edit(
            tr("Add AI drafts"),
            lambda s: validate.add_drafts(s, result, action, language, model),
        )
        if review:
            self.review_drafts()

    def _offer_layout(self, layout: str, reason: str):
        """Show Claude's layout beside the one in use. Only accepting it changes the story."""
        from .core import story_format
        from .flow import layouts
        from .themes import fonts
        from .ui.compare_dialog import CompareDialog

        project = QgsProject.instance()
        theme, now, _overrides = story_format.story_theme(self.controller.story)
        fonts.load(theme)
        if now["layout"] == layout:
            self._message(
                tr("Claude suggests the layout you already use: {}. {}").format(
                    tr(layouts.NAMES[layout]), reason), Qgis.MessageLevel.Info)
            return
        needs = tr(layouts.problem(layout, project, self.controller.story))
        dialog = CompareDialog(
            now, {**copy.deepcopy(now), "layout": layout}, f"{reason}\n{needs}".strip(),
            self.iface.mainWindow(), title=tr("Suggested layout"),
            accept=tr("Use this layout"), keep=tr("Keep mine"))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.choose_layout(layout)

    def review_drafts(self):
        from .ui.review_dialog import ReviewDialog

        working = copy.deepcopy(self.controller.story)
        if not working.pending_drafts():
            self._message(tr("There are no drafts to review."), Qgis.MessageLevel.Info)
            return
        if ReviewDialog(working, self.iface.mainWindow()).exec() == QDialog.DialogCode.Accepted:

            def change(story):
                story.intro = working.intro
                story.chapters = working.chapters

            self.undo.edit(tr("Review AI drafts"), change)
            self._show_suggestions()

    def preview(self):
        """Open the story in the browser, from a temporary file."""
        from .export.exporter import ExportJob, ExportOptions

        folder = tempfile.mkdtemp(prefix="danaus-preview-")
        options = ExportOptions(
            str(Path(folder) / "preview.html"),
            map_mode=self.controller.story.map_mode,
            force=True,
        )
        self.preview_job = ExportJob(copy.deepcopy(self.controller.story), options)
        self.preview_job.progress.connect(self.dock.show_progress)

        def finished(result):
            self.dock.hide_progress()
            QDesktopServices.openUrl(QUrl.fromLocalFile(result.path))

        def failed(message):
            self.dock.hide_progress()
            self._message(tr(message), Qgis.MessageLevel.Warning)

        self.preview_job.finished.connect(finished)
        self.preview_job.failed.connect(failed)
        self.preview_job.start()

    def publish(self):
        from .ui.publish_dialog import PublishDialog

        dialog = PublishDialog(copy.deepcopy(self.controller.story), self.iface.mainWindow())

        def fix(check_id):
            self.fix_check(check_id)
            dialog.set_story(copy.deepcopy(self.controller.story))

        def badge(shown):
            if self.controller.story.show_footer != shown:
                self.undo.edit(tr("Change the badge"), lambda s: setattr(s, "show_footer", shown))

        dialog.fixRequested.connect(fix)
        dialog.badgeChanged.connect(badge)
        dialog.exec()

    def fix_check(self, check_id: str):
        """Put right what a check before publishing found. Each fix is one undo step."""
        from .core import story_format
        from .themes import checks

        story = self.controller.story
        project = QgsProject.instance()
        if check_id == checks.CONTRAST:
            _theme, data, _overrides = story_format.story_theme(story)
            fixed = checks.fix_contrast(data)["tokens"]["colors"]
            changed = {k: v for k, v in fixed.items() if v != data["tokens"]["colors"][k]}

            def change(s):
                tokens = s.theme_overrides.setdefault("tokens", {})
                tokens["colors"] = {**tokens.get("colors", {}), **changed}

            self.undo.edit(tr("Make text easier to read"), change)
        elif check_id == checks.CAPTIONS:
            self.undo.edit(tr("Add captions"), checks.caption_from_scripts)
        elif check_id == checks.PALETTE:
            layers = checks.confusing_layers(story, project)

            def recolour():
                for layer in layers:
                    checks.make_colours_safe(layer)

            self.undo.edit_with_map(
                tr("Make map colours easier to tell apart"), lambda s: None, project, layers,
                recolour, self._map_restyled)

    # Themes ----------------------------------------------------------------

    def _styled_layers(self) -> list:
        from . import roles
        from .themes import styles

        layers = list(QgsProject.instance().mapLayers().values())
        roles.assign_missing(layers)
        return [layer for layer in layers if styles.can_style(layer)]

    def _map_restyled(self):
        """The layer list, map and panel after layer styles change, or change back."""
        tree = self.iface.layerTreeView() if hasattr(self.iface, "layerTreeView") else None
        if tree is not None:
            for layer in self._styled_layers():
                tree.refreshLayerSymbology(layer.id())
        if self.dock is not None:
            self.dock.roles.refresh()
            self.dock.theme.show_story(self.controller.story)

    def apply_theme(self, theme_id: str):
        """Use a theme for the story and restyle the map by layer role. One undo step."""
        from .themes import styles
        from .ui.theme_combo import choose

        library = self.dock.theme.library
        theme = library.get(theme_id)
        layers = self._styled_layers()
        self.undo.edit_with_map(
            tr("Use the theme {}").format(theme.name),
            lambda story: choose(story, theme.id, library),
            QgsProject.instance(),
            layers,
            lambda: styles.apply_theme(theme, layers),
            self._map_restyled,
        )
        self._message(
            tr("Your story and map now use {}. Undo is in the More menu.").format(theme.name),
            Qgis.MessageLevel.Success,
        )

    def restore_map_styles(self):
        from .themes import styles

        layers = [lyr for lyr in self._styled_layers() if styles.applied_theme(lyr)]

        def restyle():
            for layer in layers:
                styles.restore_original(layer)

        self.undo.edit_with_map(
            tr("Restore my styles"), lambda story: None, QgsProject.instance(), layers,
            restyle, self._map_restyled,
        )
        self._message(
            tr("Your layers have their own styles again. Your story keeps its theme."),
            Qgis.MessageLevel.Info,
        )

    def choose_layout(self, layout: str):
        from .ui.theme_combo import choose_layout

        self.undo.edit(tr("Change layout"), lambda s: choose_layout(s, layout))

    def check_field_data(self):
        """Clean a survey, save it, and put it on the map in the story's theme."""
        from .ui.field_data_dialog import FieldDataDialog

        dialog = FieldDataDialog(self.iface.mainWindow())
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        layer, dialog.saved = dialog.saved, None  # the project owns the layer from here
        dialog.deleteLater()
        if accepted and layer is not None:
            self.add_clean_layer(layer)

    def add_clean_layer(self, layer):
        from . import roles
        from .themes import styles

        story = self.controller.story
        theme = self.dock.theme.library.get(story.theme_id, story.theme_version)
        styles.apply_theme(theme, [layer])
        field = next((f.name() for f in layer.fields()
                      if f.name().lower() in ("status", "condition")), "")
        if field:
            base = styles.symbol_for("point", theme.role(roles.POINTS)["web"])
            roles.colour_points_by(layer, field, theme.palette, base=base)
        QgsProject.instance().addMapLayer(layer)
        self._message(
            tr("Your clean layer {} is on the map.").format(layer.name()),
            Qgis.MessageLevel.Success)

    def partner_reporting(self):
        """Fill in a chapter for a lead organisation. Nothing is sent before Submit."""
        from .ui.reporting_dialog import ReportingDialog

        def add_chapter(title, notes):
            chapter = Chapter(title=title, notes=notes,
                              view=capture.capture_view(self.iface.mapCanvas()))
            self.undo.edit(tr("Add report chapter"), lambda s: s.chapters.append(chapter))
            self._refresh(chapter.id)
            return chapter.id

        dialog = ReportingDialog(
            lambda: self.controller.story, add_chapter, self.iface.mainWindow())
        dialog.exec()
        dialog.deleteLater()

    def make_route(self):
        """Join time-stamped points into a route, with a chapter for each stop if wanted."""
        from .flow import journeys
        from .themes import styles
        from .ui.journey_dialog import JourneyDialog

        dialog = JourneyDialog(self.iface.mainWindow())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            layer = dialog.make_layer()
        except OSError as exc:
            self._message(tr(str(exc)), Qgis.MessageLevel.Warning)
            return
        library = self.dock.theme.library
        story = self.controller.story
        theme = library.get(story.theme_id, story.theme_version)
        styles.colour_route(theme, layer, dialog.colour.currentData())
        points = dialog.points()
        shown = [lyr.id() for lyr in self.iface.mapCanvas().layers()]
        if dialog.person.isChecked():  # the raw points would show what the route hides
            shown = [i for i in shown if i != points.id()]
            node = QgsProject.instance().layerTreeRoot().findLayer(points.id())
            if node is not None:
                node.setItemVisibilityChecked(False)
        QgsProject.instance().addMapLayer(layer)
        text = tr("Your route is ready.")
        if dialog.add_chapters.isChecked():
            chapters, left = journeys.chapters(dialog.found, [layer.id(), *shown])
            self.undo.edit(tr("Add stops"), lambda s: s.chapters.extend(chapters))
            text = tr("Your route is ready, with {} new chapters.").format(len(chapters))
            if left:
                text += " " + tr("{} more stops were left out.").format(left)
        if dialog.person.isChecked():
            text += " " + tr("The points layer is turned off, so homes stay hidden.")
        self._refresh()
        self._message(text, Qgis.MessageLevel.Success)

    def build_theme(self):
        """Open the theme builder. A saved theme is used at once, as one undo step."""
        from .ui.theme_builder import ThemeBuilder

        panel = self.dock.theme
        story = self.controller.story
        dialog = ThemeBuilder(
            panel.library, panel.library.get(story.theme_id, story.theme_version).id,
            self.iface.mainWindow())
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        panel.tiles.reload()  # themes may have been imported or deleted, even on Cancel
        panel.show_story(story)
        if accepted:
            self.apply_theme(dialog.saved.id)

    def more_themes(self):
        """Premium themes. The server decides who may have them."""
        from .ui.theme_store import ThemeStoreDialog

        panel = self.dock.theme
        dialog = ThemeStoreDialog(panel.library, self.iface.mainWindow())
        dialog.exec()
        if dialog.installed:
            panel.tiles.reload()
            panel.show_story(self.controller.story)
        dialog.deleteLater()

    def show_account(self):
        from .ui.account_dialog import AccountDialog

        dialog = AccountDialog(self.iface.mainWindow())
        dialog.exec()
        dialog.deleteLater()

    def preview_themes(self):
        from .ui.theme_preview import ThemePreviewDialog

        dialog = ThemePreviewDialog(
            copy.deepcopy(self.controller.story),
            capture.capture_view(self.iface.mapCanvas()),
            self.iface.mainWindow(),
            library=self.dock.theme.library,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.apply_theme(dialog.theme_id)

    def import_json(self):
        path, _ = QFileDialog.getOpenFileName(
            self.iface.mainWindow(),
            tr("Import story"),
            "",
            tr("{name} story (*.json)").format(name=PRODUCT_NAME),
        )
        if not path:
            return
        try:
            story = storage.import_json(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self.iface.mainWindow(), tr("Import story"), str(exc))
            return
        if self.controller.story.chapters:
            answer = QMessageBox.question(
                self.iface.mainWindow(),
                tr("Import story"),
                tr("Replace the story in this project with the imported one?"),
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.controller.replace(story)
        self.undo.clear()
        log.info(f"Imported story from {path}")

    def export_json(self):
        path, _ = QFileDialog.getSaveFileName(
            self.iface.mainWindow(),
            tr("Export story"),
            "story.json",
            tr("{name} story (*.json)").format(name=PRODUCT_NAME),
        )
        if path:
            try:
                storage.export_json(self.controller.story, path)
            except OSError as exc:
                QMessageBox.warning(self.iface.mainWindow(), tr("Export story"), str(exc))
                return
            self._message(tr("Story saved to {}").format(path), Qgis.MessageLevel.Success)

    # Dialogs -------------------------------------------------------------

    def open_settings(self):
        from .ui.settings_dialog import SettingsDialog

        SettingsDialog(self.iface.mainWindow()).exec()

    def show_welcome(self):
        from .ui.welcome import WelcomeDialog

        WelcomeDialog(self.iface.mainWindow()).exec()

    def learn(self):
        from .ui.learn_dialog import LearnDialog

        dialog = LearnDialog(self.iface.mainWindow())
        dialog.exec()
        wanted = dialog.practice_wanted
        dialog.deleteLater()
        if wanted:
            self.open_practice()

    def open_practice(self):
        """Open the Rukato practice project, wherever the trainee saved it."""
        from .ui.learn_dialog import choose_practice

        settings = Settings()
        path = choose_practice(self.iface.mainWindow(), settings.practice_project)
        # newProject asks about unsaved work, and stops if the user presses Cancel.
        if path is None or not self.iface.newProject(True):
            return
        if not self.iface.addProject(str(path)):
            self._message(tr("The practice project couldn't be opened."),
                          Qgis.MessageLevel.Warning)
            return
        settings.practice_project = str(path)
        project = QgsProject.instance()
        if not project.crs().isValid():
            # The pack's file names Web Mercator, but QGIS ignores it. See TODO.md.
            project.setCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
            self.iface.mapCanvas().zoomToFullExtent()
        self.action.setChecked(True)
        self._message(
            tr("Practice project open. Rukato is made up, so you can't spoil anything. "
               "START_HERE.pdf is in the same folder."), Qgis.MessageLevel.Info)

    def show_about(self):
        from .ui.about import AboutDialog

        AboutDialog(self.iface.mainWindow()).exec()

    def _message(self, text: str, level):
        self.iface.messageBar().pushMessage(tr(PRODUCT_NAME), text, level=level, duration=6)
