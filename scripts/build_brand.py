# SPDX-License-Identifier: GPL-2.0-or-later
"""Draw the Danaus logo (the F3 "route D" design) as SVG files.

The approved artwork came as PNGs ("Danaus F3 refined mark/logo"). This script redraws
it as vectors so every size stays sharp and the player can animate the wings:

- a charcoal stem with a gold start ring at its foot,
- a dotted route that curves from the ring round to the butterfly, sky blue fading to green,
- a butterfly resting at the top of the stem: blue forewings, green hindwings, mapped veins.

Run with the dev venv:  .venv/Scripts/python.exe scripts/build_brand.py
Writes docs/brand/*.svg and copies the marks the plugin reads into danaus/icons.
The lockup letters come from Jost (third_party/jost, OFL), drawn as outlines so the
files look the same with no font installed. fontTools is only needed here, not in the plugin.\n"""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "brand"
ICONS = ROOT / "danaus" / "icons"
JOST = ROOT / "third_party" / "jost" / "Jost-Variable.ttf"

CHARCOAL = "#343231"
WHITE = "#FFFFFF"
SKY = "#00AFF0"
DEEP_SKY = "#0090C8"
HATCH = "#0B6E9E"
LEAF = "#A7C77F"
DEEP_LEAF = "#8DB363"
GOLD = "#E3C15E"
ROUTE_END_LIGHT = "#4D7A2E"  # dark leaf, so the route reads on white
ROUTE_END_DARK = LEAF  # light leaf, so the route reads on charcoal
TAGLINE_LIGHT = "#A9842A"
TAGLINE_DARK = GOLD

# All mark geometry is in the 1024 px space of the approved PNG.
MARK_BOX = "50 75 900 900"

STEM = (218, 236, 75, 664)  # x, y, width, height down to the ring centre
RING = (255.5, 900.5, 60.5, 40.5, 17)  # cx, cy, outer, gold, hole

# Route dots measured from the artwork: x, y, radius. Sky at the butterfly, green at the ring.
ROUTE = [
    (680, 337, 27), (718.5, 379.4, 26.5), (743.4, 427.6, 26.5), (764.4, 479.8, 26.3),
    (775.7, 534.5, 25.8), (777.2, 590.9, 25.2), (769.6, 646.7, 24.7), (752.2, 700.5, 24.1),
    (726.0, 750.1, 23.6), (691.3, 794.6, 23.0), (649.7, 832.5, 22.5), (602.6, 862.7, 21.9),
    (550.9, 884.7, 21.3), (496.2, 897.5, 20.8), (439.8, 900.6, 20.4), (383.5, 900.7, 19.9),
    (329.9, 900.6, 17.8),
]

# Wings: the line through the middle of each dark border.
FORE_BLUE = "M364 94 C422 88 478 106 509 143 C514 172 512 212 506 238 L488 240 C452 222 404 188 381 159 C363 136 360 110 364 94 Z"
HIND_BLUE = "M320 418 C318 380 330 345 360 318 C400 288 450 268 489 266 C490 300 490 350 486 382 C484 395 477 404 470 410 C430 437 365 436 320 418 Z"
FORE_GREEN = "M519 240 C516 195 538 160 582 151 C628 147 668 178 673 214 C676 238 645 248 602 252 L540 248 Z"
HIND_GREEN = "M512 274 C500 322 505 382 541 409 C572 425 622 418 650 377 C667 346 657 309 621 290 C592 276 560 272 512 274 Z"

# Map cells at the wing roots: a deeper colour, and a grid on the blue ones.
CELL_FORE_BLUE = "M430 176 L477 166 L500 238 L482 238 Z"
CELL_HIND_BLUE = "M408 327 L490 268 L476 320 L452 357 Z"
CELL_FORE_GREEN = "M520 215 C528 198 538 190 548 186 L617 238 L525 244 Z"
CELL_HIND_GREEN = "M515 280 L560 276 L640 330 L600 352 L540 360 C520 345 512 310 515 280 Z"

