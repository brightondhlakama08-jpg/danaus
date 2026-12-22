# SPDX-License-Identifier: GPL-2.0-or-later
"""Colour arithmetic for themes: WCAG contrast, mixing, and fixing a colour that's too faint."""

from __future__ import annotations


def _rgb(hex_colour: str) -> tuple:
    value = hex_colour.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def to_hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c))):02X}" for c in rgb)


def luminance(hex_colour: str) -> float:
    """WCAG 2.1 relative luminance."""
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in _rgb(hex_colour))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio, 1 to 21."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(a: str, b: str, amount: float) -> str:
    """a blended toward b by amount (0 keeps a, 1 gives b)."""
    return to_hex(x + (y - x) * amount for x, y in zip(_rgb(a), _rgb(b)))


def ensure_contrast(colour: str, background: str, ratio: float = 4.5) -> str:
    """The colour, moved toward black or white just far enough to reach the ratio.

    The hue stays recognisable, so a sky-blue accent becomes a deeper blue for
    link text rather than switching to black.
    """
    if contrast(colour, background) >= ratio:
        return colour.upper()
    target = "#000000" if luminance(background) > 0.18 else "#FFFFFF"
    for step in range(1, 101):
        candidate = mix(colour, target, step / 100)
        if contrast(candidate, background) >= ratio:
            return candidate
    return target


# Colours that colour-blind readers can tell apart ---------------------------------------
#
# Distances are Euclidean in OKLab, times 100. Colour blindness is simulated with the
# full-strength matrices of Machado, Oliveira and Fernandes (2009), in linear RGB.

SAFE_DISTANCE = 8.0  # between two map colours, for red-blind and green-blind readers
CLEAR_DISTANCE = 15.0  # between two map colours, for everyone else
_BLINDNESS = {
    "protan": ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216),
               (-0.003882, -0.048116, 1.051998)),
    "deutan": ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413),
               (-0.011820, 0.042940, 0.968881)),
}


def _linear(hex_colour: str) -> tuple:
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
                 for c in (v / 255 for v in _rgb(hex_colour)))


def _oklab(rgb) -> tuple:
    r, g, b = rgb
    long = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    medium = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    short = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * long + 0.7936177850 * medium - 0.0040720468 * short,
            1.9779984951 * long - 2.4285922050 * medium + 0.4505937099 * short,
            0.0259040371 * long + 0.7827717662 * medium - 0.8086757660 * short)


def _from_oklab(lab) -> str | None:
    """The hex colour, or None if screens can't show it."""
    light, a, b = lab
    long = (light + 0.3963377774 * a + 0.2158037573 * b) ** 3
    medium = (light - 0.1055613458 * a - 0.0638541728 * b) ** 3
    short = (light - 0.0894841775 * a - 1.2914855480 * b) ** 3
    rgb = (4.0767416621 * long - 3.3077115913 * medium + 0.2309699292 * short,
           -1.2684380046 * long + 2.6097574011 * medium - 0.3413193965 * short,
           -0.0041960863 * long - 0.7034186147 * medium + 1.7076147010 * short)
    if any(c < -0.0005 or c > 1.0005 for c in rgb):
        return None
    return to_hex(255 * (12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055)
                  for c in (max(0.0, min(1.0, c)) for c in rgb))


def _seen(hex_colour: str) -> tuple:
    """The colour in OKLab as seen with full colour vision, then by red- and green-blind eyes."""
    rgb = _linear(hex_colour)
    views = [_oklab(rgb)]
    for matrix in _BLINDNESS.values():
        views.append(_oklab([max(0.0, min(1.0, sum(m * c for m, c in zip(row, rgb))))
                             for row in matrix]))
    return tuple(views)


def _apart(seen_a: tuple, seen_b: tuple) -> tuple:
    """(distance with full colour vision, worst distance for colour-blind readers)."""
    gaps = [100 * sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5
            for a, b in zip(seen_a, seen_b)]
    return gaps[0], min(gaps[1:])


def distances(a: str, b: str) -> tuple:
    return _apart(_seen(a), _seen(b))


def confusable(palette) -> list:
    """Index pairs of colours that some readers can't tell apart, worst first."""
    seen = [_seen(c) for c in palette]
    pairs = []
    for i in range(len(seen)):
        for j in range(i + 1, len(seen)):
            clear, safe = _apart(seen[i], seen[j])
            if clear < CLEAR_DISTANCE or safe < SAFE_DISTANCE:
                pairs.append((min(clear / CLEAR_DISTANCE, safe / SAFE_DISTANCE), i, j))
    return [(i, j) for _score, i, j in sorted(pairs)]


def _variants(hex_colour: str) -> list:
    """Nearby colours, closest first: mostly lighter and darker, with a little hue shift."""
    import math

    light, a, b = _oklab(_linear(hex_colour))
    chroma, hue = math.hypot(a, b), math.atan2(b, a)
    out = []
    for step in range(30, 89, 2):
        for turn in (0, -12, 12, -24, 24):
            for strength in (1.0, 0.8, 1.25):
                new = (step / 100, chroma * strength * math.cos(hue + math.radians(turn)),
                       chroma * strength * math.sin(hue + math.radians(turn)))
                made = _from_oklab(new)
                if made is not None:
                    cost = abs(step / 100 - light) + abs(turn) / 90 + abs(strength - 1) / 4
                    out.append((cost, made))
    return [hex_colour.upper()] + [made for _cost, made in sorted(out)]


def safe_palette(palette) -> list:
    """The palette with as little change as possible, so that every pair can be told apart.

    Each colour keeps its place and its rough hue. If a colour has no variant that works
    beside the ones before it, it takes the one that stands furthest apart, so callers
    check the result with confusable().
    """
    if not confusable(palette):
        return [c.upper() for c in palette]
    best, best_left = None, None
    # Which colour is settled first matters, so try starting from each one.
    for start in range(len(palette)):
        order = [start] + [i for i in range(len(palette)) if i != start]
        done, seen = {}, []
        for i in order:
            top, top_score = None, -1.0
            for candidate in _variants(palette[i]):
                view = _seen(candidate)
                score = min((min(clear / CLEAR_DISTANCE, safe / SAFE_DISTANCE)
                             for clear, safe in (_apart(view, other) for other in seen)),
                            default=1.0)
                if score > top_score:
                    top, top_score, top_view = candidate, score, view
                if score >= 1.0:
                    break
            done[i] = top
            seen.append(top_view)
        made = [done[i] for i in range(len(palette))]
        moved = sum(distances(a, b)[0] for a, b in zip(palette, made))
        left = (len(confusable(made)), moved)
        if best_left is None or left < best_left:
            best, best_left = made, left
    return best
