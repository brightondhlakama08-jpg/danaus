# SPDX-License-Identifier: GPL-2.0-or-later
"""Publish: save the story as one file, then choose what to do with it."""

from __future__ import annotations

from pathlib import Path

from qgis.core import QgsProject
from qgis.PyQt.QtCore import QUrl, pyqtSignal
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..audio.encode import find_ffmpeg
from ..core import story_format
from ..core.model import MAP_MODE_IMAGE, MAP_MODE_INTERACTIVE
from ..core.settings import Settings
from ..export import html
from ..export.exporter import ExportJob, ExportOptions
from ..export.report import ReportJob
from ..field import consent
from ..themes import checks
from ..themes.library import ThemeLibrary
from . import brand
from .brand import tr

MIB = 1024 * 1024


class PublishDialog(QDialog):
    badgeChanged = pyqtSignal(bool)  # noqa: N815
    fixRequested = pyqtSignal(str)  # noqa: N815 (a check's id)

    def __init__(self, story, parent=None, settings=None, project=None):
        super().__init__(parent)
        self.story = story
        self.project = project or QgsProject.instance()
        self.library = ThemeLibrary()
        self.settings = settings or Settings()
        self.job = None
        self.saved_path = ""
        self.setWindowTitle(tr("Publish"))
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)

        self.problems = QLabel()
        self.problems.setWordWrap(True)
        layout.addWidget(self.problems)
        pending = len(story.pending_drafts())
        self.pending_note = QLabel(
            tr("{} AI drafts aren't accepted yet, so they won't be published.").format(pending)
        )
        self.pending_note.setWordWrap(True)
        self.pending_note.setVisible(bool(pending))
        layout.addWidget(self.pending_note)

        self.checks_title = QLabel(tr("Can everyone read it?"))
        self.checks_title.setStyleSheet("font-weight: 600;")
        layout.addWidget(self.checks_title)
        self.checks_box = QWidget()
        self.checks_column = QVBoxLayout(self.checks_box)
        self.checks_column.setContentsMargins(0, 0, 0, 0)
        self.checks_column.setSpacing(4)
        layout.addWidget(self.checks_box)
        self.fix_buttons = {}
        self.show_checks()

        form = QFormLayout()
        self.map_mode = QComboBox()
        self.map_mode.addItem(tr("Pictures of your maps: smallest and most reliable"),
                              MAP_MODE_IMAGE)
        self.map_mode.addItem(tr("Interactive map: readers can pan and zoom"),
                              MAP_MODE_INTERACTIVE)
        self.map_mode.setCurrentIndex(max(0, self.map_mode.findData(story.map_mode)))
        form.addRow(tr("Maps"), self.map_mode)
        used = self.library.get(story.theme_id, story.theme_version)
        self.theme = QLabel(tr("{}. To change it, use Theme in the panel.").format(used.name))
        self.theme.setWordWrap(True)
        form.addRow(tr("Theme"), self.theme)
        self.with_sound = QCheckBox(tr("Include sound"))
        self.with_sound.setChecked(True)
        self.with_sound.setToolTip(tr("Leave it out for a smaller file on slow connections."))
        self.with_sound.setVisible(any(c.audio for c in story.chapters)
                                   or bool((used.data.get("sound") or {}).get("ambient")))
        form.addRow(self.with_sound)
        layout.addLayout(form)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setAccessibleName(tr("Status"))
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.hide()
        layout.addWidget(self.progress)

        row = QHBoxLayout()
        row.addStretch(1)
        self.save_button = QPushButton(tr("Save my story"))
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self.choose_path)
        self.pdf_button = QPushButton(tr("Save as PDF…"))
        self.pdf_button.setToolTip(
            tr("A report for printing or sending, with one page for each chapter"))
        self.pdf_button.clicked.connect(self.choose_pdf)
        self.link_button = QPushButton(tr("Get a link…"))
        self.link_button.setToolTip(tr("Put your story online with AFINA"))
        self.link_button.clicked.connect(self.publish_online)
        row.addWidget(self.link_button)
        row.addWidget(self.pdf_button)
        self.close_button = QPushButton(tr("Close"))
        self.close_button.clicked.connect(self._close_or_cancel)
        row.addWidget(self.save_button)
        row.addWidget(self.close_button)
        layout.addLayout(row)

        self.after = self._build_after()
        self.after.hide()
        layout.addWidget(self.after)
        self._show_problems()

    def _build_after(self) -> QWidget:
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.open_button = QPushButton(tr("Open it"))
        self.open_button.clicked.connect(self._open)
        self.folder_button = QPushButton(tr("Show the folder"))
        self.folder_button.clicked.connect(self._show_folder)
        row.addWidget(self.open_button)
        row.addWidget(self.folder_button)
        column.addLayout(row)
        # Embedding is for the web page, not the PDF.
        self.embed_box = QWidget()
        column.addWidget(self.embed_box)
        column = QVBoxLayout(self.embed_box)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(QLabel(tr("To embed it, put the story online and paste its address:")))
        self.embed_url = QLineEdit()
        self.embed_url.setPlaceholderText("https://example.org/story/")
        self.embed_url.textChanged.connect(self._update_embed)
        column.addWidget(self.embed_url)
        self.embed = QPlainTextEdit()
        self.embed.setReadOnly(True)
        self.embed.setMaximumHeight(70)
        self.embed.setAccessibleName(tr("Embed code"))
        column.addWidget(self.embed)
        copy = QPushButton(tr("Copy embed code"))
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.embed.toPlainText()))
        column.addWidget(copy)
        return box

    def _show_problems(self) -> None:
        problems = self.story.problems() + consent.problems(
            self.story, consent.for_project(self.project))
        self.problems.setText("\n".join(tr(p) for p in problems))
        self.problems.setVisible(bool(problems))
        self.save_button.setEnabled(not problems)
        self.pdf_button.setEnabled(not problems)
        self.link_button.setEnabled(not problems)

    def show_checks(self) -> None:
        """One line per check. The words say the result; the sign only repeats it."""
        while self.checks_column.count():
            old = self.checks_column.takeAt(0).widget()
            if old is not None:
                old.hide()
                old.deleteLater()
        self.fix_buttons = {}
        for check in checks.story_checks(self.story, self.project, self.library):
            line = QWidget()
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            text = check.sentence(tr)
            label = QLabel(f"✓ {text}" if check.ok else f"! {text}")
            label.setWordWrap(True)
            label.setAccessibleName(
                (tr("Passed: {}") if check.ok else tr("Needs a look: {}")).format(text))
            label.setStyleSheet(f"color: {brand.muted()};" if check.ok else "font-weight: 600;")
            row.addWidget(label, 1)
            if check.fixable:
                button = QPushButton(tr("Fix it"))
                button.setAccessibleName(tr("Fix it: {}").format(text))
                button.clicked.connect(
                    lambda _=False, name=check.id: self.fixRequested.emit(name))
                row.addWidget(button)
                self.fix_buttons[check.id] = button
            self.checks_column.addWidget(line)

    def set_story(self, story) -> None:
        """Show the story again after a fix."""
        self.story = story
        self.show_checks()

    def publish_online(self) -> None:
        from .online_dialog import OnlineDialog

        dialog = OnlineDialog(self.story, self, self.project, self.settings,
                              map_mode=self.map_mode.currentData(),
                              with_sound=self.with_sound.isChecked())
        dialog.badgeChanged.connect(self._badge_changed)
        dialog.exec()
        dialog.deleteLater()

    def _badge_changed(self, shown: bool) -> None:
        """The server took this choice, so files saved from here match the online story."""
        self.story.show_footer = shown
        self.badgeChanged.emit(shown)

    def choose_pdf(self) -> None:
        name = story_format.slugify(self.story.intro.title)
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save as PDF"), f"{name}.pdf", tr("PDF (*.pdf)"))
        if path:
            self.run_pdf(path)

    def run_pdf(self, path: str) -> None:
        self.job = ReportJob(self.story, path, self.project, self.library)
        self._run_job(self._pdf_finished)

    def _pdf_finished(self, result) -> None:
        self._idle()
        self.saved_path = result.path
        self.status.setText(
            tr("Your PDF report is saved. {:.1f} MB.").format(result.bytes / MIB))
        self.after.show()
        self.embed_box.hide()

    def _run_job(self, on_finish) -> None:
        self.job.progress.connect(self._progress)
        self.job.finished.connect(on_finish)
        self.job.failed.connect(self._failed)
        for button in (self.save_button, self.pdf_button, self.link_button,
                       *self.fix_buttons.values()):
            button.setEnabled(False)
        self.close_button.setText(tr("Cancel"))
        self.progress.show()
        self.job.start()

    def choose_path(self) -> None:
        name = story_format.slugify(self.story.intro.title)
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save my story"), f"{name}.html", tr("Web page (*.html)")
        )
        if path:
            self.run(path)

    def run(self, path: str, as_zip: bool = False, force: bool = False) -> None:
        options = ExportOptions(
            path=path,
            map_mode=self.map_mode.currentData(),
            as_zip=as_zip,
            limit_mb=self.settings.export_limit_mb,
            force=force,
            ffmpeg=find_ffmpeg(self.settings.ffmpeg_path),
            with_sound=self.with_sound.isChecked(),
        )
        self.job = ExportJob(self.story, options)
        self._run_job(self._finished)

    def _progress(self, text: str, done: int, total: int) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        self.status.setText(tr(text))

    def _idle(self) -> None:
        self.job = None
        self.progress.hide()
        for button in (self.save_button, self.pdf_button, self.link_button,
                       *self.fix_buttons.values()):
            button.setEnabled(True)
        self.close_button.setText(tr("Close"))

    def _finished(self, result) -> None:
        path = self.job.options.path
        self._idle()
        if result.over_limit:
            self._offer_zip(path, result.message)
            return
        self.saved_path = result.path
        self.status.setText(
            tr("Saved. {:.1f} MB. It opens on any laptop or phone, with no internet.").format(
                result.bytes / MIB
            )
        )
        if result.message:
            self.status.setText(self.status.text() + chr(10) + tr(result.message))
        self.after.show()
        self.embed_box.show()
        self._update_embed()

    def _offer_zip(self, path: str, message: str) -> None:
        box = QMessageBox(self)
        box.setWindowTitle(tr("Publish"))
        box.setText(tr(message))
        as_zip = box.addButton(tr("Save a zip folder"), QMessageBox.ButtonRole.AcceptRole)
        anyway = box.addButton(tr("Keep one file anyway"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked == as_zip:
            self.run(str(Path(path).with_suffix(".zip")), as_zip=True)
        elif clicked == anyway:
            self.run(path, force=True)

    def _failed(self, message: str) -> None:
        self._idle()
        self.status.setText(tr(message))

    def _close_or_cancel(self) -> None:
        if self.job is not None:
            self.job.cancel()
        else:
            self.reject()

    def _open(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.saved_path))

    def _show_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.saved_path).parent)))

    def _update_embed(self) -> None:
        url = self.embed_url.text().strip() or "https://example.org/story/"
        self.embed.setPlainText(html.embed_snippet(url, self.story.intro.title))

