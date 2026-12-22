# SPDX-License-Identifier: GPL-2.0-or-later
"""Measure drivers in the background, so QGIS stays responsive."""

from __future__ import annotations

from qgis.core import QgsFeedback, QgsTask
from qgis.PyQt.QtCore import pyqtSignal

from ..core import log
from . import metrics


class EmotionTask(QgsTask):
    measured = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, prepared):
        super().__init__("Working out each chapter's mood", QgsTask.Flag.CanCancel)
        self.prepared = prepared
        self.feedback = QgsFeedback()
        self.feedback.progressChanged.connect(self.setProgress)
        self.result_data = {}
        self.error = ""

    def run(self):
        try:
            self.result_data = metrics.measure(self.prepared, self.feedback)
            return not self.feedback.isCanceled()
        except Exception as exc:  # noqa: BLE001 (a task must never crash QGIS)
            log.error(f"Mood measurement failed: {exc!r}")
            self.error = str(exc)
            return False

    def cancel(self):
        self.feedback.cancel()
        super().cancel()

    def finished(self, ok):
        if ok:
            self.measured.emit(self.result_data)
        else:
            self.failed.emit(self.error)