VEINS = {
    "fore_blue": "M375 102 C410 150 448 196 482 234 M433 107 C438 130 443 150 447 172 M475 127 C471 140 468 155 465 170 M430 176 L478 166",
    "hind_blue": "M333 407 C380 355 432 305 486 270 M388 423 C398 395 410 370 423 347 M440 423 C441 398 441 372 442 347 M405 328 L452 358",
    "fore_green": "M527 237 C540 210 558 182 580 160 M547 185 C572 200 597 218 617 238 M533 240 C570 220 610 202 650 190 M560 241 C590 234 622 229 653 225",
    "hind_green": "M520 273 C526 318 536 362 548 403 M530 277 C560 312 590 348 618 380 M522 355 C548 338 575 322 603 307 M565 290 C590 303 615 317 640 330",
}

SPOTS = {
    "fore_blue": [(380, 96), (405, 97), (432, 101), (457, 109), (478, 120), (496, 135)],
    "hind_blue": [(333, 418), (358, 427), (385, 430), (412, 428), (437, 420), (458, 405)],
    "fore_green": [(585, 155), (608, 158), (628, 167), (643, 177), (655, 190), (662, 207), (663, 223)],
    "hind_green": [(550, 408), (572, 411), (593, 407), (612, 398), (628, 383), (640, 363), (647, 342)],
}

WINGS = [
    ("fore_blue", FORE_BLUE, SKY, CELL_FORE_BLUE, DEEP_SKY, True),
    ("hind_blue", HIND_BLUE, SKY, CELL_HIND_BLUE, DEEP_SKY, True),
    ("fore_green", FORE_GREEN, LEAF, CELL_FORE_GREEN, DEEP_LEAF, False),
    ("hind_green", HIND_GREEN, LEAF, CELL_HIND_GREEN, DEEP_LEAF, False),
]

# The body lies along this line; the wings fold towards it when the mark flaps.
BODY_AXIS = (512, 252)


def _hex(value: str) -> tuple[int, int, int]:
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)


def _mix(a: str, b: str, t: float) -> str:
    ra, ga, ba = _hex(a)
    rb, gb, bb = _hex(b)
    return f"#{round(ra + (rb - ra) * t):02X}{round(ga + (gb - ga) * t):02X}{round(ba + (bb - ba) * t):02X}"


def _hatch(cell_id: str) -> str:
    lines = []
    for k in range(-40, 120, 9):
        lines.append(f"M{380 + k} 140 l120 240")
        lines.append(f"M{520 - k} 140 l-120 240")
    return f'<path d="{" ".join(lines)}" clip-path="url(#{cell_id})" fill="none" stroke="{HATCH}" stroke-width="1.6"/>'


def route(detail: str, reversed_: bool) -> str:
    end = ROUTE_END_DARK if reversed_ else ROUTE_END_LIGHT
    dots = ROUTE if detail != "small" else ROUTE[::2]
    grow = {"full": 1.0, "medium": 1.08, "small": 1.35}[detail]
    out = []
    for i, (x, y, r) in enumerate(dots):
        colour = _mix(SKY, end, i / (len(dots) - 1))
        out.append(f'<circle cx="{x}" cy="{y}" r="{r * grow:.1f}" fill="{colour}"/>')
    return f'<g class="dn-route">{"".join(out)}</g>'


def stem(detail: str, reversed_: bool) -> str:
    ink = WHITE if reversed_ else CHARCOAL
    hole = CHARCOAL if reversed_ else WHITE
    x, y, w, h = STEM
    cx, cy, outer, gold, hole_r = RING
    if detail == "small":
        x, w = x - 6, w + 12
        outer, gold, hole_r = outer + 6, gold + 4, hole_r + 2
    return (
        f'<g class="dn-stem"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{w / 2}" fill="{ink}"/>'
        f'<circle cx="{cx}" cy="{cy}" r="{outer}" fill="{ink}"/>'
        f'<circle cx="{cx}" cy="{cy}" r="{gold}" fill="{GOLD}"/>'
        f'<circle cx="{cx}" cy="{cy}" r="{hole_r}" fill="{hole}"/></g>'
    )


