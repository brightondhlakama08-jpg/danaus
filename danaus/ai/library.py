# SPDX-License-Identifier: GPL-2.0-or-later
"""Read the prompt library. The dock's chips and the website share one file."""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
# In the packaged plugin the file sits beside this one; in the repository, at the root.
CANDIDATES = (HERE / "library.json", HERE.parent.parent / "prompts" / "library.json")
FACTS_CHIPS = ("esia_plain_language", "community_meeting_speech", "school_lesson")


def load() -> dict:
    for path in CANDIDATES:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    return {"version": 0, "families": {}, "prompts": []}


def by_id(library: dict, prompt_id: str) -> dict | None:
    return next((p for p in library["prompts"] if p["id"] == prompt_id), None)


def chips(library: dict, facts_mode: bool = False) -> list:
    """Prompts shown as chips.

    Facts mode is for statutory disclosure, so moods and imagined characters give way
    to plain professional formats.
    """
    if facts_mode:
        return [p for p in library["prompts"] if p["id"] in FACTS_CHIPS]
    return [p for p in library["prompts"] if p.get("chip")]


def instruction(prompt: dict) -> str:
    """The text added to the assistant's request."""
    return f"{prompt['instruction']} {prompt['safety']}"
