# SPDX-License-Identifier: GPL-2.0-or-later
"""The emotional arc across chapters, drawn with QPainter.

One axis only: the line is valence, from unpleasant to pleasant, and the width of
the band around it is arousal. Chapters with no mood leave a gap rather than a
guess. The same numbers are in the table in Why this mood?.
"""

from __future__ import annotations

from qgis.PyQt.QtCore import QPointF, QRectF, Qt
from qgis.PyQt.QtGui import QColor, QPainter, QPainterPath, QPen
from qgis.PyQt.QtWidgets import QWidget

from . import brand
from .brand import tr

MAX_BAND = 0.35  # the band's half-width, on the valence scale, at full arousal
LEFT, RIGHT, TOP, BOTTOM = 10, 10, 8, 20


class ArcWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.points = []  # (valence, arousal) or None, per chapter
        self.setMinimumHeight(84)
        self.setMaximumHeight(96)
        self.setAccessibleName(tr("Emotional arc"))

    def set_story(self, story) -> None:
        self.points = [
            (c.mood.valence, c.mood.arousal) if c.mood.valence is not None else None
            for c in story.chapters
        ]
        scored = [(i, c) for i, c in enumerate(story.chapters, 1) if c.mood.name]
        summary = "; ".join(f"chapter {i}: {c.mood.name}" for i, c in scored)
        self.setAccessibleDescription(summary or tr("No moods yet."))
        self.setVisible(any(p is not None for p in self.points))
        self.update()

    def _x(self, index: int) -> float:
        width = self.width() - LEFT - RIGHT
        return LEFT + width * index / max(1, len(self.points) - 1)

    def _y(self, valence: float) -> float:
        height = self.height() - TOP - BOTTOM
        clamped = max(-1.35, min(1.35, valence))
        return TOP + height * (1.35 - clamped) / 2.7

    def _runs(self) -> list:
        """Unbroken stretches of scored chapters."""
        runs, current = [], []
        for i, point in enumerate(self.points):
            if point is None:
                if current:
                    runs.append(current)
                current = []
            else:
                current.append((i, *point))
        if current:
            runs.append(current)
        return runs

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = QColor(brand.ink())

        # Neutral line: recessive, so the data stands out.
        grid = QColor(brand.muted())
        grid.setAlpha(110)
        painter.setPen(QPen(grid, 1, Qt.PenStyle.DashLine))
        zero = self._y(0)
        painter.drawLine(QPointF(LEFT, zero), QPointF(self.width() - RIGHT, zero))

        band = QColor(brand.SKY)
        band.setAlpha(90)
        for run in self._runs():
            if len(run) > 1:
                path = QPainterPath()
                upper = [(self._x(i), self._y(v + a * MAX_BAND)) for i, v, a in run]
                lower = [(self._x(i), self._y(v - a * MAX_BAND)) for i, v, a in run]
                path.moveTo(*upper[0])
                for point in upper[1:] + lower[::-1]:
                    path.lineTo(*point)
                path.closeSubpath()
                painter.fillPath(path, band)
                painter.setPen(QPen(ink, 2))
                for a, b in zip(run, run[1:]):
                    painter.drawLine(
                        QPointF(self._x(a[0]), self._y(a[1])),
                        QPointF(self._x(b[0]), self._y(b[1])),
                    )
            painter.setPen(QPen(QColor(brand.SURFACE), 2))
            painter.setBrush(ink)
            for i, valence, _ in run:
                painter.drawEllipse(QPointF(self._x(i), self._y(valence)), 4.5, 4.5)

        painter.setPen(QColor(brand.muted()))
        font = painter.font()
        font.setPointSizeF(8)
        painter.setFont(font)
        rect = QRectF(LEFT, self.height() - BOTTOM + 3, self.width() - LEFT - RIGHT, BOTTOM - 3)
        painter.drawText(rect, Qt.AlignmentFlag.AlignLeft, tr("Line: mood. Band: intensity."))
        painter.drawText(rect, Qt.AlignmentFlag.AlignRight, tr("Start to end"))
        painter.end()
