# SPDX-License-Identifier: GPL-2.0-or-later
"""Edit one chapter: text, image, layout and map view."""

from __future__ import annotations

from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtGui import QFont, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextListFormat
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core.capture import map_themes
from ..core.model import LAYOUT_FULL, LAYOUT_SIDE, LAYOUT_SWIPE, Chapter, Image
from ..core.sanitize import clean_html, safe_url
from ..field import consent
from ..flow.journeys import seconds
from . import brand
from .brand import tr
from .sound_tab import SoundTab

LAYOUT_LABELS = [
    (LAYOUT_SIDE, "Map beside the text"),
    (LAYOUT_FULL, "Full-screen map with a text card"),
    (LAYOUT_SWIPE, "Before and after swipe"),
]


class RichTextEditor(QWidget):
    """Plain toolbar for the formatting a story allows: headings, bold, italic, links, lists."""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        self.edit = QTextEdit()
        self.edit.setAcceptRichText(False)
        self.edit.setAccessibleName(tr("Chapter text"))
        for label, tip, slot in (
            (tr("Heading"), tr("Make this line a heading"), self._heading),
            (tr("Bold"), tr("Bold"), self._bold),
            (tr("Italic"), tr("Italic"), self._italic),
            (tr("Link"), tr("Add a link"), self._link),
            (tr("List"), tr("Bullet list"), self._bullets),
        ):
            button = QToolButton()
            button.setText(label)
            button.setToolTip(tip)
            button.clicked.connect(slot)
            bar.addWidget(button)
        bar.addStretch(1)
        layout.addLayout(bar)
        layout.addWidget(self.edit)

    def set_html(self, html: str) -> None:
        self.edit.setHtml(html)

    def html(self) -> str:
        return clean_html(self.edit.toHtml())

    def _merge(self, fmt: QTextCharFormat) -> None:
        self.edit.textCursor().mergeCharFormat(fmt)
        self.edit.mergeCurrentCharFormat(fmt)

    def _bold(self) -> None:
        fmt = QTextCharFormat()
        bold = self.edit.fontWeight() < QFont.Weight.Bold
        fmt.setFontWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
        self._merge(fmt)

    def _italic(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontItalic(not self.edit.fontItalic())
        self._merge(fmt)

    def _heading(self) -> None:
        cursor = self.edit.textCursor()
        block = QTextBlockFormat()
        block.setHeadingLevel(0 if cursor.blockFormat().headingLevel() else 2)
        cursor.mergeBlockFormat(block)

    def _bullets(self) -> None:
        self.edit.textCursor().createList(QTextListFormat.Style.ListDisc)

    def _link(self) -> None:
        cursor = self.edit.textCursor()
        url, ok = QInputDialog.getText(self, tr("Add a link"), tr("Web address"))
        if not ok:
            return
        url = safe_url(url.strip())
        if not url:
            QMessageBox.warning(
                self, tr("Add a link"), tr("Use a full address that starts with https://")
            )
            return
        text = cursor.selectedText() or url
        fmt = QTextCharFormat()
        fmt.setAnchor(True)
        fmt.setAnchorHref(url)
        fmt.setFontUnderline(True)
        cursor.insertText(text, fmt)
        cursor.movePosition(QTextCursor.MoveOperation.Right)
        self.edit.setTextCursor(cursor)
        self.edit.setCurrentCharFormat(QTextCharFormat())


class ImagePicker(QWidget):
    """Image file with required alt text. Used for chapter and cover images."""

    def __init__(self, image: Image, parent=None):
        super().__init__(parent)
        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.path = QLineEdit(image.path)
        self.path.setPlaceholderText(tr("No image"))
        browse = QPushButton(tr("Browse…"))
        browse.clicked.connect(self._browse)
        row.addWidget(self.path, 1)
        row.addWidget(browse)
        layout.addRow(tr("Image"), row)
        self.alt = QLineEdit(image.alt)
        self.alt.setPlaceholderText(tr("Describe the image for people who can't see it"))
        layout.addRow(tr("Alt text"), self.alt)
        self.caption = QLineEdit(image.caption)
        layout.addRow(tr("Caption"), self.caption)
        self.credit = QLineEdit(image.credit)
        layout.addRow(tr("Credit"), self.credit)
        self.refusals = consent.for_project()
        self.refused = QLabel(tr("This photo is marked no for consent in the survey, so it "
                                 "can't be published. Choose another photo."))
        self.refused.setWordWrap(True)
        self.refused.setStyleSheet("font-weight: 600;")
        layout.addRow(self.refused)
        self.path.textChanged.connect(self._check_consent)
        self._check_consent()

    def _check_consent(self, *args) -> None:
        self.refused.setVisible(self.is_refused())

    def is_refused(self) -> bool:
        """True if the person in this photo said it can't be used."""
        return self.refusals.blocks(self.path.text().strip())

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Choose an image"), "", tr("Images (*.png *.jpg *.jpeg *.webp)")
        )
        if path:
            self.path.setText(path)

    def image(self) -> Image:
        return Image(
            path=self.path.text().strip(),
            alt=self.alt.text().strip(),
            caption=self.caption.text().strip(),
            credit=self.credit.text().strip(),
        )


