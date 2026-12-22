# SPDX-License-Identifier: GPL-2.0-or-later
"""A story's theme: the package plus the author's overrides, ready for the player.

A story stores theme {id, version, overrides}. Overrides may change the layout,
colours, corner radius, density, dark flag and some motion settings. They are
merged into the theme and the result is checked against the schema again, so
an override can never break the contract (reduced motion stays respected).
"""

from __future__ import annotations

import base64
import copy
import re

from .colour import contrast, ensure_contrast, mix
from .package import Theme, ThemeError, validator

OVERRIDABLE = {
    "layout": None,
    "tokens": {"colors", "radius_px", "density", "dark"},
    "motion": {"fly_to_ms", "route_draw", "transition"},
}

# The old Look choices (Dusk, Paper) became AFINA Classic with overrides.
LEGACY_LOOKS = {
    "afina": {},
    "dusk": {"tokens": {"dark": True, "colors": {
        "background": "#1D2329", "surface": "#262E35", "ink": "#F1F3F4",
        "muted": "#BCC5CC", "accent": "#7FD4F5"}}},
    "paper": {"tokens": {"colors": {
        "background": "#FFFFFF", "surface": "#FFFFFF", "ink": "#000000",
        "muted": "#333333", "accent": "#004F70"}}},
}

def from_setting(value: str) -> tuple:
    """(theme id, overrides) for a saved default, which may be an old Look name."""
    value = value or "afina-classic"
    if value in LEGACY_LOOKS:
        return "afina-classic", copy.deepcopy(LEGACY_LOOKS[value])
    return value, {}


FONT_FALLBACKS = {
    "Jost": '"Jost", Futura, "Century Gothic", system-ui, sans-serif',
    "Georgia": 'Georgia, "Times New Roman", serif',
    "Times New Roman": '"Times New Roman", Times, serif',
}


def clean_overrides(overrides: dict | None) -> dict:
    """Only the keys an author may override. Anything else is dropped."""
    out = {}
    for key, allowed in OVERRIDABLE.items():
        value = (overrides or {}).get(key)
        if value is None:
            continue
        if allowed is None:
            out[key] = value
        elif isinstance(value, dict):
            kept = {k: v for k, v in value.items() if k in allowed}
            if kept:
                out[key] = kept
    return out


def resolve(theme: Theme, overrides: dict | None = None) -> dict:
    """theme.json with overrides merged in. Raises ThemeError if the result is invalid."""
    data = copy.deepcopy(theme.data)
    for key, value in clean_overrides(overrides).items():
        if isinstance(value, dict):
            for sub, item in value.items():
                if sub == "colors":
                    data[key]["colors"].update(item)
                else:
                    data[key][sub] = item
        else:
            data[key] = value
    errors = validator().errors(data)
    if errors:
        raise ThemeError("These theme changes can't be used: " + "; ".join(errors[:3]))
    return data


def safe_family(family: str) -> str:
    """A font family name with only letters, digits, spaces and hyphens.

    Family names come from theme files and end up inside the page's CSS.
    """
    return re.sub(r"[^A-Za-z0-9 \-]", "", family).strip()[:60] or "system-ui"


def font_stack(family: str) -> str:
    family = safe_family(family)
    return FONT_FALLBACKS.get(family, f'"{family}", system-ui, sans-serif')


def _font_faces(theme: Theme, data: dict) -> str:
    """@font-face rules for bundled fonts other than Jost, which the player already carries."""
    faces, seen = [], set()
    for font in data["tokens"]["fonts"].values():
        name = font.get("file")
        if not name or font["family"] == "Jost" or name in seen:
            continue
        seen.add(name)
        path = theme.path(name)
        kind = {".woff2": "woff2", ".otf": "opentype"}.get(path.suffix.lower(), "truetype")
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        faces.append(
            f'@font-face{{font-family:"{safe_family(font["family"])}";font-display:swap;'
            f'src:url(data:font/{kind};base64,{encoded}) format("{kind}")}}'
        )
    return "".join(faces)


