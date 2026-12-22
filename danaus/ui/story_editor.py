# SPDX-License-Identifier: GPL-2.0-or-later
"""Edit the story's opening and closing, and choose how to start a new story."""

from __future__ import annotations

from qgis.PyQt.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QRadioButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.model import Story
from ..core.templates import TEMPLATES
from . import brand
from .brand import tr
from .chapter_editor import ImagePicker


class StoryEditor(QDialog):
    def __init__(self, story: Story, parent=None):
        super().__init__(parent)
        self.story = story
        self.setWindowTitle(tr("Opening and closing"))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        tab = QWidget()
        form = QFormLayout(tab)
        intro = story.intro
        self.title = QLineEdit(intro.title)
        self.subtitle = QLineEdit(intro.subtitle)
        self.author = QLineEdit(intro.author)
        self.date = QLineEdit(intro.date)
        self.date.setPlaceholderText(tr("For example: October 2026"))
        form.addRow(tr("Title"), self.title)
        form.addRow(tr("Subtitle"), self.subtitle)
        form.addRow(tr("Author"), self.author)
        form.addRow(tr("Date"), self.date)
        self.cover = ImagePicker(intro.cover)
        form.addRow(self.cover)
        tabs.addTab(tab, tr("Opening"))

        tab = QWidget()
        form = QFormLayout(tab)
        closing = story.closing
        self.closing_on = QCheckBox(tr("Add a closing chapter"))
        self.closing_on.setChecked(closing.enabled)
        form.addRow(self.closing_on)
        self.closing_title = QLineEdit(closing.title)
        form.addRow(tr("Title"), self.closing_title)
        self.credits = QPlainTextEdit(closing.credits)
        self.sources = QPlainTextEdit(closing.data_sources)
        self.contact = QPlainTextEdit(closing.contact)
        form.addRow(tr("Credits"), self.credits)
        form.addRow(tr("Data sources"), self.sources)
        form.addRow(tr("Contact"), self.contact)
        tabs.addTab(tab, tr("Closing"))

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _save(self) -> None:
        cover = self.cover.image()
        if not cover.is_valid:
            QMessageBox.warning(self, self.windowTitle(), tr("Add alt text for the cover image."))
            return
        if self.cover.is_refused():
            QMessageBox.warning(self, self.windowTitle(), self.cover.refused.text())
            return
        intro = self.story.intro
        intro.title = self.title.text().strip()
        intro.subtitle = self.subtitle.text().strip()
        intro.author = self.author.text().strip()
        intro.date = self.date.text().strip()
        intro.cover = cover
        closing = self.story.closing
        closing.enabled = self.closing_on.isChecked()
        closing.title = self.closing_title.text().strip()
        closing.credits = self.credits.toPlainText().strip()
        closing.data_sources = self.sources.toPlainText().strip()
        closing.contact = self.contact.toPlainText().strip()
        self.accept()


class NewStoryDialog(QDialog):
    """Blank story, or a template."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("New story"))
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("How do you want to start?")))
        self.group = QButtonGroup(self)
        self.choices = {}
        blank = QRadioButton(tr("Blank story"))
        blank.setChecked(True)
        self.choices[blank] = ""
        self.group.addButton(blank)
        layout.addWidget(blank)
        for item in TEMPLATES:
            radio = QRadioButton(tr(item.title))
            self.choices[radio] = item.id
            self.group.addButton(radio)
            layout.addWidget(radio)
            hint = QLabel(tr(item.description))
            hint.setWordWrap(True)
            hint.setStyleSheet(f"color: {brand.muted()}; margin-left: 22px;")
            layout.addWidget(hint)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Create story"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def template_id(self) -> str:
        return self.choices[self.group.checkedButton()]