def butterfly(detail: str, reversed_: bool, prefix: str = "dn") -> tuple[str, str]:
    """The wings group and the body group, plus defs. Returns (defs, svg)."""
    ink = WHITE if reversed_ else CHARCOAL
    spot = CHARCOAL if reversed_ else WHITE
    border = {"full": 13, "medium": 16, "small": 26}[detail]
    vein = {"full": 4.5, "medium": 6, "small": 0}[detail]
    defs, wings = [], []
    for name, path, fill, cell, cell_fill, blue in WINGS:
        parts = [f'<path d="{path}" fill="{fill}"/>']
        if detail != "small":
            clip = f"{prefix}-{name}"
            defs.append(f'<clipPath id="{clip}"><path d="{path}"/></clipPath>')
            inner = [f'<path d="{cell}" fill="{cell_fill}"/>']
            if blue and detail == "full":
                cell_clip = f"{prefix}-{name}-cell"
                defs.append(f'<clipPath id="{cell_clip}"><path d="{cell}"/></clipPath>')
                inner.append(_hatch(cell_clip))
            inner.append(
                f'<path d="{VEINS[name]}" fill="none" stroke="{ink}" stroke-width="{vein}" stroke-linecap="round"/>'
            )
            parts.append(f'<g clip-path="url(#{clip})">{"".join(inner)}</g>')
        parts.append(
            f'<path d="{path}" fill="none" stroke="{ink}" stroke-width="{border}" stroke-linejoin="round"/>'
        )
        if detail != "small":
            spots = SPOTS[name] if detail == "full" else SPOTS[name][::2]
            r = 3.4 if detail == "full" else 4.4
            parts.append(
                f'<g fill="{spot}">' + "".join(f'<circle cx="{x}" cy="{y}" r="{r}"/>' for x, y in spots) + "</g>"
            )
        wings.append("".join(parts))
    antenna = {"full": 5, "medium": 6.5, "small": 12}[detail]
    knob = {"full": 9.5, "medium": 11, "small": 15}[detail]
    body_w = {"full": 26, "medium": 28, "small": 40}[detail]
    body = (
        f'<g class="dn-antennae" fill="none" stroke="{ink}" stroke-width="{antenna}" stroke-linecap="round">'
        f'<path d="M410 236 C380 220 350 205 323 190"/><path d="M410 245 C380 250 345 265 328 286"/></g>'
        f'<g fill="{ink}"><circle cx="323" cy="190" r="{knob}"/><circle cx="328" cy="286" r="{knob}"/>'
        f'<circle cx="421" cy="240" r="{15 if detail != "small" else 20}"/>'
        f'<circle cx="442" cy="243" r="{13 if detail != "small" else 18}"/></g>'
        f'<path d="M447 244 L598 265" fill="none" stroke="{ink}" stroke-width="{body_w}" stroke-linecap="round"/>'
    )
    svg = (
        f'<g class="dn-wings">{"".join(wings)}</g>'
        f'<g class="dn-body">{body}</g>'
    )
    return "".join(defs), svg


def mark(detail: str = "full", reversed_: bool = False, prefix: str = "dn") -> tuple[str, str]:
    defs, fly = butterfly(detail, reversed_, prefix)
    return defs, stem(detail, reversed_) + route(detail, reversed_) + fly


def mark_svg(detail: str, reversed_: bool) -> str:
    defs, body = mark(detail, reversed_)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{MARK_BOX}" role="img" aria-label="Danaus">'
        f"<title>Danaus</title><defs>{defs}</defs>{body}</svg>\n"
    )


# ---- lockup ---------------------------------------------------------------------------

