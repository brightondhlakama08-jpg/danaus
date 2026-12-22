# SPDX-License-Identifier: GPL-2.0-or-later
"""Convert the authoring story to Danaus Story Format v1.

This is the privacy boundary. Everything published passes through here, and
fields are copied by name, so private notes, pending AI drafts, QGIS layer ids
and file paths cannot leak. Text is sanitised again on the way out.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsProject,
    QgsRectangle,
)

from ..constants import STORY_FORMAT_ID
from ..emotion import scoring
from ..flow import journeys
from ..themes import resolve
from ..themes.library import ThemeLibrary
from ..themes.package import ENGINE_TO_THEME_MOOD
from .model import EMOTION_FACTS, Chapter, Image, Story
from .sanitize import clean_html

WORDS_PER_MINUTE = 200
NORMAL_FLIGHT_MS = 1800  # a theme with this flight time leaves each mood's own pace alone
VIEW_WIDTH = 1024  # the screen width that zoom is worked out for; the player fits bounds


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return slug[:60] or "story"


def reading_seconds(text: str) -> int:
    words = len(re.sub(r"<[^>]+>", " ", text or "").split())
    return round(words * 60 / WORDS_PER_MINUTE)


def bounds_4326(view, project) -> list:
    source = QgsCoordinateReferenceSystem(view.crs)
    target = QgsCoordinateReferenceSystem("EPSG:4326")
    rect = QgsRectangle(view.xmin, view.ymin, view.xmax, view.ymax)
    if source != target:
        rect = QgsCoordinateTransform(source, target, project).transformBoundingBox(rect)
    return [rect.xMinimum(), rect.yMinimum(), rect.xMaximum(), rect.yMaximum()]


def camera_for(chapter: Chapter, style: dict, project, pace: float = 1.0) -> dict:
    """QGIS view to a MapLibre camera. QGIS rotates clockwise; bearing is the reverse.

    The mood sets how long a flight takes, and the theme's pace makes all of them
    shorter or longer.
    """
    bounds = bounds_4326(chapter.view, project)
    west, south, east, north = bounds
    span = max(east - west, 1e-6)
    zoom = math.log2(360 * VIEW_WIDTH / (512 * span))
    camera = style["camera"]
    return {
        "center": [round((west + east) / 2, 6), round((south + north) / 2, 6)],
        "zoom": round(zoom + camera["zoom_offset"], 3),
        "bearing": round(-chapter.view.rotation, 2),
        "pitch": camera["pitch"],
        "durationMs": round(camera["duration_ms"] * pace),
        "easing": camera["easing"],
        "bounds": [round(v, 6) for v in bounds],
    }


def _image(image: Image, assets) -> dict | None:
    if not image.path:
        return None
    out = {"asset": assets.add_file(image.path), "alt": image.alt}
    if image.caption:
        out["caption"] = image.caption
    if image.credit:
        out["credit"] = image.credit
    return out


def _mood(chapter: Chapter, style: dict, facts_mode: bool) -> dict:
    mood = chapter.mood
    return {
        "name": "" if facts_mode else mood.name,
        "valence": None if facts_mode else mood.valence,
        "arousal": None if facts_mode else mood.arousal,
        "grade": style["grade"],
        "typeWeight": style["type_weight"],
        # The theme's colour variant for this mood. None in facts mode.
        "variant": "" if facts_mode else ENGINE_TO_THEME_MOOD.get(mood.name, ""),
        # Facts mode keeps the numbers. Only the mood's tone and look go.
        "drivers": [
            {
                "label": r.label,
                "value": r.value,
                "unit": r.unit,
                "source": r.source,
                "basis": r.basis,
            }
            for r in mood.drivers
        ],
    }


def _chapter(chapter: Chapter, story: Story, moods: dict, assets, layer_ids: dict, project,
             pace: float = 1.0) -> dict:
    style = scoring.style_for(chapter, story, moods)
    body = clean_html(chapter.body_html)
    out = {
        "id": chapter.id,
        "title": chapter.title,
        "body": body,
        "placeName": chapter.place_name,
        "layout": chapter.layout,
        "camera": camera_for(chapter, style, project, pace),
        "layers": [layer_ids[i] for i in chapter.view.layers if i in layer_ids],
        "mood": _mood(chapter, style, story.emotion_mode == EMOTION_FACTS),
        "facts": list(chapter.facts),
        "commentForm": chapter.comments_enabled,
        "readingSeconds": reading_seconds(body),
    }
    if chapter.time.mode == "date" and journeys.seconds(chapter.time.start) is not None:
        out["time"] = journeys.iso(journeys.seconds(chapter.time.start))
        out["timeHasClock"] = ":" in chapter.time.start
    if chapter.travelled_km is not None:
        out["travelledKm"] = chapter.travelled_km
    image = _image(chapter.image, assets)
    if image:
        out["image"] = image
    return out


def story_theme(story: Story, library: ThemeLibrary | None = None) -> tuple:
    """(theme package, resolved theme.json, overrides used) for a story.

    A missing theme falls back to AFINA Classic; overrides that would break the
    theme contract are dropped rather than stopping the export.
    """
    from ..themes.package import ThemeError

    theme = (library or ThemeLibrary()).get(story.theme_id, story.theme_version)
    overrides = story.theme_overrides if theme.id == story.theme_id else {}
    try:
        return theme, resolve.resolve(theme, overrides), overrides
    except ThemeError:
        return theme, resolve.resolve(theme, {}), {}


def theme_doc(story: Story) -> dict:
    theme, data, overrides = story_theme(story)
    return resolve.for_story(theme, data, overrides)


def to_v1(story: Story, assets, layer_ids: dict | None = None, project=None, now=None) -> dict:
    """Build the published document. assets collects files; see export.assets."""
    project = project or QgsProject.instance()
    layer_ids = layer_ids or {}
    now = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    moods = scoring.load_moods()
    facts_mode = story.emotion_mode == EMOTION_FACTS
    theme = theme_doc(story)
    pace = theme["motion"]["flyToMs"] / NORMAL_FLIGHT_MS
    chapters = [
        _chapter(c, story, moods, assets, layer_ids, project, pace)
        for c in story.chapters
        if c.view.is_set
    ]
    authors = [a.strip() for a in re.split(r"[,;]", story.intro.author) if a.strip()]
    doc = {
        "format": STORY_FORMAT_ID,
        "story": {
            "id": story.id,
            "slug": story.slug or slugify(story.intro.title),
            "title": story.intro.title,
            "subtitle": story.intro.subtitle,
            "language": story.language,
            "authors": authors,
            "licence": story.licence,
            "credits": story.closing.credits,
            "sources": list(story.sources),
            "created": story.created or now,
            "updated": now,
            "badge": story.show_footer,
        },
        "theme": theme,
        "emotion": {
            "mode": story.emotion_mode,
            "arc": [
                {
                    "chapter": c["id"],
                    "mood": c["mood"]["name"],
                    "valence": c["mood"]["valence"],
                    "arousal": c["mood"]["arousal"],
                }
                for c in chapters
            ]
            if not facts_mode
            else [],
        },
        "intro": {"date": story.intro.date},
        "chapters": chapters,
        "layers": [],
        "assets": [],
    }
    cover = _image(story.intro.cover, assets)
    if cover:
        doc["intro"]["cover"] = cover
    if story.closing.enabled:
        doc["closing"] = {
            "title": story.closing.title,
            "credits": story.closing.credits,
            "sources": story.closing.data_sources,
            "contact": story.closing.contact,
        }
    return doc
