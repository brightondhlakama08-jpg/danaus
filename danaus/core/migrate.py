# SPDX-License-Identifier: GPL-2.0-or-later
"""Upgrade stories saved by older versions, one schema step at a time.

These work on plain dicts so they never depend on the current model.
"""

from __future__ import annotations


def _v1_to_v2(data: dict) -> dict:
    # Statutory disclosure stays factual: see the emotion_mode note in model.py.
    data.setdefault("emotion_mode", "facts" if data.get("template") == "esia" else "full")
    return data


def _v2_to_v3(data: dict) -> dict:
    # The three Looks became theme packages. Dusk and Paper live on as AFINA
    # Classic with overrides, so a story keeps its colours.
    from ..themes.resolve import LEGACY_LOOKS

    look = data.pop("theme", "afina") or "afina"
    if look in LEGACY_LOOKS:
        data.setdefault("theme_id", "afina-classic")
        data.setdefault("theme_overrides", dict(LEGACY_LOOKS[look]))
    else:
        data.setdefault("theme_id", look)
    data.setdefault("theme_overrides", {})
    data.setdefault("theme_version", "")
    return data


STEPS = {1: _v1_to_v2, 2: _v2_to_v3}


def migrate(data: dict, target: int) -> dict:
    """Return data upgraded to the target schema version."""
    version = int(data.get("schema_version", 1))
    if version > target:
        raise ValueError(f"This story was saved by a newer version (format {version}).")
    while version < target:
        data = STEPS[version](data)
        version += 1
    data["schema_version"] = target
    return data
