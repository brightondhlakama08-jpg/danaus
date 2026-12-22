# SPDX-License-Identifier: GPL-2.0-or-later
"""Logging to the QGIS message log with secrets masked.

Danaus never logs API keys, tokens or full prompts. Debug messages are only
written when the debug toggle in settings is on, and every message passes
through mask() first.
"""

from __future__ import annotations

import re

from qgis.core import Qgis, QgsMessageLog

from ..constants import PRODUCT_NAME

TAG = PRODUCT_NAME

_KEY_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{4,}"),
    re.compile(r"(?i)(x-api-key|authorization|token|api[_-]?key)(\"?\s*[:=]\s*\"?)([^\s\",}]+)"),
]
_known_secrets: set = set()


def register_secret(value: str) -> None:
    """Remember a secret so it is masked wherever it appears."""
    if value and len(value) >= 6:
        _known_secrets.add(value)


def forget_secret(value: str) -> None:
    _known_secrets.discard(value)


def mask(text: str) -> str:
    text = str(text)
    for secret in sorted(_known_secrets, key=len, reverse=True):
        text = text.replace(secret, "•••")
    text = _KEY_PATTERNS[0].sub("sk-ant-•••", text)
    text = _KEY_PATTERNS[1].sub(lambda m: f"{m.group(1)}{m.group(2)}•••", text)
    return text


def _debug_enabled() -> bool:
    from .settings import Settings

    return Settings().debug


def info(message: str) -> None:
    QgsMessageLog.logMessage(mask(message), TAG, Qgis.MessageLevel.Info)


def warning(message: str) -> None:
    QgsMessageLog.logMessage(mask(message), TAG, Qgis.MessageLevel.Warning)


def error(message: str) -> None:
    QgsMessageLog.logMessage(mask(message), TAG, Qgis.MessageLevel.Critical)


def debug(message: str) -> None:
    if _debug_enabled():
        QgsMessageLog.logMessage("[debug] " + mask(message), TAG, Qgis.MessageLevel.Info)
