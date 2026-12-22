# SPDX-License-Identifier: GPL-2.0-or-later
"""Ask Claude to design a theme, from a description or from a logo's colours.

Only the words typed here, or the logo's main colours, are sent. The logo itself and the
project stay on this computer. The reply is a suggestion that the builder shows beside the
theme as it is now.
"""

from __future__ import annotations

from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtGui import QImageReader
from qgis.PyQt.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from ..ai import client, cost, prompts, task
from ..core import secrets, tasks
from ..core.settings import MODE_OWN_KEY, Settings
from ..themes import design
from . import brand
from .ai_dialog import PreviewDialog
from .brand import tr

MAX_WORDS = 1000  # characters in a description; a brief, not an essay


class ThemeAiDialog(QDialog):
    designReady = pyqtSignal(dict)  # noqa: N815 (a design for themes.design.apply)

    def __init__(self, from_logo: bool, parent=None, settings=None, transport=None):
        super().__init__(parent)
        self.from_logo = from_logo
        self.settings = settings or Settings()
        self.transport = transport or task.qgis_transport(self.settings.timeout_s)
        self.colours = []
        self.task = None
        self.setWindowTitle(tr("Theme from a logo") if from_logo
                            else tr("Theme from a description"))
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        note = QLabel(
            tr("Choose your logo. Its main colours are worked out on this computer, and the "
               "logo is never sent.") if from_logo else
            tr("Say how the theme should feel, who it's for, or which colours you'd like."))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.words = QPlainTextEdit()
        self.words.setMaximumHeight(90)
        if from_logo:
            row = QHBoxLayout()
            self.choose_button = QPushButton(tr("Choose a logo…"))
            self.choose_button.clicked.connect(self.choose_logo)
            row.addWidget(self.choose_button)
            self.found = QLabel(tr("No logo chosen yet."))
            row.addWidget(self.found, 1)
            layout.addLayout(row)
            self.words.setPlaceholderText(tr("Anything else to keep in mind (optional)"))
            self.words.setAccessibleName(tr("Anything else to keep in mind"))
        else:
            self.words.setPlaceholderText(
                tr("For example: calm and natural, for a wetland conservation report"))
            self.words.setAccessibleName(tr("Describe the theme"))
        self.words.textChanged.connect(self._update)
        layout.addWidget(self.words)

        self.cost_label = QLabel()
        self.cost_label.setWordWrap(True)
        self.cost_label.setStyleSheet(f"color: {brand.muted()};")
        layout.addWidget(self.cost_label)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setAccessibleName(tr("Status"))
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        layout.addWidget(self.progress)

        row = QHBoxLayout()
        self.preview_button = QPushButton(tr("Preview what will be sent"))
        self.preview_button.clicked.connect(
            lambda: PreviewDialog(self.request().preview, self).exec())
        row.addWidget(self.preview_button)
        row.addStretch(1)
        self.plain_button = QPushButton(tr("Use these colours without AI"))
        self.plain_button.setToolTip(tr("Works offline and costs nothing"))
        self.plain_button.setVisible(from_logo)
        self.plain_button.clicked.connect(self._without_ai)
        row.addWidget(self.plain_button)
        self.send_button = QPushButton(tr("Ask Claude"))
        self.send_button.setDefault(True)
        self.send_button.clicked.connect(self.send)
        row.addWidget(self.send_button)
        self.close_button = QPushButton(tr("Close"))
        self.close_button.clicked.connect(self._close_or_cancel)
        row.addWidget(self.close_button)
        layout.addLayout(row)
        self._update()

    # What is sent --------------------------------------------------------

    def choose_logo(self) -> None:
        kinds = " ".join(f"*.{bytes(k).decode()}" for k in QImageReader.supportedImageFormats())
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Choose a logo"), "", tr("Pictures ({})").format(kinds))
        if path:
            self.read_logo(path)

    def read_logo(self, path: str) -> None:
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        image = reader.read()
        self.colours = [] if image.isNull() else design.logo_colours(image)
        if self.colours:
            self.found.setText("&nbsp; ".join(
                f'<span style="color:{c}">■</span> {c}' for c in self.colours))
        else:
            self.found.setText(tr("No colours could be read from that picture. Try a PNG."))
        self._update()

    def brief(self) -> str:
        words = self.words.toPlainText().strip()[:MAX_WORDS]
        if not self.from_logo:
            return words
        return "\n".join(p for p in ("Logo colours: " + ", ".join(self.colours), words) if p)

    def request(self) -> client.Request:
        s = self.settings
        action = prompts.THEME_LOGO if self.from_logo else prompts.THEME_DESCRIBE
        return client.build_request(
            action, self.brief(), s.draft_model, s.fast_model, s.anthropic_url)

    def _update(self) -> None:
        ready = bool(self.colours if self.from_logo else self.words.toPlainText().strip())
        for button in (self.preview_button, self.send_button, self.plain_button):
            button.setEnabled(ready and self.task is None)
        self.cost_label.clear()
        if ready and self.settings.connection_mode == MODE_OWN_KEY:
            request = self.request()
            usd = cost.estimate_usd(request.preview, prompts.ACTIONS[request.action].max_tokens,
                                    request.model, self.settings.prices())
            if usd is not None:
                self.cost_label.setText(
                    tr("Estimated cost on your key: about US${:.3f}").format(usd))

    # Sending -------------------------------------------------------------

    def send(self) -> None:
        try:
            key = secrets.read(secrets.ANTHROPIC, self.settings)
        except secrets.SecretStoreError as exc:
            self.status.setText(str(exc))
            return
        if self.settings.connection_mode != MODE_OWN_KEY or not key:
            self.status.setText(tr(str(client.AiError(client.NO_KEY))))
            return
        request = self.request()
        self.task = task.AiTask(
            tr("Designing a theme"), lambda feedback: request, key, self.transport)
        self.task.finished_ok.connect(self._done)
        self.task.failed.connect(self._failed)
        self._busy(True)
        self.status.setText(tr("Designing. This can take a minute."))
        tasks.start(self.task)

    def _without_ai(self) -> None:
        self.designReady.emit(design.from_colours(self.colours))
        self.accept()

    def _busy(self, busy: bool) -> None:
        self.progress.setVisible(busy)
        self.close_button.setText(tr("Cancel") if busy else tr("Close"))
        self._update()

    def _done(self, result: dict) -> None:
        self.task = None
        self._busy(False)
        self.designReady.emit(result)
        self.accept()

    def _failed(self, kind: str, message: str) -> None:
        self.task = None
        self._busy(False)
        self.status.setText(tr(message))

    def _close_or_cancel(self) -> None:
        if self.task is not None:
            self.task.cancel()
        else:
            self.reject()

    def reject(self) -> None:
        if self.task is not None:
            self.task.cancel()
        super().reject()
