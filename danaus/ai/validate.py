# SPDX-License-Identifier: GPL-2.0-or-later
"""Check Claude's JSON and turn it into pending drafts.

All text is sanitised here, and nothing here touches an accepted field:
drafts stay apart until the user accepts them.
"""

from __future__ import annotations

import json
import re

from ..core.model import DRAFT_PENDING, Chapter, Draft, Intro, Story
from ..core.sanitize import clean_html
from . import prompts

HEX = re.compile(r"#[0-9A-Fa-f]{6}\Z")
CHAPTER_FIELDS = {
    "title": "title",
    "body": "body_html",
    "caption": "map_caption",
    "alt_text": "map_alt",
}


def _require(data: dict, key: str, kind) -> None:
    if not isinstance(data.get(key), kind):
        raise ValueError(f"missing or invalid '{key}'")


def parse(action_id: str, text: str) -> dict:
    """Validate a reply. Raises ValueError if it doesn't match the schema."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"not JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ValueError("expected an object")
    if action_id == prompts.SUGGEST_ORDER:
        _require(data, "order", list)
        _require(data, "reason", str)
        if not all(isinstance(i, str) for i in data["order"]):
            raise ValueError("order must hold chapter ids")
        return data
    if action_id == prompts.SUGGEST_LAYOUT:
        _require(data, "reason", str)
        if data.get("layout") not in prompts.LAYOUTS:
            raise ValueError("not a layout")
        return data
    if prompts.ACTIONS[action_id].for_theme:
        return _theme(data)
    if action_id == prompts.NARRATION:
        _require(data, "chapters", list)
        for chapter in data["chapters"]:
            if not isinstance(chapter, dict):
                raise ValueError("each chapter must be an object")
            _require(chapter, "id", str)
            _require(chapter, "script", str)
        return data
    _require(data, "story_title", str)
    _require(data, "intro", str)
    _require(data, "chapters", list)
    for chapter in data["chapters"]:
        if not isinstance(chapter, dict):
            raise ValueError("each chapter must be an object")
        for key in ("id", "title", "body", "caption", "alt_text"):
            _require(chapter, key, str)
    return data


def _theme(data: dict) -> dict:
    """A design that a theme can hold. Anything not asked for is dropped."""
    for key in ("name", "description", "reason"):
        _require(data, key, str)
    _require(data, "colors", dict)
    _require(data, "map_colours", list)
    colours = [data["colors"].get(k) for k in prompts.THEME_COLOURS] + data["map_colours"]
    if not all(isinstance(c, str) and HEX.match(c) for c in colours):
        raise ValueError("every colour must look like #1F5C45")
    if not 3 <= len(data["map_colours"]) <= 8:
        raise ValueError("a theme holds 3 to 8 map colours")
    if data.get("layout") not in prompts.LAYOUTS:
        raise ValueError("not a layout")
    if not {data.get("heading_font"), data.get("body_font")} <= set(prompts.THEME_FONTS):
        raise ValueError("not a font themes can use")
    name = " ".join(data["name"].split())[:40]
    if len(name) < 2:
        raise ValueError("the theme needs a name")
    return {
        "name": name,
        "description": " ".join(data["description"].split())[:200],
        "reason": " ".join(data["reason"].split()),
        "colors": {k: data["colors"][k] for k in prompts.THEME_COLOURS},
        **{k: data[k] for k in ("map_colours", "heading_font", "body_font", "layout")},
    }


def _pending(owner, target: str, text: str, action: str, language: str, model: str) -> None:
    """Add a draft, replacing any older pending draft for the same field."""
    owner.drafts = [
        d for d in owner.drafts if not (d.target == target and d.status == DRAFT_PENDING)
    ]
    owner.drafts.append(Draft(target=target, text=text, action=action, language=language,
                              model=model))


def add_drafts(story: Story, result: dict, action: str, language: str, model: str) -> int:
    """Store a validated result as pending drafts. Returns how many were added."""
    added = 0

    def put(owner, target, text, as_html=False):
        nonlocal added
        text = clean_html(text) if as_html else text.strip()
        if text:
            _pending(owner, target, text, action, language, model)
            added += 1

    if action == prompts.NARRATION:
        for item in result.get("chapters", []):
            chapter = story.chapter(item["id"])
            if chapter is not None:
                put(chapter, "narration_script", item["script"])
        return added
    put(story.intro, "title", result.get("story_title", ""))
    put(story.intro, "subtitle", result.get("intro", ""))
    for item in result.get("chapters", []):
        chapter = story.chapter(item["id"])
        if chapter is None:  # the model made up an id
            continue
        for key, target in CHAPTER_FIELDS.items():
            put(chapter, target, item[key], as_html=key == "body")
    return added


def apply_order(story: Story, order: list) -> bool:
    """Apply a suggested order if it names exactly the story's chapters."""
    by_id = {c.id: c for c in story.chapters}
    if sorted(order) != sorted(by_id):
        return False
    story.chapters = [by_id[i] for i in order]
    return True


def owners(story: Story) -> list:
    """Each thing that can hold drafts, for the review screen."""
    return [story.intro, *story.chapters]


def owner_title(owner) -> str:
    if isinstance(owner, Intro):
        return "Story opening"
    if isinstance(owner, Chapter):
        return owner.title or "Untitled chapter"
    return ""
