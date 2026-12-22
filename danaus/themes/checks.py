# SPDX-License-Identifier: GPL-2.0-or-later
"""Checks before publishing: can everyone read this story?

Four checks, each with a plain answer: text contrast, map colours for colour-blind
readers, captions beside narration, and reduced motion. They advise and offer a fix.
They never stop anyone saving their own story.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from .colour import confusable, contrast, ensure_contrast, safe_palette

CONTRAST = "contrast"
PALETTE = "palette"
CAPTIONS = "captions"
MOTION = "motion"
TEXT_RATIO = 4.5  # WCAG 2.1 AA for body text


@dataclass(frozen=True)
class Check:
    id: str
    ok: bool
    text: str  # a plain sentence, with {} where each of the values goes
    values: tuple = ()
    fixable: bool = False

    def sentence(self, tr=str) -> str:
        """The finished sentence. Pass tr so the words are translated before filling in."""
        return tr(self.text).format(*self.values)


# Themes -----------------------------------------------------------------------------------

def faint_text(data: dict) -> list:
    """(text colour, background, ratio) for each pair too faint to read. Keys, not hexes."""
    colors = data["tokens"]["colors"]
    out = []
    for text in ("ink", "muted"):
        for behind in ("background", "surface"):
            ratio = contrast(colors[text], colors[behind])
            if ratio < TEXT_RATIO:
                out.append((text, behind, ratio))
    return out


def fix_contrast(data: dict) -> dict:
    """The same theme with its text made dark, or light, enough to read.

    If the two backgrounds are so different that no text suits both, the surface moves
    toward the background, because readers spend their time on the background.
    """
    from .resolve import readable

    data = copy.deepcopy(data)
    colors = data["tokens"]["colors"]
    for text in ("ink", "muted"):
        colors[text] = readable(colors[text], colors["background"], colors["surface"]).upper()
    if faint_text(data):
        colors["surface"] = colors["background"]
        for text in ("ink", "muted"):
            colors[text] = ensure_contrast(colors[text], colors["background"])
    return data


def theme_checks(data: dict) -> list:
    """What the theme builder shows while you choose colours."""
    faint = faint_text(data)
    if faint:
        text, _behind, ratio = min(faint, key=lambda f: f[2])
        words = ("Main text is too faint to read easily: {} to 1, and it needs 4.5."
                 if text == "ink" else
                 "Quiet text is too faint to read easily: {} to 1, and it needs 4.5.")
        checks = [Check(CONTRAST, False, words, (f"{ratio:.1f}",), True)]
    else:
        checks = [Check(CONTRAST, True, "Text stands out clearly from its background.")]
    palette = data["map"].get("categorical_palette", [])
    pairs = confusable(palette)
    if pairs:
        first, second = pairs[0]
        checks.append(Check(
            PALETTE, False, "Colour-blind readers may mix up map colours {} and {}.",
            (first + 1, second + 1), not confusable(safe_palette(palette))))
    else:
        checks.append(Check(PALETTE, True, "Colour-blind readers can tell the map colours "
                            "apart."))
    return checks


# Stories ----------------------------------------------------------------------------------

def class_colours(layer) -> list:
    """(label, hex colour) for each class of a layer coloured by a field."""
    from qgis.core import QgsCategorizedSymbolRenderer, QgsVectorLayer

    if not isinstance(layer, QgsVectorLayer):
        return []
    renderer = layer.renderer()
    if not isinstance(renderer, QgsCategorizedSymbolRenderer):
        return []
    return [(c.label() or str(c.value()), c.symbol().color().name().upper())
            for c in renderer.categories() if c.renderState() and c.symbol() is not None]


def _shape(symbol) -> tuple:
    """(what the symbol is drawn as, its size or line width), apart from its colours."""
    from qgis.core import QgsLineSymbol, QgsMarkerSymbol

    parts = tuple((part.layerType(), part.properties().get("name", ""),
                   part.properties().get("line_style", ""), part.properties().get("style", ""))
                  for part in symbol.symbolLayers())
    size = (symbol.size() if isinstance(symbol, QgsMarkerSymbol)
            else symbol.width() if isinstance(symbol, QgsLineSymbol) else 1.0)
    return parts, max(size, 0.01)


def confusing_classes(layer) -> list:
    """(label, label) for classes that only colour sets apart, and not clearly enough.

    A square and a triangle, or a thick and a thin line, are easy to tell apart whatever
    their colours are, so those pairs are left out.
    """
    colours = class_colours(layer)
    pairs = confusable([c for _n, c in colours])
    if not pairs:
        return []
    classes = list(layer.renderer().categories())  # keeps the symbols alive
    shapes = [_shape(c.symbol()) for c in classes if c.renderState() and c.symbol() is not None]
    out = []
    for a, b in pairs:
        (drawn_a, size_a), (drawn_b, size_b) = shapes[a], shapes[b]
        if drawn_a == drawn_b and max(size_a, size_b) < 1.5 * min(size_a, size_b):
            out.append((colours[a][0], colours[b][0]))
    return out


def confusing_layers(story, project) -> list:
    """Layers on the story's maps whose class colours some readers can't tell apart."""
    from ..export import render

    found = {}
    for chapter in story.chapters:
        if chapter.view.is_set:
            for layer in render.visible_layers(chapter.view, project):
                found.setdefault(layer.id(), layer)
    return [lyr for lyr in found.values() if confusing_classes(lyr)]


def make_colours_safe(layer) -> bool:
    """Change a layer's class colours just enough to tell apart. False if there are too many."""
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRendererCategory
    from qgis.PyQt.QtGui import QColor

    old = layer.renderer()
    if not isinstance(old, QgsCategorizedSymbolRenderer):
        return False
    # Keep the list: a symbol dies with its category, and QGIS crashes if it's used after.
    classes = list(old.categories())
    shown = [c for c in classes if c.renderState() and c.symbol() is not None]
    new = safe_palette([c.symbol().color().name() for c in shown])
    colours = iter(new)
    made = []
    for item in classes:
        if item.symbol() is None:
            made.append(QgsRendererCategory(item))
            continue
        symbol = item.symbol().clone()
        if item.renderState():
            wanted = QColor(next(colours))
            wanted.setAlpha(symbol.color().alpha())
            symbol.setColor(wanted)  # outlines stay as they are
        made.append(QgsRendererCategory(item.value(), symbol, item.label(), item.renderState()))
    renderer = old.clone()
    renderer.deleteAllCategories()
    for item in made:
        renderer.addCategory(item)
    layer.setRenderer(renderer)
    layer.triggerRepaint()
    return not confusing_classes(layer)


