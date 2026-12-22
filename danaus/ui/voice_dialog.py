# SPDX-License-Identifier: GPL-2.0-or-later
"""AI voice-over: AFINA reads the narration aloud. The author listens before using it."""

from __future__ import annotations

import base64
import binascii

from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget

from ..account import api
from ..audio import tracks
from .account_window import AccountWindow
from .brand import tr
from .labels import plain

VOICE = 2


class VoiceDialog(AccountWindow):
    TITLE = "AI voice-over"
    CLOSED_TITLE = "AI voice-over isn't open yet"
    CLOSED = ("AFINA will be able to read your narration aloud. It needs an AFINA account, and "
              "accounts aren't open yet. You can record or import your own voice now.")

    def __init__(self, script: str, language: str = "en", parent=None, settings=None,
                 transport=None):
        super().__init__(parent, settings, transport)
        self.script = script.strip()
        self.language = language
        self.path = ""  # the finished sound file
        self.resize(480, 380)
        self.open_window(self._voice_page)

    def _voice_page(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(plain(tr("This text goes to AFINA, which reads it aloud:"), bold=True))
        self.text = QPlainTextEdit(self.script)
        self.text.setReadOnly(True)
        self.text.setAccessibleName(tr("Text to read aloud"))
        column.addWidget(self.text, 1)
        self.advice = plain(tr(tracks.HUMAN_VOICE_ADVICE))
        self.advice.setVisible(self.language in ("sn", "nd"))
        column.addWidget(self.advice)
        row = QHBoxLayout()
        self.make_button = self._button(tr("Make the voice-over"), self.make)
        self.listen_button = self._button(tr("Listen"), self._listen)
        self.use_button = self._button(tr("Use this voice"), self.accept)
        self.listen_button.setEnabled(False)
        self.use_button.setEnabled(False)
        row.addWidget(self.make_button)
        row.addStretch(1)
        row.addWidget(self.listen_button)
        row.addWidget(self.use_button)
        column.addLayout(row)
        return page

    def home(self) -> None:
        self._go(VOICE)
        self.make_button.setEnabled(bool(self.script))
        if not self.script:
            self.status.setText(tr("Write what the narrator says first, in the Sound tab."))

    def make(self) -> None:
        self._call(api.voice_over(self.script, self.language), self._made,
                   busy=tr("Making the voice-over…"))

    def _made(self, reply: dict) -> None:
        suffixes = {mime: suffix for suffix, mime in tracks.MIMES.items()}
        try:
            suffix = suffixes[reply["mime"]]
            data = base64.b64decode(str(reply["audio"]), validate=True)
            if not data:
                raise ValueError("empty")
        except (KeyError, TypeError, ValueError, binascii.Error):
            self._failed(api.ApiError(api.UNEXPECTED))
            return
        try:
            path = tracks.new_file(suffix)
            path.write_bytes(data)
        except OSError as exc:
            self.status.setText(tr("Couldn't save the voice-over. {}").format(exc))
            return
        self.path = str(path)
        self.listen_button.setEnabled(True)
        self.use_button.setEnabled(True)
        self.status.setText(tr("It's ready. Listen to all of it before you use it."))

    def _listen(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.path))