class ChapterEditor(QDialog):
    recaptureRequested = pyqtSignal()  # noqa: N815

    def __init__(self, chapter: Chapter, parent=None, language: str = "en"):
        super().__init__(parent)
        self.chapter = chapter
        self.setWindowTitle(tr("Edit chapter"))
        self.resize(620, 620)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        text_tab = QWidget()
        form = QFormLayout(text_tab)
        self.title = QLineEdit(chapter.title)
        form.addRow(tr("Title"), self.title)
        self.place = QLineEdit(chapter.place_name)
        self.place.setPlaceholderText(tr("For example: Monavale, Harare"))
        form.addRow(tr("Place"), self.place)
        self.when = QLineEdit(chapter.time.start if chapter.time.mode == "date" else "")
        self.when.setPlaceholderText(tr("Optional, for example 2026-03-04 or 2026-03-04 09:40"))
        self.when.setToolTip(tr("The Timeline and Field tour layouts show it to readers."))
        form.addRow(tr("Date"), self.when)
        self.body = RichTextEditor()
        self.body.set_html(chapter.body_html)
        form.addRow(self.body)
        self.notes = QPlainTextEdit(chapter.notes)
        self.notes.setPlaceholderText(
            tr("Private notes. They are never published. The AI may read them if you allow it.")
        )
        self.notes.setMaximumHeight(90)
        form.addRow(tr("My notes"), self.notes)
        tabs.addTab(text_tab, tr("Text"))

        map_tab = QWidget()
        form = QFormLayout(map_tab)
        self.layout_choice = QComboBox()
        for key, label in LAYOUT_LABELS:
            self.layout_choice.addItem(tr(label), key)
        self.layout_choice.setCurrentIndex(max(0, self.layout_choice.findData(chapter.layout)))
        self.layout_choice.currentIndexChanged.connect(self._layout_changed)
        form.addRow(tr("Layout"), self.layout_choice)

        themes = [""] + map_themes()
        self.theme = self._theme_combo(themes, chapter.view.theme)
        form.addRow(tr("Map theme"), self.theme)
        self.before = self._theme_combo(themes, chapter.swipe_theme_before)
        self.after = self._theme_combo(themes, chapter.swipe_theme_after)
        self.before_label = QLabel(tr("Before"))
        self.after_label = QLabel(tr("After"))
        form.addRow(self.before_label, self.before)
        form.addRow(self.after_label, self.after)

        self.map_alt = QLineEdit(chapter.map_alt)
        self.map_alt.setPlaceholderText(tr("Describe what the map shows"))
        form.addRow(tr("Map alt text"), self.map_alt)
        self.map_caption = QLineEdit(chapter.map_caption)
        form.addRow(tr("Map caption"), self.map_caption)
        self.legend = QCheckBox(tr("Show a legend"))
        self.legend.setChecked(chapter.show_legend)
        form.addRow(self.legend)

        view_state = QLabel(
            tr("Map view captured.") if chapter.view.is_set else tr("No map view captured yet.")
        )
        view_state.setStyleSheet(f"color: {brand.muted()};")
        recapture = QPushButton(tr("Recapture the current map view"))
        recapture.clicked.connect(self.recaptureRequested)
        self.view_state = view_state
        form.addRow(view_state)
        form.addRow(recapture)
        tabs.addTab(map_tab, tr("Map"))

        extras = QWidget()
        form = QFormLayout(extras)
        self.picker = ImagePicker(chapter.image)
        form.addRow(self.picker)
        self.comments = QCheckBox(tr("Add a comment form to this chapter"))
        self.comments.setChecked(chapter.comments_enabled)
        form.addRow(self.comments)
        tabs.addTab(extras, tr("Image and comments"))
        self.sound = SoundTab(chapter, language)
        tabs.addTab(self.sound, tr("Sound"))

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._layout_changed()

    def _theme_combo(self, themes: list, current: str) -> QComboBox:
        combo = QComboBox()
        for name in themes:
            combo.addItem(name or tr("None"), name)
        combo.setCurrentIndex(max(0, combo.findData(current)))
        return combo

    def _layout_changed(self) -> None:
        swipe = self.layout_choice.currentData() == LAYOUT_SWIPE
        for widget in (self.before, self.after, self.before_label, self.after_label):
            widget.setVisible(swipe)

    def show_captured(self) -> None:
        self.view_state.setText(tr("Map view captured."))

    def _save(self) -> None:
        image = self.picker.image()
        if not image.is_valid:
            QMessageBox.warning(self, tr("Edit chapter"), tr("Add alt text for the image."))
            return
        if self.picker.is_refused():
            QMessageBox.warning(self, tr("Edit chapter"), self.picker.refused.text())
            return
        when = self.when.text().strip()
        if when and seconds(when) is None:
            QMessageBox.warning(self, tr("Edit chapter"),
                                tr("Write the date as year-month-day, such as 2026-03-04."))
            return
        c = self.chapter
        if when or c.time.mode == "date":
            c.time.mode, c.time.start = ("date", when) if when else ("", "")
        c.title = self.title.text().strip()
        c.place_name = self.place.text().strip()
        c.body_html = self.body.html()
        c.notes = self.notes.toPlainText()
        c.layout = self.layout_choice.currentData()
        c.view.theme = self.theme.currentData()
        c.swipe_theme_before = self.before.currentData()
        c.swipe_theme_after = self.after.currentData()
        c.map_alt = self.map_alt.text().strip()
        c.map_caption = self.map_caption.text().strip()
        c.show_legend = self.legend.isChecked()
        c.image = image
        c.comments_enabled = self.comments.isChecked()
        self.sound.save()
        self.accept()
