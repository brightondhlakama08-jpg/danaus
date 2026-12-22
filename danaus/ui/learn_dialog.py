# SPDX-License-Identifier: GPL-2.0-or-later
"""Learn: the user guide, which works offline, and the ways into the training."""

from __future__ import annotations

from pathlib import Path

from qgis.PyQt.QtCore import QStandardPaths, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)

from .. import practice
from ..account.api import is_safe_address
from ..constants import PRODUCT_NAME, TRAINING_URL
from . import brand
from .brand import tr
from .labels import plain

GUIDE = Path(__file__).resolve().parent.parent / "help" / "user-guide.md"


def training_ready() -> bool:
    return is_safe_address(TRAINING_URL)


class LearnDialog(QDialog):
    """practice_wanted is true when the user asked to open the practice project."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.practice_wanted = False
        self.setWindowTitle(tr("Learn {name}").format(name=PRODUCT_NAME))
        self.setMinimumSize(640, 480)
        self.resize(760, 640)
        layout = QVBoxLayout(self)

        ways = QHBoxLayout()
        self.practice_button = QPushButton(tr("Open practice project"))
        self.practice_button.clicked.connect(self._practice)
        self.training_button = QPushButton(tr("Open the training page"))
        self.training_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(TRAINING_URL)))
        self.training_button.setEnabled(training_ready())
        ways.addWidget(self.practice_button)
        ways.addWidget(self.training_button)
        ways.addStretch(1)
        layout.addLayout(ways)
        self.note = plain(tr(
            "The practice project is a made-up district with water points to map. The training "
            "page opens in your browser."), muted=True)
        if not training_ready():
            self.note.setText(tr(
                "The training page isn't open yet. The guide below works without internet."))
        layout.addWidget(self.note)

        self.guide = QTextBrowser()
        self.guide.setOpenExternalLinks(True)
        self.guide.document().setDefaultStyleSheet(f"a {{ color: {brand.LINK}; }}")
        self.guide.setAccessibleName(tr("User guide"))
        self.guide.setMarkdown(GUIDE.read_text(encoding="utf-8"))
        layout.addWidget(self.guide, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.guide.setFocus()

    def _practice(self) -> None:
        self.practice_wanted = True
        self.accept()


def usual_folders() -> list:
    places = QStandardPaths.StandardLocation
    return [QStandardPaths.writableLocation(p) for p in (
        places.DownloadLocation, places.DocumentsLocation, places.DesktopLocation,
        places.HomeLocation)]


def choose_practice(parent, last: str = "") -> Path | None:
    """The practice project's file: found, unzipped or picked by the user. None if they stop."""
    project, archive = practice.find(usual_folders(), last)
    if project:
        return project
    if archive:
        answer = QMessageBox.question(
            parent, tr("Open practice project"),
            tr("The practice pack is still zipped:\n{path}\n\nUnzip it into the same folder and "
               "open it?").format(path=archive))
        return _unzip(parent, archive) if answer == QMessageBox.StandardButton.Yes else None
    return _ask(parent)


def _ask(parent) -> Path | None:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Information)
    box.setWindowTitle(tr("Open practice project"))
    box.setText(tr("The Rukato practice pack isn't in your Downloads, Documents or Desktop."))
    box.setInformativeText(
        tr("Download it from the training page, then try again. If you saved it somewhere else, "
           "choose the zip or {file}.").format(file=practice.PROJECT) if training_ready() else
        tr("Ask your trainer for the pack. If you have it, choose the zip or {file}.").format(
            file=practice.PROJECT))
    choose = box.addButton(tr("Choose the file…"), QMessageBox.ButtonRole.AcceptRole)
    page = (box.addButton(tr("Open the training page"), QMessageBox.ButtonRole.ActionRole)
            if training_ready() else None)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.exec()
    if page is not None and box.clickedButton() is page:
        QDesktopServices.openUrl(QUrl(TRAINING_URL))
        return None
    if box.clickedButton() is not choose:
        return None
    path, _filter = QFileDialog.getOpenFileName(
        parent, tr("Choose the practice pack"), usual_folders()[0],
        f"{tr('Practice pack')} ({practice.PROJECT} *.zip)")
    if not path:
        return None
    return _unzip(parent, Path(path)) if path.lower().endswith(".zip") else Path(path)


def _unzip(parent, archive: Path) -> Path | None:
    try:
        return practice.unzip(archive)
    except practice.PackError as exc:
        QMessageBox.warning(parent, tr("Open practice project"), tr(str(exc)))
        return None
