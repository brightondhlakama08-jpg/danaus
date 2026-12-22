# SPDX-License-Identifier: GPL-2.0-or-later
"""First-run welcome: the three steps on one screen."""

from __future__ import annotations

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
)

from ..constants import DESCRIPTION, PRODUCT_NAME
from ..core.settings import Settings
from . import brand
from .brand import tr

STEPS = [
    (
        "Make my story",
        "Click one button. It picks chapters from your map, works out the mood of each "
        "place from your data, and writes a draft.",
    ),
    (
        "Check the draft",
        "Read each chapter and change anything you like. Nothing written by AI is "
        "published until you accept it.",
    ),
    (
        "Publish",
        "Save one file that opens on any laptop or phone, even without internet. "
        "You can also share it with a link.",
    ),
]


class WelcomeDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Welcome to {name}").format(name=PRODUCT_NAME))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)

        header = QHBoxLayout()
        header.addWidget(brand.Wordmark(280), 1)
        layout.addLayout(header)

        steps = tr("Turn this project into a story in three steps.")
        intro = QLabel(f"<b>{tr(DESCRIPTION)}</b> {steps}")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(14)
        for row, (title, text) in enumerate(STEPS):
            number = QLabel(str(row + 1))
            number.setFixedSize(30, 30)
            number.setAlignment(Qt.AlignmentFlag.AlignCenter)
            number.setStyleSheet(
                f"background: {brand.GOLD}; color: {brand.CHARCOAL}; "
                "border-radius: 15px; font-weight: 600;"
            )
            number.setAccessibleName(tr("Step {}").format(row + 1))
            heading = QLabel(f"<b>{tr(title)}</b>")
            body = QLabel(tr(text))
            body.setWordWrap(True)
            body.setStyleSheet(f"color: {brand.muted()};")
            grid.addWidget(number, row * 2, 0, 2, 1, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(heading, row * 2, 1)
            grid.addWidget(body, row * 2 + 1, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)

        note = QLabel(
            tr(
                "AI writing is optional, and you can always write the story yourself. "
                "To use it, add your Anthropic API key in Settings."
            )
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {brand.muted()};")
        layout.addWidget(note)

        self.dont_show = QCheckBox(tr("Don't show this again"))
        self.dont_show.setChecked(not Settings().show_welcome)
        layout.addWidget(self.dont_show)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Get started"))
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    def done(self, result):
        Settings().show_welcome = not self.dont_show.isChecked()
        super().done(result)
