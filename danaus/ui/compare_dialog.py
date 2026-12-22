# SPDX-License-Identifier: GPL-2.0-or-later
"""Before and after, side by side. Nothing changes until you accept it."""

from __future__ import annotations

from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtGui import QPixmap
from qgis.PyQt.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from ..themes import author, design
from . import brand
from .brand import tr

PICTURE = QSize(400, 250)


def picture(data: dict, size: QSize = PICTURE) -> QPixmap:
    return QPixmap.fromImage(author.draw_sample(data, size))


class CompareDialog(QDialog):
    """Two themes, or two layouts of one, with a list of what differs."""

    def __init__(self, before: dict, after: dict, reason: str = "", parent=None,
                 title: str = "", accept: str = "", keep: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title or tr("Before and after"))
        layout = QVBoxLayout(self)
        if reason:
            why = QLabel(reason)
            why.setTextFormat(Qt.TextFormat.PlainText)  # AI words, never markup
            why.setWordWrap(True)
            layout.addWidget(why)
        grid = QGridLayout()
        for column, (heading, data) in enumerate(((tr("Now"), before), (tr("Suggested"), after))):
            name = QLabel(heading)
            name.setStyleSheet("font-weight: 600;")
            grid.addWidget(name, 0, column)
            shown = QLabel()
            shown.setPixmap(picture(data))
            shown.setAccessibleName(heading)
            shown.setStyleSheet(f"border: 1px solid {brand.LINE};")
            grid.addWidget(shown, 1, column)
        layout.addLayout(grid)
        self.lines = []
        list_grid = QGridLayout()
        list_grid.setColumnStretch(2, 1)
        for row, (what, old, new) in enumerate(design.changes(before, after)):
            list_grid.addWidget(QLabel(tr(what)), row, 0)
            for column, value in ((1, old), (2, new)):
                text = QLabel()
                text.setTextFormat(Qt.TextFormat.RichText)
                text.setText(self._swatches(value))
                list_grid.addWidget(text, row, column)
            self.lines.append((what, old, new))
        layout.addLayout(list_grid)
        row = QHBoxLayout()
        row.addStretch(1)
        self.accept_button = QPushButton(accept or tr("Use this design"))
        self.accept_button.clicked.connect(self.accept)
        self.keep_button = QPushButton(keep or tr("Keep mine"))
        self.keep_button.clicked.connect(self.reject)
        # Pressing Return by accident keeps the author's own work.
        self.keep_button.setDefault(True)
        row.addWidget(self.accept_button)
        row.addWidget(self.keep_button)
        layout.addLayout(row)

    @staticmethod
    def _swatches(value: str) -> str:
        """Colours as a block and their code. Other values are names from our own lists."""
        parts = []
        for word in value.split() if value.startswith("#") else [value]:
            block = f'<span style="color:{word}">■</span> ' if word.startswith("#") else ""
            parts.append(f"{block}{tr(word)}")
        return "&nbsp; ".join(parts) or "–"