def readable(colour: str, *backgrounds) -> str:
    """The colour, adjusted until text in it reads on every given background (4.5:1)."""
    for _ in range(3):  # fixing one background can't undo another, but check again
        for background in backgrounds:
            if background:
                colour = ensure_contrast(colour, background)
    return colour


def button_colours(accent: str, ink: str) -> tuple:
    """(background, text) for buttons: the accent, with white or ink text, at 4.5:1."""
    white = "#FFFFFF"
    text = white if contrast(white, accent) >= contrast(ink, accent) else ink
    background = accent
    if contrast(text, background) < 4.5:
        background = ensure_contrast(background, text)
    return background.upper(), text.upper()


def css(theme: Theme, data: dict) -> str:
    """CSS custom properties for the player, plus a rule per mood variant."""
    c = data["tokens"]["colors"]
    fonts = data["tokens"]["fonts"]
    link = readable(c["accent"], c["background"], c["surface"])
    tokens = {
        "--ng-bg": c["background"],
        "--ng-alt": c["surface"],
        "--ng-ink": c["ink"],
        "--ng-muted": c["muted"],
        "--ng-link": link,
        "--ng-line": mix(c["ink"], c["background"], 0.82),
        "--ng-sky": c["accent"],
        "--ng-leaf": c.get("positive", c.get("accent_2", c["accent"])),
        "--ng-gold": c.get("warning", c.get("accent_2", c["accent"])),
        "--ng-font": font_stack(fonts["body"]["family"]),
        "--ng-heading-font": font_stack(fonts["heading"]["family"]),
        "--ng-radius": f'{data["tokens"].get("radius_px", 8)}px',
        # Compact themes set lines and cards closer together.
        "--ng-leading": "1.45" if data["tokens"].get("density") == "compact" else "1.6",
        "--ng-pad": "12px 14px" if data["tokens"].get("density") == "compact" else "16px 18px",
        "--ng-mood-accent": link,
        "--ng-mood-tint": "transparent",
        "--ng-button-bg": button_colours(c["accent"], c["ink"])[0],
        "--ng-button-ink": button_colours(c["accent"], c["ink"])[1],
        # The Danaus mark's ink: charcoal, or white (the reversed mark) on dark themes.
        "--ng-mark-ink": "#FFFFFF" if data["tokens"].get("dark") else "#343231",
    }
    root = ";".join(f"{k}:{v}" for k, v in tokens.items())
    scheme = "dark" if data["tokens"].get("dark") else "light"
    rules = [_font_faces(theme, data), f":root{{{root};color-scheme:{scheme}}}"]
    for name, variant in sorted(data.get("moods", {}).items()):
        tint = variant.get("tint")
        # Mood labels sit on the tint, and mood colour also meets the page background.
        accent = readable(variant.get("accent", c["accent"]), c["background"], c["surface"],
                          tint)
        tint = tint or "transparent"
        rules.append(
            f'[data-ng-mood="{name}"]{{--ng-mood-accent:{accent};--ng-mood-tint:{tint}}}')
    return "".join(rules)


def for_story(theme: Theme, data: dict, overrides: dict | None) -> dict:
    """The theme part of a published story: what the player needs, no styles or files."""
    return {
        "id": theme.id,
        "version": theme.version,
        "overrides": clean_overrides(overrides),
        "name": data["name"],
        "layout": data["layout"],
        "dark": bool(data["tokens"].get("dark", False)),
        "moods": sorted(data.get("moods", {})),
        "motion": {
            "flyToMs": data["motion"].get("fly_to_ms", 1800),
            "transition": data["motion"].get("transition", "fade"),
            "routeDraw": bool(data["motion"].get("route_draw", False)),
        },
        "captionsRequired": bool(data.get("sound", {}).get("captions_required", False)),
        "comments": bool(data.get("x-comments", {}).get("enabled", False)),
    }
