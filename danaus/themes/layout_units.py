# SPDX-License-Identifier: GPL-2.0-or-later
"""Millimetres for print layouts. QGIS 4 moved the constant."""

from __future__ import annotations


def mm():
    from qgis.core import Qgis, QgsUnitTypes

    unit = getattr(Qgis, "LayoutUnit", None)
    return unit.Millimeters if unit is not None else QgsUnitTypes.LayoutMillimeters
