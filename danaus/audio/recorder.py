# SPDX-License-Identifier: GPL-2.0-or-later
"""Record narration inside QGIS when Qt Multimedia is available.

Many QGIS builds don't include it, so nothing here is imported at startup, and
the Sound tab offers Import instead when available() is False.
"""

from __future__ import annotations


def _modules():
    try:
        from qgis.PyQt import QtMultimedia
    except ImportError:
        return None
    return QtMultimedia


def available() -> bool:
    """True when this QGIS can record, and a microphone is present."""
    media = _modules()
    if media is None:
        return False
    if hasattr(media, "QMediaCaptureSession"):  # Qt6
        return bool(media.QMediaDevices.audioInputs())
    return hasattr(media, "QAudioRecorder")  # Qt5


class Recorder:
    """Start and stop a recording to a file."""

    def __init__(self, path: str):
        from qgis.PyQt.QtCore import QUrl

        self.media = _modules()
        if self.media is None:
            raise RuntimeError("Recording isn't available in this QGIS.")
        url = QUrl.fromLocalFile(path)
        if hasattr(self.media, "QMediaCaptureSession"):
            self.session = self.media.QMediaCaptureSession()
            self.input = self.media.QAudioInput()
            self.recorder = self.media.QMediaRecorder()
            self.session.setAudioInput(self.input)
            self.session.setRecorder(self.recorder)
        else:
            self.recorder = self.media.QAudioRecorder()
        self.recorder.setOutputLocation(url)

    def start(self) -> None:
        self.recorder.record()

    def stop(self) -> None:
        self.recorder.stop()
