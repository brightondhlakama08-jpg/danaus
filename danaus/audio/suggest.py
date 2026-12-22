# SPDX-License-Identifier: GPL-2.0-or-later
"""Suggest ambience from what a chapter shows.

Matches words from the chapter's layers, title and place against each sound's
tags. Only sounds in the library are offered, and facts mode suggests nothing,
because a statutory disclosure shouldn't be scored. Suggestions are never
applied without the user seeing them in the Sound tab.
"""

from __future__ import annotations

import re

from ..core.model import EMOTION_FACTS, AudioTrack
from . import library, tracks

NIGHT_WORDS = ("night", "dusk", "evening", "dark")


def _words(chapter, layer_names: list) -> set:
    text = " ".join([chapter.title, chapter.place_name, *layer_names]).lower()
    return set(re.findall(r"[a-z]+", text))


def suggest_ambience(chapter, story, layer_names: list, sounds=None) -> dict | None:
    """The best matching sound, or None. A night chapter prefers night sounds."""
    if story.emotion_mode == EMOTION_FACTS:
        return None
    sounds = library.sounds() if sounds is None else sounds
    words = _words(chapter, layer_names)
    if words & set(NIGHT_WORDS):
        night = next((s for s in sounds if s["id"] == "night_insects"), None)
        if night:
            return night
    scored = [(len(words & set(s["tags"])), s) for s in sounds]
    scored = [item for item in scored if item[0] > 0]
    return max(scored, key=lambda item: item[0])[1] if scored else None


def apply_suggestions(story, layer_names_for, sounds=None) -> int:
    """Add ambience to chapters that have none. Returns how many were added."""
    added = 0
    for chapter in story.chapters:
        if tracks.track(chapter, tracks.AMBIENCE) is not None:
            continue
        sound = suggest_ambience(chapter, story, layer_names_for(chapter), sounds)
        if sound:
            tracks.set_track(
                chapter,
                AudioTrack(
                    kind=tracks.AMBIENCE,
                    path=library.PREFIX + sound["id"],
                    source=sound["id"],
                    licence=sound["licence"],
                    volume=0.6,
                ),
            )
            added += 1
    return added