# Measured in the 2400 x 1021 approved lockup.
CAP_TOP, BASELINE = 265, 629
LETTERS = [("A", 522, 832), ("N", 914, 1188), ("A", 1270, 1580), ("U", 1659, 1919), ("S", 2012, 2220)]
LETTER_TOP = 268  # N, U and S; the A apex reaches CAP_TOP
A_LEG = 29  # horizontal width of an A leg
A_DOT_R, A_DOT_Y, A_DOT_GAP = 18.5, 520.5, 49
TAGLINE = "STORY MAPS · PLUGIN FOR QGIS"
TAG_LEFT, TAG_RIGHT, TAG_TOP, TAG_BASE = 169, 2219, 779, 854
LETTER_WEIGHT = 260
TAG_WEIGHT = 350
MARK_SCALE = (BASELINE - CAP_TOP) / (RING[1] - STEM[1])  # stem top to ring centre = cap height


def _font(weight: int):
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    return instantiateVariableFont(TTFont(str(JOST)), {"wght": weight})


def _glyph(font, char: str):
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.pens.svgPathPen import SVGPathPen

    name = font.getBestCmap()[ord(char)]
    glyphs = font.getGlyphSet()
    pen = SVGPathPen(glyphs)
    glyphs[name].draw(pen)
    bounds = BoundsPen(glyphs)
    glyphs[name].draw(bounds)
    return pen.getCommands(), bounds.bounds, glyphs[name].width


def _a(left: float, right: float, colour: str) -> str:
    mid = (left + right) / 2
    half = (right - left) / 2
    inner_apex = CAP_TOP + A_LEG * (BASELINE - CAP_TOP) / half
    legs = (
        f"M{left} {BASELINE} L{mid} {CAP_TOP} L{right} {BASELINE} L{right - A_LEG} {BASELINE} "
        f"L{mid} {inner_apex:.1f} L{left + A_LEG} {BASELINE} Z"
    )
    dots = "".join(
        f'<circle cx="{mid + k * A_DOT_GAP:.1f}" cy="{A_DOT_Y}" r="{A_DOT_R}" fill="{SKY}"/>' for k in (-1, 0, 1)
    )
    return f'<path d="{legs}" fill="{colour}"/>{dots}'


def lockup_svg(reversed_: bool, tagline: bool = True) -> str:
    ink = WHITE if reversed_ else CHARCOAL
    tag_ink = TAGLINE_DARK if reversed_ else TAGLINE_LIGHT
    letters_font = _font(LETTER_WEIGHT)
    parts = []
    for char, left, right in LETTERS:
        if char == "A":
            parts.append(_a(left, right, ink))
            continue
        d, (x0, y0, x1, y1), _w = _glyph(letters_font, char)
        # Fit the measured box exactly, so pointed joins and overshoots sit on the baseline.
        sx = (right - left) / (x1 - x0)
        sy = (BASELINE - LETTER_TOP) / (y1 - y0)
        if char == "N":
            # Jost's N has pointed joins that poke past the stems; scale by cap height and trim them flat.
            sy = (BASELINE - LETTER_TOP) / letters_font["OS/2"].sCapHeight
            parts.append(
                f'<clipPath id="dl-n"><rect x="{left - 5}" y="{LETTER_TOP}" width="{right - left + 10}" '
                f'height="{BASELINE - LETTER_TOP}"/></clipPath>'
            )
            parts.append(
                f'<g clip-path="url(#dl-n)"><path d="{d}" fill="{ink}" '
                f'transform="translate({left - x0 * sx:.2f} {BASELINE}) scale({sx:.5f} {-sy:.5f})"/></g>'
            )
            continue
        parts.append(
            f'<path d="{d}" fill="{ink}" '
            f'transform="translate({left - x0 * sx:.2f} {BASELINE + y0 * sy:.2f}) scale({sx:.5f} {-sy:.5f})"/>'
        )
    if not tagline:
        return _lockup(parts, reversed_, "100 130 2180 560")
    # Tagline: Jost caps, tracked so it runs from the stem to the end of the S.
    tag_font = _font(TAG_WEIGHT)
    tk = (TAG_BASE - TAG_TOP) / tag_font["OS/2"].sCapHeight
    glyphs = [_glyph(tag_font, c) if c != " " else None for c in TAGLINE]
    space = tag_font.getGlyphSet()["space"].width
    advances = [(g[2] if g else space) for g in glyphs]
    ink_width = (sum(advances[:-1]) + (glyphs[-1][1][2])) * tk
    gap = (TAG_RIGHT - TAG_LEFT - ink_width) / (len(TAGLINE) - 1)
    x = TAG_LEFT - glyphs[0][1][0] * tk
    tag = []
    for g, adv in zip(glyphs, advances):
        if g:
            tag.append(f'<path d="{g[0]}" transform="translate({x:.2f} {TAG_BASE}) scale({tk:.5f} {-tk:.5f})"/>')
        x += adv * tk + gap
    parts.append(f'<g fill="{tag_ink}">{"".join(tag)}</g>')
    return _lockup(parts, reversed_, "100 130 2180 790")


