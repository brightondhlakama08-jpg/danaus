# SPDX-License-Identifier: GPL-2.0-or-later
"""Review AI drafts: current text and draft side by side, with Accept, Edit and Reject."""

from __future__ import annotations

from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPushButton,
    QScrollArea,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..ai import prompts, validate
from ..core.model import DRAFT_PENDING, accept_draft, get_field, reject_draft
from ..core.sanitize import clean_html
from . import brand
from .brand import tr

FIELD_LABELS = {
    "title": "Title",
    "subtitle": "Subtitle",
    "body_html": "Text",
    "map_caption": "Map caption",
    "map_alt": "Map alt text",
    "image.alt": "Image alt text",
    "narration_script": "Narration script",
}


class DraftRow:
    """One field's current text beside its draft, with its three buttons."""

    def __init__(self, dialog, owner, draft, grid: QGridLayout, row: int):
        self.dialog = dialog
        self.owner = owner
        self.draft = draft
        grid.addWidget(QLabel(f"<b>{tr(FIELD_LABELS.get(draft.target, draft.target))}</b>"),
                       row, 0, 1, 2)
        self.current = self._text(get_field(owner, draft.target) or tr("(empty)"))
        self.proposed = self._text(draft.text)
        grid.addWidget(self.current, row + 1, 0)
        grid.addWidget(self.proposed, row + 1, 1)
        self.state = QLabel()
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.state)
        self.controls = []
        for label, slot in (
            (tr("Accept"), self.accept),
            (tr("Edit"), self.edit),
            (tr("Reject"), self.reject),
        ):
            button = QPushButton(label)
            button.clicked.connect(slot)
            buttons.addWidget(button)
            self.controls.append(button)
        grid.addLayout(buttons, row + 2, 0, 1, 2)
        if draft.language != "en":
            warning = QLabel(tr(prompts.FLUENT_WARNING))
            warning.setStyleSheet(f"color: {brand.ink()}; font-weight: 600;")
            grid.addWidget(warning, row + 3, 0, 1, 2)

    def _text(self, text: str) -> QTextBrowser:
        view = QTextBrowser()
        view.setOpenLinks(False)
        view.setHtml(clean_html(text) or text)
        view.setMaximumHeight(140)
        return view

    def _finish(self, state: str) -> None:
        self.state.setText(state)
        for button in self.controls:
            button.setEnabled(False)

    def accept(self) -> None:
        accept_draft(self.owner, self.draft)
        self._finish(tr("Accepted"))

    def reject(self) -> None:
        reject_draft(self.draft)
        self._finish(tr("Rejected"))

    def edit(self) -> None:
        text, ok = QInputDialog.getMultiLineText(
            self.dialog, tr("Edit draft"), tr("Change the text, then click OK."), self.draft.text
        )
        if ok:
            html = self.draft.target == "body_html"
            accept_draft(self.owner, self.draft, clean_html(text) if html else text.strip())
            self._finish(tr("Edited and accepted"))


class ReviewDialog(QDialog):
    def __init__(self, story, parent=None):
        super().__init__(parent)
        self.story = story
        self.rows = []
        self.setWindowTitle(tr("Review AI drafts"))
        self.resize(820, 640)
        layout = QVBoxLayout(self)
        note = QLabel(
            tr("Nothing written by AI is published until you accept it. Left: now. Right: draft.")
        )
        note.setWordWrap(True)
        layout.addWidget(note)

        body = QWidget()
        column = QVBoxLayout(body)
        for owner in validate.owners(story):
            pending = [d for d in owner.drafts if d.status == DRAFT_PENDING]
            if not pending:
                continue
            heading = QLabel(validate.owner_title(owner))
            heading.setFont(brand.brand_font(12, 500))
            column.addWidget(heading)
            grid = QGridLayout()
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)
            for i, draft in enumerate(pending):
                self.rows.append(DraftRow(self, owner, draft, grid, i * 4))
            column.addLayout(grid)
        column.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        accept_all = buttons.addButton(tr("Accept all"), QDialogButtonBox.ButtonRole.ActionRole)
        accept_all.clicked.connect(self.accept_all)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept_all(self) -> None:
        for row in self.rows:
            if row.draft.status == DRAFT_PENDING:
                row.accept()

