# SPDX-License-Identifier: GPL-2.0-or-later
"""Partner reporting: sign in, fill in a lead's template, see what goes, and submit it.

Nothing about the report leaves this computer until Submit is pressed.
"""

from __future__ import annotations

import base64

from qgis.core import QgsProject
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QPixmap
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..account import api, moments
from ..field import consent
from ..reporting import forms
from ..reporting.package import PackageJob
from . import brand
from .account_window import NOT_OPEN, SIGN_IN, AccountWindow  # noqa: F401 (used by callers)
from .brand import tr
from .labels import plain, size_text

STATUS = {
    forms.NOT_STARTED: "Not sent yet",
    forms.SUBMITTED: "Sent, waiting for review",
    forms.CHANGES: "Changes asked for",
    forms.APPROVED: "Approved",
}
REPORTS, FORM, REVIEW = range(2, 5)


class ReportingDialog(AccountWindow):
    TITLE = "Partner reporting"
    CLOSED_TITLE = "Partner reporting isn't open yet"
    CLOSED = ("It lets a lead organisation collect a chapter from each partner and put them into "
              "one programme story. It needs an AFINA account, and accounts aren't open yet.")

    def __init__(self, get_story, add_chapter, parent=None, project=None, settings=None,
                 transport=None):
        """get_story() returns the open story. add_chapter(title, notes) adds one to it and
        returns its id."""
        super().__init__(parent, settings, transport)
        self.get_story = get_story
        self.add_chapter = add_chapter
        self.project = project or QgsProject.instance()
        self.job = None
        self.template = None
        self.package = None
        self.editors = {}  # question id: widget
        self.layer_combos = {}  # slot id: combo
        self.resize(640, 700)
        self.open_window(self._reports_page, self._form_page, self._review_page)

    def home(self) -> None:
        self.load_reports()

    def label_for(self, name: str) -> str:
        return self.template.label_for(name) if self.template else ""

    def before_sign_out(self) -> None:
        self._keep_answers()
        self.template = self.package = None

    # The list of reports ---------------------------------------------------------------------

    def _reports_page(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        self.who = plain(bold=True)
        column.addWidget(self.who)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setAccessibleName(tr("Your reports"))
        self.list.currentItemChanged.connect(self._report_chosen)
        self.list.itemActivated.connect(lambda _item: self.open_report())
        column.addWidget(self.list, 1)
        self.empty = plain(tr("No reports yet. When a lead organisation invites you, its report "
                              "shows here."))
        self.empty.hide()
        column.addWidget(self.empty)
        row = QHBoxLayout()
        self.refresh_button = self._button(tr("Refresh"), self.load_reports)
        self.story_button = self._button(tr("Open the programme story"), self.open_story)
        self.story_button.setToolTip(tr("Every approved chapter, in one story"))
        self.open_button = self._button(tr("Open report"), self.open_report)
        row.addWidget(self.refresh_button)
        row.addStretch(1)
        row.addWidget(self.story_button)
        row.addWidget(self.open_button)
        column.addLayout(row)
        self.lead_box = QWidget()
        lead = QHBoxLayout(self.lead_box)
        lead.setContentsMargins(0, 0, 0, 0)
        self.lead_buttons = {}
        for feature, text in ((moments.PARTNER, tr("Invite a partner…")),
                              (moments.DONOR_PDF, tr("Donor PDF…")),
                              (moments.DATA_EXPORT, tr("Reporting data…"))):
            button = self._button(text, lambda to=feature: self.open_link(
                to, template=self.chosen().id))
            button.setToolTip(tr("Opens the AFINA website in your browser"))
            self.lead_buttons[feature] = button
            lead.addWidget(button)
        lead.addStretch(1)
        column.addWidget(self.lead_box)
        return page

    def load_reports(self) -> None:
        self._go(REPORTS)
        self._call(api.templates(), self._show_reports)

    def _show_reports(self, reply: dict) -> None:
        self.list.clear()
        found = reply.get("templates")
        for data in found if isinstance(found, list) else []:
            try:
                item = forms.template_from(data)
            except ValueError:
                continue
            state = tr("You lead this") if item.role == forms.LEAD else tr(
                STATUS.get(item.status, STATUS[forms.NOT_STARTED]))
            details = [p for p in (item.programme, item.lead, self._due(item), state) if p]
            row = QListWidgetItem(f"{item.title}\n{' · '.join(details)}")
            row.setData(Qt.ItemDataRole.UserRole, item)
            self.list.addItem(row)
        self.who.setText(tr("Your reports"))
        self.empty.setVisible(not self.list.count())
        self.list.setVisible(bool(self.list.count()))
        self.list.setCurrentRow(0)
        self._report_chosen()

    def _due(self, item) -> str:
        if not item.due_at:
            return ""
        late = item.is_overdue and item.status in (forms.NOT_STARTED, forms.CHANGES)
        return (tr("Was due {}") if late and item.role != forms.LEAD else
                tr("Due {}")).format(item.due_at)

    def chosen(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _report_chosen(self, *args) -> None:
        item = self.chosen()
        leads = item is not None and item.role == forms.LEAD
        self.open_button.setEnabled(item is not None and not leads)
        self.lead_box.setVisible(leads)
        self.story_button.setVisible(leads)
        self.story_button.setEnabled(leads and item.story_ready)

    def open_story(self) -> None:
        item = self.chosen()

        if item is not None and item.story_ready:
            self._call(api.programme_story(item.id), lambda reply: self.open_reply(
                reply, tr("The programme story is open in your browser.")))

    # Filling in a report ---------------------------------------------------------------------

    def _form_page(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        column.addWidget(self.scroll, 1)
        self.todo = plain()
        self.todo.setAccessibleName(tr("Still to do"))
        column.addWidget(self.todo)
        row = QHBoxLayout()
        self.back_button = self._button(tr("Back to reports"), self.leave_form)
        self.next_button = self._button(tr("See what will be sent"), self.review)
        row.addWidget(self.back_button)
        row.addStretch(1)
        row.addWidget(self.next_button)
        column.addLayout(row)
        return page

    def open_report(self) -> None:
        item = self.chosen()
        if item is None or item.role == forms.LEAD:
            return

        def done(reply):
            try:
                self.show_template(forms.template_from(reply))
            except (ValueError, TypeError, KeyError):
                self._failed(api.ApiError(api.UNEXPECTED))

        self._call(api.template(item.id), done)

    def show_template(self, template) -> None:
        self.template = template
        self.package = None
        self.refusals = consent.for_project(self.project)
        answers = forms.load_answers(template.id, self.project) or forms.Answers(
            values={k: str(v) for k, v in template.values.items() if v is not None})
        self.scroll.setWidget(self._build_form(template, answers))
        self._go(FORM)
        self._show_todo()

    def _build_form(self, template, answers) -> QWidget:
        box = QWidget()
        column = QVBoxLayout(box)
        column.addWidget(plain(template.title, bold=True))
        details = [template.programme, template.lead, self._due(template),
                   tr(STATUS.get(template.status, STATUS[forms.NOT_STARTED]))]
        column.addWidget(plain(" · ".join(d for d in details if d), muted=True))
        if template.instructions:
            column.addWidget(plain(template.instructions))
        self.comment_labels = []
        if template.comments:
            column.addWidget(plain(tr("Comments from the reviewer"), bold=True))
            for comment in template.comments:
                about = tr("Chapter") if comment.about == forms.CHAPTER else (
                    template.label_for(comment.about))
                who = " · ".join(p for p in (comment.author, comment.when, about) if p)
                label = plain(f"{who}\n{comment.body}")
                label.setStyleSheet(f"border-left: 3px solid {brand.SKY}; padding-left: 8px;")
                column.addWidget(label)
                self.comment_labels.append(label)

        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.chapter = QComboBox()
        self._fill_chapters(answers.chapter)
        self.chapter.currentIndexChanged.connect(self._edited)
        form.addRow(tr("Your chapter (needed)"), self.chapter)
        hints = [template.chapter_hint]
        if template.max_words:
            hints.append(tr("Up to {} words.").format(template.max_words))
        if template.photo_required:
            hints.append(tr("It needs a photo you have consent for."))
        if any(hints):
            form.addRow(plain(" ".join(h for h in hints if h), muted=True))
        if template.status != forms.APPROVED:
            self.new_chapter_button = self._button(
                tr("Add a chapter for this report"), self._new_chapter)
            form.addRow(self.new_chapter_button)

        self.editors = {}
        for question in template.questions:
            editor = self._editor(question, str(answers.values.get(question.id, "")))
            self.editors[question.id] = editor
            form.addRow(self._label(question), editor)
            if question.help:
                form.addRow(plain(question.help, muted=True))
        self.layer_combos = {}
        layers = [node.layer() for node in self.project.layerTreeRoot().findLayers()]
        for slot in template.layers:
            combo = QComboBox()
            combo.addItem(tr("Choose a layer") if slot.required else tr("None"), "")
            for layer in layers:
                if forms.fits(slot, layer):
                    combo.addItem(layer.name(), layer.id())
            combo.setCurrentIndex(max(0, combo.findData(answers.layers.get(slot.id) or "")))
            combo.currentIndexChanged.connect(self._edited)
            self.layer_combos[slot.id] = combo
            form.addRow(self._label(slot), combo)
            form.addRow(plain(
                tr("Sends its places and only these columns: {}.").format(", ".join(slot.columns))
                if slot.columns else tr("Sends its places, and no columns."), muted=True))
        column.addLayout(form)
        column.addStretch(1)
        return box

    def _label(self, item) -> str:
        # An "&" in a form label would become a keyboard shortcut.
        name = item.label.replace("&", "&&")
        return tr("{} (needed)").format(name) if item.required else name

    def _editor(self, question, text: str) -> QWidget:
        if question.type == forms.CHOICE:
            editor = QComboBox()
            editor.addItem(tr("Choose an answer"), "")
            for option in question.options:
                editor.addItem(option, option)
            editor.setCurrentIndex(max(0, editor.findData(text)))
            editor.currentIndexChanged.connect(self._edited)
        elif question.type == forms.LONG_TEXT:
            editor = QPlainTextEdit(text)
            editor.setTabChangesFocus(True)
            editor.setMaximumHeight(110)
            editor.textChanged.connect(self._edited)
        else:
            editor = QLineEdit(text)
            if question.type == forms.DATE:
                editor.setPlaceholderText(tr("year-month-day, such as 2026-03-04"))
            editor.textChanged.connect(self._edited)
        editor.setAccessibleName(question.label)
        return editor

    def _fill_chapters(self, chosen: str) -> None:
        self.chapter.clear()
        self.chapter.addItem(tr("Choose a chapter from your story"), "")
        for n, chapter in enumerate(self.get_story().chapters, 1):
            self.chapter.addItem(chapter.title or tr("Chapter {}").format(n), chapter.id)
        self.chapter.setCurrentIndex(max(0, self.chapter.findData(chosen)))

    def _new_chapter(self) -> None:
        template = self.template
        new = self.add_chapter(template.chapter_title or template.title, template.chapter_hint)
        self.chapter.blockSignals(True)
        self._fill_chapters(new)
        self.chapter.blockSignals(False)
        self._edited()
        self.status.setText(tr("Added to your story, with the map as it is now. Close this "
                               "window to write it. Your answers here are kept."))

    def answers(self) -> forms.Answers:
        values = {}
        for name, editor in self.editors.items():
            if isinstance(editor, QComboBox):
                values[name] = editor.currentData() or ""
            elif isinstance(editor, QPlainTextEdit):
                values[name] = editor.toPlainText()
            else:
                values[name] = editor.text()
        layers = {name: combo.currentData() for name, combo in self.layer_combos.items()
                  if combo.currentData()}
        return forms.Answers(self.chapter.currentData() or "", values, layers)

    def _edited(self, *args) -> None:
        self.status.clear()
        self._show_todo()

    def problems(self) -> list:
        answers = self.answers()
        return forms.problems(self.template, answers, self.get_story().chapter(answers.chapter),
                              self.project, self.refusals)

    def _show_todo(self) -> None:
        if self.template.status == forms.APPROVED:
            self.todo.setText(tr("This report is approved. There is nothing more to send."))
            self.next_button.setEnabled(False)
            return
        found = [p.sentence(tr) for p in self.problems()]
        shown = [f"• {text}" for text in found[:5]]
        if len(found) > 5:
            shown.append(tr("and {} more").format(len(found) - 5))
        self.todo.setText("\n".join([tr("Before you can send it:"), *shown]) if found else
                          tr("Everything needed is here."))
        self.next_button.setEnabled(not found)

    def _keep_answers(self) -> None:
        """Save the answers in the project, on this computer."""
        if self.template is not None and self.template.status != forms.APPROVED and (
                self.pages.currentIndex() in (FORM, REVIEW)):
            answers = self.answers()
            if answers.chapter or answers.layers or any(answers.values.values()):
                forms.save_answers(self.template.id, answers, self.project)

    def leave_form(self) -> None:
        self._keep_answers()
        self.load_reports()

    # Checking what goes, then sending it -----------------------------------------------------

    def _review_page(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        self.review_title = plain(bold=True)
        column.addWidget(self.review_title)
        self.review_scroll = QScrollArea()
        self.review_scroll.setWidgetResizable(True)
        column.addWidget(self.review_scroll, 1)
        column.addWidget(plain(tr("Nothing has been sent yet."), muted=True))
        row = QHBoxLayout()
        self.change_button = self._button(tr("Go back and change it"), self._back_to_form)
        self.submit_button = self._button(tr("Submit"), self.submit)
        row.addWidget(self.change_button)
        row.addStretch(1)
        row.addWidget(self.submit_button)
        column.addLayout(row)
        return page

    def _back_to_form(self) -> None:
        self.package = None
        self.status.clear()
        self._go(FORM)
        self._show_todo()

    def review(self) -> None:
        """Put the report together on this computer and list everything in it."""
        if self.job is not None or self.problems():
            self._show_todo()
            return
        self._keep_answers()
        self._busy(tr("Putting your report together on this computer…"))
        job = PackageJob(self.template, self.answers(), self.get_story(), self.project, self)

        def end(show, value):
            if self.job is not job:
                return
            self.job = None
            self._idle()
            show(value)

        job.finished.connect(lambda package: end(self.show_package, package))
        job.failed.connect(lambda text: end(self.status.setText, tr(text)))
        self.job = job
        job.start()

    def show_package(self, package) -> None:
        self.package = package
        payload, template = package.payload, self.template
        chapter = payload["chapter"]
        self.review_title.setText(
            tr("This goes to {}, through AFINA").format(template.lead or template.programme))
        box = QWidget()
        column = QVBoxLayout(box)
        self.review_lines = []

        def line(title, text=""):
            column.addWidget(plain(title, bold=True))
            if text:
                column.addWidget(plain(text))
            self.review_lines.append(f"{title}: {text}")

        words = forms.words_in(self.get_story().chapter(self.answers().chapter))
        line(tr("Chapter: {}").format(chapter["title"]), tr("{} words").format(words))
        pictures = {a["id"]: a for a in payload["assets"]}
        for title, image in ((tr("Map picture"), chapter.get("mapImage")),
                             (tr("Photo"), chapter.get("image"))):
            asset = pictures.get((image or {}).get("asset"))
            if asset is None:
                continue
            line(title, image.get("caption") or image.get("alt") or "")
            picture = QPixmap()
            picture.loadFromData(base64.b64decode(asset["data"].partition(",")[2]))
            label = QLabel()
            label.setPixmap(picture.scaledToWidth(
                280, Qt.TransformationMode.SmoothTransformation))
            label.setAccessibleName(title)
            column.addWidget(label)
        for question in template.questions:
            if question.id in payload["values"]:
                line(question.label, str(payload["values"][question.id]))
        columns = {slot.id: slot.columns for slot in template.layers}
        for layer in payload["layers"]:
            line(tr("Layer: {}").format(layer["name"]),
                 tr("{count} places, with these columns: {columns}").format(
                     count=layer["feature_count"], columns=", ".join(columns[layer["id"]]))
                 if columns[layer["id"]] else
                 tr("{} places, with no columns").format(layer["feature_count"]))
        line(tr("Size"), size_text(package.bytes))
        column.addStretch(1)
        self.review_scroll.setWidget(box)
        fits = package.bytes <= template.max_bytes
        self.submit_button.setEnabled(fits)
        self._go(REVIEW)
        if not fits:
            self.status.setText(tr("This is over the limit of {}. Use a smaller photo or fewer "
                                   "features.").format(size_text(template.max_bytes)))
        self.submit_button.setFocus()

    def submit(self) -> None:
        if self.package is None or not self.submit_button.isEnabled():
            return
        package = self.package

        def done(reply):
            self.package = None
            QMessageBox.information(
                self, self.windowTitle(),
                tr("Your report was sent. {} will review it, and any comments show here.").format(
                    self.template.lead or tr("The lead organisation")))
            self.load_reports()

        def failed(error):
            self._failed(error)
            if error.kind == api.REJECTED:  # something to change: go back to the answers
                words = self.status.text()
                self._back_to_form()
                self.status.setText(words)

        self._call(api.submit(self.template.id, package.payload, package.key), done, failed,
                   tr("Sending your report…"))

    # Closing -----------------------------------------------------------------------------------

    def done(self, result) -> None:
        self._keep_answers()
        job, self.job = self.job, None
        if job is not None:
            job.cancel()
        super().done(result)
