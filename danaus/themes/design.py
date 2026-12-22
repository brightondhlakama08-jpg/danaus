# SPDX-License-Identifier: GPL-2.0-or-later
"""Change a theme's design: its colours, fonts and layout, and keep it readable.

The theme builder, the logo colours and Claude's suggestions all go through here, so
every one of them gets the same contrast and colour-blind fixes.
"""

from __future__ import annotations

import copy
import math

from .checks import fix_contrast
from .colour import (
    _linear,
    _oklab,
    contrast,
    distances,
    ensure_contrast,
    luminance,
    mix,
    safe_palette,
)

COLOUR_NAMES = {
    "background": "Page", "surface": "Panels", "ink": "Main text", "muted": "Quiet text",
    "accent": "Main colour", "accent_2": "Second colour",
}
MOOD_NAMES = {
    "calm": "Calm", "joy": "Joy", "hope": "Hope", "tense": "Tense", "sad": "Sad",
    "triumph": "Triumph", "unsettled": "Unsettled",
}
JOST = {"family": "Jost", "file": "fonts/Jost-Variable.ttf", "licence": "OFL"}
# Jost travels inside the theme. The others are on nearly every computer already.
FONTS = {"Jost": JOST, **{name: {"family": name, "licence": "system"} for name in (
    "Georgia", "Times New Roman", "Verdana", "Arial", "Trebuchet MS")}}


def chroma(colour: str) -> float:
    """How colourful a colour is. Greys are near zero."""
    _light, a, b = _oklab(_linear(colour))
    return math.hypot(a, b)


def is_dark(colour: str) -> bool:
    return luminance(colour) < 0.18


def match_map(data: dict) -> dict:
    """Restyle the map roles and the mood tints from the theme's main colours."""
    data = copy.deepcopy(data)
    colors = data["tokens"]["colors"]
    second = colors.get("accent_2", colors["accent"])
    # Maps are drawn on white, whatever the page is, so map lines must show on white.
    ink = ensure_contrast(colors["ink"], "#FFFFFF", 7.0)
    roles = data["map"]["roles"]
    roles["Boundary"]["web"]["stroke"] = ink
    roles["Zone"]["web"].update(fill=mix(second, "#FFFFFF", 0.35), stroke=second.upper())
    roles["Points"]["web"]["fill"] = ensure_contrast(colors["accent"], "#FFFFFF", 3.0)
    roles["Route"]["web"]["stroke"] = ensure_contrast(second, "#FFFFFF", 3.0)
    roles["Lines"]["web"]["stroke"] = mix(ink, "#FFFFFF", 0.55)
    for mood in data.get("moods", {}).values():
        mood["tint"] = mix(mood.get("accent", colors["accent"]), colors["background"], 0.86)
    return data


def make_readable(data: dict) -> dict:
    """Fix faint text and map colours that some readers would mix up."""
    data = fix_contrast(data)
    palette = data["map"].get("categorical_palette")
    if palette:
        data["map"]["categorical_palette"] = safe_palette(palette)
    data["tokens"]["dark"] = is_dark(data["tokens"]["colors"]["background"])
    return data


def apply(data: dict, design: dict) -> dict:
    """The theme with a whole new design, made readable. Keys that are absent stay as is."""
    data = copy.deepcopy(data)
    data["tokens"]["colors"].update(
        {k: v.upper() for k, v in design.get("colors", {}).items() if k in COLOUR_NAMES})
    if design.get("map_colours"):
        data["map"]["categorical_palette"] = [c.upper() for c in design["map_colours"]]
    for slot in ("heading", "body"):
        if design.get(f"{slot}_font") in FONTS:
            data["tokens"]["fonts"][slot] = dict(FONTS[design[f"{slot}_font"]])
    if design.get("layout"):
        data["layout"] = design["layout"]
    for key in ("name", "description"):
        if design.get(key):
            data[key] = design[key]
    return make_readable(match_map(data))


def changes(before: dict, after: dict) -> list:
    """(what, old, new) for each part of the design that differs, in reading order."""
    out = []
    for key, name in COLOUR_NAMES.items():
        old = before["tokens"]["colors"].get(key, "")
        new = after["tokens"]["colors"].get(key, "")
        if old.upper() != new.upper():
            out.append((name, old, new))
    for slot, name in (("heading", "Heading font"), ("body", "Text font")):
        old, new = (d["tokens"]["fonts"][slot]["family"] for d in (before, after))
        if old != new:
            out.append((name, old, new))
    old, new = (d["map"].get("categorical_palette", []) for d in (before, after))
    if old != new:
        out.append(("Map colours", " ".join(old), " ".join(new)))
    if before["layout"] != after["layout"]:
        from ..flow.layouts import NAMES

        out.append(("Layout", NAMES[before["layout"]], NAMES[after["layout"]]))
    return out


# Logos ------------------------------------------------------------------------------------

def logo_colours(image, most: int = 5) -> list:
    """The main colours in a logo, strongest first. Worked out here; the logo isn't sent."""
    from qgis.PyQt.QtCore import QSize, Qt
    from qgis.PyQt.QtGui import QImage

    small = image.convertToFormat(QImage.Format.Format_ARGB32).scaled(
        QSize(96, 96), Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.FastTransformation)
    counts = {}
    for y in range(small.height()):
        for x in range(small.width()):
            colour = small.pixelColor(x, y)
            if colour.alpha() > 200:
                key = (colour.red() >> 4, colour.green() >> 4, colour.blue() >> 4)
                r, g, b, n = counts.get(key, (0, 0, 0, 0))
                counts[key] = (r + colour.red(), g + colour.green(), b + colour.blue(), n + 1)
    total = sum(n for *_rgb, n in counts.values())
    kept = []
    for r, g, b, n in sorted(counts.values(), key=lambda c: -c[3]):
        if n < total * 0.01:
            break
        made = f"#{round(r / n):02X}{round(g / n):02X}{round(b / n):02X}"
        near = next((k for k in kept if distances(k[0], made)[0] < 12), None)
        if near is not None:
            near[1] += n
        elif len(kept) < 12:
            kept.append([made, n])
    # A big plain background matters less than a small bright mark.
    kept.sort(key=lambda k: -(k[1] / total) * (0.05 + chroma(k[0])))
    return [colour for colour, _n in kept[:most]]


def from_colours(found: list) -> dict:
    """A simple design from a logo's colours, without asking anyone."""
    bright = [c for c in found if chroma(c) >= 0.04]
    dark = [c for c in found if luminance(c) < 0.08]
    accent = bright[0] if bright else (dark or found or ["#0077A8"])[0]
    second = next((c for c in bright[1:] if distances(accent, c)[0] > 15),
                  mix(accent, "#FFFFFF", 0.35))
    ink = dark[0] if dark else mix(accent, "#000000", 0.75)
    if contrast(ink, "#FFFFFF") < 7:
        ink = mix(ink, "#000000", 0.6)
    # The first three mean good, fair and poor on a map, so a red logo must not take them.
    palette = ["#6E9A44", "#E3B23C", "#B7441D"]
    for colour in (accent, second, "#0090C8", "#7A5A9E"):
        if len(palette) < 5 and all(distances(colour, p)[0] > 15 for p in palette):
            palette.append(colour)
    return {
        "colors": {"background": "#FFFFFF", "surface": mix(accent, "#FFFFFF", 0.94),
                   "ink": ink, "muted": mix(ink, "#FFFFFF", 0.3), "accent": accent,
                   "accent_2": second},
        "map_colours": palette,
    }
