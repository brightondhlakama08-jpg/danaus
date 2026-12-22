# SPDX-License-Identifier: GPL-2.0-or-later
"""Assemble the story page: one self-contained file, or a folder for a zip."""

from __future__ import annotations

import base64
import html
import json
import re
from pathlib import Path

from ..constants import PRODUCT_NAME
from ..core.sanitize import clean_html

ASSETS = Path(__file__).resolve().parent / "assets"
PLAYER = ASSETS / "player"
FONTS = ASSETS / "fonts" / "jost"
FONT_WEIGHTS = (300, 400, 500)
OPEN_FONTS = "/* Jost is under the SIL Open Font License; see fonts/OFL.txt in a zip export. */"


def player_name(lite: bool) -> str:
    return "danaus-player-lite" if lite else "danaus-player"


def font_face(weight: int, url: str) -> str:
    return (
        f"@font-face{{font-family:Jost;font-style:normal;font-weight:{weight};"
        f"font-display:swap;src:url({url}) format('woff2')}}"
    )


def inline_fonts() -> str:
    faces = []
    for weight in FONT_WEIGHTS:
        data = (FONTS / f"jost-latin-{weight}-normal.woff2").read_bytes()
        url = "data:font/woff2;base64," + base64.b64encode(data).decode("ascii")
        faces.append(font_face(weight, url))
    return OPEN_FONTS + "".join(faces)


def linked_fonts() -> str:
    return OPEN_FONTS + "".join(
        font_face(weight, f"fonts/jost-latin-{weight}-normal.woff2") for weight in FONT_WEIGHTS
    )


def safe_json(doc: dict) -> str:
    """JSON that can't end its script tag, however hostile the text inside."""
    text = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    return (
        text.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace(" ", "\\u2028")
        .replace(" ", "\\u2029")
    )


def _safe_style(css: str) -> str:
    # Theme CSS is built from checked values, but never let it close the style tag.
    return re.sub(r"</(?=style)", r"<\\/", css, flags=re.IGNORECASE)


def _safe_script(js: str) -> str:
    return js.replace("</script", "<\\/script").replace("</SCRIPT", "<\\/SCRIPT")


def content_policy(doc: dict, linked: bool) -> str:
    """The browser enforces this, so an offline story cannot call out to any server."""
    online = " https:" if doc.get("basemap") else ""
    local = " 'self' file:" if linked else ""
    return "; ".join(
        (
            "default-src 'none'",
            f"script-src 'unsafe-inline'{local}",
            f"style-src 'unsafe-inline'{local}",
            f"img-src data: blob:{local}{online}",
            f"font-src data:{local}{online}",
            f"connect-src data: blob:{online}",
            "worker-src blob:",
            "child-src blob:",
            "media-src data: blob:",
            "base-uri 'none'",
            "form-action 'none'",
        )
    )


def noscript(doc: dict) -> str:
    """The story's words, for browsers without JavaScript."""
    parts = [f"<h1>{html.escape(doc['story']['title'])}</h1>"]
    for chapter in doc["chapters"]:
        parts.append(f"<h2>{html.escape(chapter['title'])}</h2>{clean_html(chapter['body'])}")
    return "<noscript>" + "".join(parts) + "</noscript>"


def page(doc: dict, lite: bool, linked: bool = False, theme_css: str = "") -> str:
    """The HTML page. linked=True points at files beside it instead of inlining them.

    theme_css comes after the player's own styles, so the theme's tokens win.
    """
    name = player_name(lite)
    title = html.escape(doc["story"]["title"])
    language = html.escape(doc["story"]["language"], quote=True)
    description = html.escape(doc["story"].get("subtitle", ""), quote=True)
    policy = html.escape(content_policy(doc, linked), quote=True)
    if linked:
        head = (
            f'<link rel="stylesheet" href="fonts/jost.css">'
            f'<link rel="stylesheet" href="{name}.css">'
        )
        script = f'<script src="{name}.js"></script>'
        head += f"<style>{_safe_style(theme_css)}</style>" if theme_css else ""
    else:
        css = (PLAYER / f"{name}.css").read_text(encoding="utf-8")
        js = (PLAYER / f"{name}.js").read_text(encoding="utf-8")
        head = f"<style>{inline_fonts()}{css}{_safe_style(theme_css)}</style>"
        script = f"<script>{_safe_script(js)}</script>"
    return (
        f'<!doctype html><html lang="{language}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
        f'<meta name="generator" content="{html.escape(PRODUCT_NAME)}">'
        f'<meta name="description" content="{description}">'
        f"<title>{title}</title>{head}</head><body>"
        f'<div id="danaus-root"></div>{noscript(doc)}'
        f'<script type="application/json" id="danaus-story">{safe_json(doc)}</script>'
        f"{script}</body></html>"
    )


def embed_snippet(url: str, title: str, height: int = 640) -> str:
    """An iframe for the AFINA website or any other site."""
    return (
        f'<iframe src="{html.escape(url, quote=True)}" title="{html.escape(title, quote=True)}" '
        f'width="100%" height="{int(height)}" style="border:0" loading="lazy" '
        'allow="fullscreen"></iframe>'
    )
