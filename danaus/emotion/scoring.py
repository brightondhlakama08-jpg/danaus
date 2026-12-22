# SPDX-License-Identifier: GPL-2.0-or-later
"""Turn measured driver values into a mood for each chapter.

Pure Python, so the rules can be tested exactly. A mood reads the numbers and
never writes them: DriverResult.value is the raw measurement, always.

Rules:
- A chapter with no usable driver has no mood. Moods are never guessed.
- A driver with a fixed range is scored against that range. Without one it is
  compared across this story, and it needs at least two different values.
- A locked mood keeps its name, and its numbers still update.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.model import EMOTION_FACTS, Driver, DriverResult, Mood, Story

MOODS_PATH = Path(__file__).resolve().parent / "moods.json"
BASIS_STORY = "story"
BASIS_RANGE = "range"


def load_moods(path: Path = MOODS_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _normalise(value: float, low: float, high: float) -> float:
    return max(0.0, min(1.0, (value - low) / (high - low)))


def driver_scores(driver: Driver, values: dict) -> dict:
    """Score one driver for each chapter: {chapter_id: (score, basis)}."""
    known = {cid: v for cid, v in values.items() if v is not None}
    if not known:
        return {}
    if driver.range_min is not None and driver.range_max is not None:
        if driver.range_max <= driver.range_min:
            return {}
        return {
            cid: (_normalise(v, driver.range_min, driver.range_max), BASIS_RANGE)
            for cid, v in known.items()
        }
    low, high = min(known.values()), max(known.values())
    if high <= low:  # one chapter, or all the same: nothing to compare
        return {}
    return {cid: (_normalise(v, low, high), BASIS_STORY) for cid, v in known.items()}


def combine(results: list) -> tuple:
    """Weighted valence and arousal from a chapter's scored drivers."""
    scored = [r for r in results if r.score is not None and r.weight > 0]
    total = sum(r.weight for r in scored)
    if not total:
        return None, None
    valence = arousal = 0.0
    for r in scored:
        sign = 1 if r.effect == "hopeful" else -1
        valence += r.weight * sign * (2 * r.score - 1)
        arousal += r.weight * r.score
    return round(valence / total, 3), round(arousal / total, 3)


def nearest_mood(valence: float, arousal: float, moods: dict) -> str:
    def distance(item):
        anchor = item[1]
        return math.hypot(valence - anchor["valence"], arousal - anchor["arousal"])

    return min(moods.items(), key=distance)[0]


def score_story(story: Story, measured: dict, moods: dict | None = None) -> None:
    """Update every chapter's mood from measurements.

    measured is {driver_id: {chapter_id: (value, unit, source)}}.
    """
    moods = moods or load_moods()["moods"]
    per_driver = {}
    for driver in story.drivers:
        values = {
            cid: entry[0] for cid, entry in measured.get(driver.id, {}).items()
        }
        per_driver[driver.id] = driver_scores(driver, values)

    for chapter in story.chapters:
        results = []
        for driver in story.drivers:
            entry = measured.get(driver.id, {}).get(chapter.id)
            if entry is None or entry[0] is None:
                continue
            value, unit, source = entry
            score, basis = per_driver[driver.id].get(chapter.id, (None, ""))
            results.append(
                DriverResult(
                    driver_id=driver.id,
                    label=driver.label,
                    value=value,
                    unit=unit or driver.unit,
                    source=source,
                    effect=driver.effect,
                    weight=driver.weight,
                    score=None if score is None else round(score, 3),
                    basis=basis,
                )
            )
        valence, arousal = combine(results)
        old = chapter.mood
        if old.locked:
            chapter.mood = Mood(old.name, valence, arousal, results, locked=True)
            continue
        name = nearest_mood(valence, arousal, moods) if valence is not None else ""
        chapter.mood = Mood(name, valence, arousal, results)


def style_for(chapter, story: Story, data: dict | None = None) -> dict:
    """The tone, camera, type and grade for a chapter. Neutral in facts mode."""
    data = data or load_moods()
    if story.emotion_mode == EMOTION_FACTS or not chapter.mood.name:
        return data["neutral"]
    return data["moods"].get(chapter.mood.name, data["neutral"])


def facts_lines(chapter) -> list:
    """Plain lines for the chapter's facts box. These are raw source values."""
    lines = []
    for r in chapter.mood.drivers:
        value = f"{r.value:g}" if isinstance(r.value, (int, float)) else str(r.value)
        unit = f" {r.unit}" if r.unit else ""
        source = f" (source: {r.source})" if r.source else ""
        lines.append(f"{r.label}: {value}{unit}{source}")
    return lines