def _lockup(parts: list[str], reversed_: bool, box: str) -> str:
    defs, body = mark("full", reversed_, "dl")
    tx = 157 - (RING[0] - RING[2]) * MARK_SCALE
    ty = CAP_TOP - STEM[1] * MARK_SCALE
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}" role="img" '
        'aria-label="Danaus, story maps for QGIS"><title>Danaus</title>'
        f'<defs>{defs}</defs><g transform="translate({tx:.2f} {ty:.2f}) scale({MARK_SCALE:.5f})">{body}</g>'
        f'{"".join(parts)}</svg>\n'
    )


FLAP_CSS = (
    ".dn-wings{transform-box:view-box;transform-origin:512px 252px}"
    ".dn-antennae{transform-box:view-box;transform-origin:410px 240px}"
    "@keyframes dn-flap{0%,50%,100%{transform:scaleY(1)}25%,75%{transform:scaleY(.18) skewX(-4deg)}}"
    "@keyframes dn-sway{0%,100%{transform:rotate(0)}25%,75%{transform:rotate(6deg)}50%{transform:rotate(-3deg)}}"
)


def flap_svg() -> str:
    """The full mark that flaps twice as it appears, then rests (the chosen Flap motion)."""
    defs, body = mark("full", False)
    style = (
        FLAP_CSS
        + ".dn-wings{animation:dn-flap 1.3s cubic-bezier(.45,0,.55,1) .4s 1 both}"
        ".dn-antennae{animation:dn-sway 1.3s ease-in-out .4s 1 both}"
        "@media (prefers-reduced-motion:reduce){.dn-wings,.dn-antennae{animation:none}}"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{MARK_BOX}" role="img" aria-label="Danaus">'
        f"<title>Danaus</title><style>{style}</style><defs>{defs}</defs>{body}</svg>\n"
    )


def preview_html() -> str:
    """A page that loops Flap so it can be watched, on light and dark."""
    light_defs, light = mark("full", False, "pl")
    dark_defs, dark = mark("full", True, "pd")
    loop = (
        FLAP_CSS
        + ".dn-wings{animation:dn-flap 3.2s cubic-bezier(.45,0,.55,1) infinite}"
        ".dn-antennae{animation:dn-sway 3.2s ease-in-out infinite}"
        "@keyframes dn-flap{0%,40%,100%{transform:scaleY(1)}10%,30%{transform:scaleY(.18) skewX(-4deg)}20%{transform:scaleY(1)}}"
        "@keyframes dn-sway{0%,40%,100%{transform:rotate(0)}10%,30%{transform:rotate(6deg)}20%{transform:rotate(-3deg)}}"
        "@media (prefers-reduced-motion:reduce){.dn-wings,.dn-antennae{animation:none}}"
    )
    svg = '<svg viewBox="{box}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Danaus"><defs>{d}</defs>{b}</svg>'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Danaus mark: Flap</title>
<style>
body {{ margin:0; padding:32px 16px; background:#F6F5F2; color:#343231;
  font:400 16px/1.55 "Jost", Futura, "Century Gothic", system-ui, sans-serif; }}
