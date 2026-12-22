# SPDX-License-Identifier: GPL-2.0-or-later
"""Start background tasks safely."""

from __future__ import annotations

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QTimer


def start(task) -> None:
    """Hand a task to QGIS on the next turn of the event loop.

    A task added while another is still finishing can stay queued for good: QGIS sometimes misses
    it when it looks for work. One step here often starts the next, so every task starts this way.
    """

    def add():
        if task.isCanceled():
            task.finished(False)  # cancelled before it began: say so, as QGIS would
        else:
            QgsApplication.taskManager().addTask(task)

    QTimer.singleShot(0, add)
