# SPDX-License-Identifier: GPL-2.0-or-later
"""The six story layouts, and which one suits this project's data."""

from __future__ import annotations

import re
from dataclasses import dataclass

from qgis.core import QgsVectorLayer

from .. import roles
from ..core.model import LAYOUT_SWIPE
from . import journeys

SIDEBAR, CINEMATIC, REPORT = "sidebar", "cinematic", "report"
SWIPE, TIMELINE, FIELDTOUR = "swipe", "timeline", "fieldtour"
LAYOUTS = (SIDEBAR, CINEMATIC, REPORT, SWIPE, TIMELINE, FIELDTOUR)
NAMES = {
    SIDEBAR: "Sidebar", CINEMATIC: "Cinematic", REPORT: "Report",
    SWIPE: "Before and after", TIMELINE: "Timeline", FIELDTOUR: "Field tour",
}
ABOUT = {
    SIDEBAR: "Text on the left, map on the right.",
    CINEMATIC: "The map fills the screen, with the mood line across the top.",
    REPORT: "Numbered chapters down the side, with the facts already open.",
    SWIPE: "A wide map with one slider to compare two times.",
    TIMELINE: "A time bar moves a marker along the route.",
    FIELDTOUR: "A trip told stop by stop, with the day, time and distance.",
}
YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
IMPACT_WORDS = ("impact", "impacts", "affected", "footprint")


@dataclass
class Suggestion:
    layout: str
    reason: str
    ready: bool = True  # False: the author must do something first, which reason says


def dated(story) -> list:
    return [c for c in story.chapters if c.time.mode == "date" and c.time.start]


def _year_pairs(names) -> bool:
    """True if two names are the same apart from the year, such as Forest 2014 and 2024."""
    seen = {}
    for name in names:
        years = YEAR.findall(name)
        if len(years) == 1:
            seen.setdefault(YEAR.sub("", name).strip(" -_").lower(), set()).add(years[0])
    return any(len(years) > 1 for years in seen.values())


def suggest(project, story) -> Suggestion | None:
    """The layout that suits the data best, or None when nothing stands out."""
    layers = list(project.mapLayers().values())
    routes = [lyr for lyr in layers if journeys.is_journey(lyr)]
    when = dated(story)
    if routes and len(when) > 1:
        return Suggestion(FIELDTOUR, "Your chapters are stops on a journey.")
    if routes:
        return Suggestion(TIMELINE, "Your project has a route with times.")
    swipes = [c for c in story.chapters if c.layout == LAYOUT_SWIPE]
    if swipes and len(swipes) * 2 >= len(story.chapters):
        return Suggestion(SWIPE, "Most of your chapters compare before and after.")
    if _year_pairs([lyr.name() for lyr in layers]) or _year_pairs(
            project.mapThemeCollection().mapThemes()):
        return Suggestion(
            SWIPE, "Your data covers two years. Set a chapter's layout to compare two map "
            "themes first.", ready=bool(swipes))
    if len(when) > 1:
        return Suggestion(TIMELINE, "Your chapters have dates.")
    if any(roles.role_of(lyr) == roles.ZONE and roles._has(lyr.name(), IMPACT_WORDS)
           for lyr in layers):
        return Suggestion(REPORT, "Your project maps impact zones.")
    for layer in layers:
        if (isinstance(layer, QgsVectorLayer) and roles.role_of(layer) == roles.POINTS
                and journeys.time_fields(layer)):
            return Suggestion(
                TIMELINE, f"{layer.name()} has times. Use Make a route from points in the "
                "More menu first.", ready=False)
    return None


def problem(layout: str, project, story) -> str:
    """Why this layout would look empty with this story, or an empty string."""
    has_route = any(journeys.is_journey(lyr) for lyr in project.mapLayers().values())
    if layout in (TIMELINE, FIELDTOUR) and not has_route and len(dated(story)) < 2:
        return ("This layout needs times. Make a route from points in the More menu, or give "
                "your chapters dates.")
    if layout == SWIPE and not any(c.layout == LAYOUT_SWIPE for c in story.chapters):
        return ("This layout needs a chapter that compares two map themes. Set that in the "
                "chapter's Map tab.")
    return ""