main {{ max-width:900px; margin:0 auto }}
h1 {{ font-weight:400; font-size:28px; margin:0 0 4px }}
p {{ color:#67625E; max-width:68ch }}
.row {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:16px }}
.stage {{ border-radius:12px; padding:24px; display:grid; place-items:center }}
.stage svg {{ width:220px; height:220px }}
{loop}
</style></head><body><main>
<h1>Danaus mark: Flap</h1>
<p>The F3 route mark. In stories it plays once, two wing beats as the page opens, then rests;
here it loops so you can watch it. The wings fold towards the body and open again. The stem,
ring and route never move. Readers who ask for reduced motion see the still mark.
Made by scripts/build_brand.py.</p>
<div class="row">
<div class="stage" style="background:#FFFFFF">{svg.format(box=MARK_BOX, d=light_defs, b=light)}</div>
<div class="stage" style="background:#343231">{svg.format(box=MARK_BOX, d=dark_defs, b=dark)}</div>
</div></main></body></html>
"""


def player_shapes() -> str:
    """The small mark as data for the player (player/src/mark-shapes.ts).

    The player builds it with DOM calls, so no markup string is parsed. Charcoal parts get
    the ink classes, so dark themes show the reversed mark; the ring's hole shows the page.
    """
    import json
    import xml.etree.ElementTree as ET

    _defs, body = mark("small", False)
    root = ET.fromstring(f'<g xmlns="http://www.w3.org/2000/svg">{body}</g>')
    groups = {"dn-wings": "ng-mark-wing", "dn-antennae": "ng-mark-antenna"}

    def node(el):
        tag = el.tag.split("}")[1]
        attrs = dict(el.attrib)
        classes = []
        if attrs.get("class") in groups:
            classes.append(groups[attrs.pop("class")])
        attrs.pop("class", None)
        if attrs.get("fill") == CHARCOAL:
            del attrs["fill"]
            classes.append("ng-mark-ink-fill")
        if attrs.get("stroke") == CHARCOAL:
            del attrs["stroke"]
            classes.append("ng-mark-ink-stroke")
        if tag == "circle" and attrs.get("r") == str(RING[4] + 2) and attrs.get("fill") == WHITE:
            del attrs["fill"]
            classes.append("ng-mark-hole")
        if classes:
            attrs["class"] = " ".join(classes)
        return [tag, attrs, [node(child) for child in el]]

    shapes = [node(child) for child in root]
    return (
        "// Made by scripts/build_brand.py from the small Danaus mark. Do not edit by hand.\n"
        "export type Shape = [string, Record<string, string>, Shape[]];\n"
        f'export const MARK_BOX = "{MARK_BOX}";\n'
        f"export const SHAPES: Shape[] = {json.dumps(shapes, separators=(',', ':'))};\n"
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files = {}
    for detail, suffix in (("full", ""), ("medium", "-medium"), ("small", "-small")):
        for rev, rsuffix in ((False, ""), (True, "-reversed")):
            files[f"danaus-mark{suffix}{rsuffix}.svg"] = mark_svg(detail, rev)
    files["danaus-lockup.svg"] = lockup_svg(False)
    files["danaus-lockup-reversed.svg"] = lockup_svg(True)
    files["danaus-name.svg"] = lockup_svg(False, tagline=False)
    files["danaus-name-reversed.svg"] = lockup_svg(True, tagline=False)
    files["danaus-mark-flap.svg"] = flap_svg()
    files["animated-mark.html"] = preview_html()
    for name, text in files.items():
        (OUT / name).write_text(text, encoding="utf-8", newline="\n")
    (ROOT / "player" / "src" / "mark-shapes.ts").write_text(player_shapes(), encoding="utf-8", newline="\n")
    for name in ("danaus-mark.svg", "danaus-mark-medium.svg", "danaus-mark-small.svg"):
        shutil.copyfile(OUT / name, ICONS / name)
    print("wrote", len(files), "files")


if __name__ == "__main__":
    main()
