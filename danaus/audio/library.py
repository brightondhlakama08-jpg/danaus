# SPDX-License-Identifier: GPL-2.0-or-later
"""The bundled CC0 sound library, read from its manifest."""

from __future__ import annotations

import json
from pathlib import Path

LIBRARY = Path(__file__).resolve().parent / "library"
PREFIX = "library:"


def sounds() -> list:
    """Sounds that actually exist on disk, so a suggestion can always be played."""
    manifest = LIBRARY / "manifest.json"
    if not manifest.exists():
        return []
    data = json.loads(manifest.read_text(encoding="utf-8"))
    return [s for s in data["sounds"] if (LIBRARY / s["file"]).exists()]


def by_id(sound_id: str) -> dict | None:
    return next((s for s in sounds() if s["id"] == sound_id), None)


def path_of(sound: dict) -> str:
    return str(LIBRARY / sound["file"])


def resolve(track) -> str:
    """The real file for a track, whether imported or from the library."""
    if track.path.startswith(PREFIX):
        sound = by_id(track.path[len(PREFIX):])
        return path_of(sound) if sound else ""
    return track.path