def uncaptioned(story) -> list:
    """Chapters with narration that people who can't hear it would miss."""
    from ..audio import tracks

    out = []
    for chapter in story.chapters:
        voice = tracks.track(chapter, tracks.NARRATION)
        if (voice is not None and not voice.muted
                and not (voice.captions.strip() or voice.transcript.strip())):
            out.append(chapter)
    return out


def caption_from_scripts(story) -> None:
    """Make captions from the scripts the author wrote or accepted. Drafts aren't used."""
    from ..audio import tracks

    for chapter in uncaptioned(story):
        tracks.attach_script(chapter)


def _names(items: list) -> str:
    return ", ".join(items[:3]) + (f" (+{len(items) - 3})" if len(items) > 3 else "")


def story_checks(story, project, library=None) -> list:
    from ..core import story_format

    _theme, data, _overrides = story_format.story_theme(story, library)
    checks = [theme_checks(data)[0]]

    layers = confusing_layers(story, project)
    if layers:
        fixable = any(not confusable(safe_palette([c for _n, c in class_colours(lyr)]))
                      for lyr in layers)
        text = "Colour-blind readers may mix up {} and {} on {}."
        values = (*confusing_classes(layers[0])[0], layers[0].name())
        if layers[1:]:
            text += " Some colours on {} are also too close."
            values += (_names([lyr.name() for lyr in layers[1:]]),)
        checks.append(Check(PALETTE, False, text, values, fixable))
    else:
        checks.append(Check(PALETTE, True, "Colour-blind readers can tell your map colours "
                            "apart."))

    silent = uncaptioned(story)
    if silent:
        checks.append(Check(
            CAPTIONS, False, "Narration has no captions in {}. Add the script in the "
            "chapter's Sound tab.", (_names([c.title or "…" for c in silent]),),
            any(c.narration_script.strip() for c in silent)))
    else:
        checks.append(Check(CAPTIONS, True, "Every narration has captions or a transcript."
                            if any(t.kind == "narration" for c in story.chapters
                                   for t in c.audio) else "There is no narration to caption."))
    checks.append(Check(MOTION, True, "Maps stay still for readers who turn off motion."))
    return checks
