# Danaus - a story map plugin for QGIS
# Copyright (C) 2026 AFINA Environmental and Marketing Consultants
# SPDX-License-Identifier: GPL-2.0-or-later


def classFactory(iface):  # noqa: N802 (QGIS plugin entry point name)
    from .plugin import DanausPlugin

    return DanausPlugin(iface)
