# SPDX-License-Identifier: GPL-2.0-or-later
"""A reporting template from a lead organisation, and whether a chapter is ready for it."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date

from qgis.core import QgsProject, QgsVectorLayer

from .. import roles
from ..constants import STORAGE_SCOPE
from ..core.model import Chapter, Intro, Story
from ..core.sanitize import clean_html
from ..field import consent

KEY = "report_answers"
TEXT, LONG_TEXT, NUMBER, DATE, CHOICE = "text", "long_text", "number", "date", "choice"
NOT_STARTED, SUBMITTED = "not_started", "submitted"
CHANGES, APPROVED = "changes_requested", "approved"
LEAD = "lead"
GEOMETRIES = ("point", "line", "polygon")
CHAPTER = "chapter"
MAX_BYTES = 25 * 1024 * 1024
MAX_FEATURES = 20_000


@dataclass
class Question:
    id: str
    label: str
    type: str = TEXT
    required: bool = False
    help: str = ""
    options: list = field(default_factory=list)


@dataclass
class LayerSlot:
    id: str
    label: str
    geometry: str = "any"
    required: bool = False
    columns: list = field(default_factory=list)


@dataclass
class Comment:
    author: str
    body: str
    when: str = ""
    about: str = ""


@dataclass
class Template:
    id: str
    title: str = ""
    programme: str = ""
    lead: str = ""
    due_at: str = ""
    role: str = "partner"
    status: str = NOT_STARTED
    story_ready: bool = False
    version: int = 0
    instructions: str = ""
    chapter_title: str = ""
    chapter_hint: str = ""
    photo_required: bool = False
    max_words: int = 0
    questions: list = field(default_factory=list)
    layers: list = field(default_factory=list)
    max_bytes: int = MAX_BYTES
    submitted_version: int | None = None
    values: dict = field(default_factory=dict)
    comments: list = field(default_factory=list)

    @property
    def is_overdue(self) -> bool:
        return bool(self.due_at) and self.due_at < date.today().isoformat()

    def label_for(self, about: str) -> str:
        return next((i.label for i in [*self.questions, *self.layers] if i.id == about), "")


def _text(data: dict, key: str) -> str:
    return str(data.get(key) or "").strip()


def _whole(value, default=0) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def template_from(data: dict) -> Template:
    """Read a template, leaving out anything malformed. Raises ValueError without an id."""
    if not isinstance(data, dict) or not data.get("id"):
        raise ValueError("A template has no id.")
    chapter = data.get("chapter") if isinstance(data.get("chapter"), dict) else {}
    sent = data.get("submission") if isinstance(data.get("submission"), dict) else {}
    out = Template(
        id=str(data["id"]), title=_text(data, "title"), programme=_text(data, "programme"),
        lead=_text(data, "lead"), due_at=_text(data, "due_at")[:10],
        role=_text(data, "role") or "partner",
        status=_text(sent, "status") or _text(data, "status") or NOT_STARTED,
        story_ready=data.get("story_ready") is True, version=_whole(data.get("version")),
        instructions=_text(data, "instructions"), chapter_title=_text(chapter, "title"),
        chapter_hint=_text(chapter, "hint"),
        photo_required=chapter.get("photo_required") is True,
        max_words=_whole(chapter.get("max_words")),
        max_bytes=_whole(data.get("max_bytes")) or MAX_BYTES,
        submitted_version=_whole(sent.get("version"), None),
        values=sent.get("values") if isinstance(sent.get("values"), dict) else {})
    for item in _dicts(data.get("fields")):
        kind = _text(item, "type")
        out.questions.append(Question(
            str(item["id"]), _text(item, "label") or str(item["id"]),
            kind if kind in (LONG_TEXT, NUMBER, DATE, CHOICE) else TEXT,
            item.get("required") is True, _text(item, "help"),
            [str(o) for o in item.get("options") or []]))
    for item in _dicts(data.get("layers")):
        shape = _text(item, "geometry")
        out.layers.append(LayerSlot(
            str(item["id"]), _text(item, "label") or str(item["id"]),
            shape if shape in GEOMETRIES else "any", item.get("required") is True,
            [str(c) for c in item.get("columns") or []]))
    for item in sent.get("comments") or []:
        if isinstance(item, dict) and _text(item, "body"):
            out.comments.append(Comment(_text(item, "author"), _text(item, "body"),
                                        _text(item, "created_at")[:10], _text(item, "about")))
    return out


def _dicts(items) -> list:
    return [i for i in items or [] if isinstance(i, dict) and i.get("id")]


# Answers, kept in the project until they are sent -----------------------------------------------

@dataclass
class Answers:
    chapter: str = ""  # a chapter id in the user's own story
    values: dict = field(default_factory=dict)  # question id: text
    layers: dict = field(default_factory=dict)  # slot id: QGIS layer id


def load_answers(template_id: str, project: QgsProject | None = None) -> Answers | None:
    item = _all_answers(project or QgsProject.instance()).get(template_id)
    if not isinstance(item, dict):
        return None
    values, layers = item.get("values"), item.get("layers")
    return Answers(str(item.get("chapter") or ""), values if isinstance(values, dict) else {},
                   layers if isinstance(layers, dict) else {})


def save_answers(template_id: str, answers: Answers, project: QgsProject | None = None) -> None:
    project = project or QgsProject.instance()
    everything = _all_answers(project)
    item = {"chapter": answers.chapter, "values": answers.values, "layers": answers.layers}
    if everything.get(template_id) != item:
        everything[template_id] = item
        project.writeEntry(STORAGE_SCOPE, KEY, json.dumps(everything, ensure_ascii=False))
        project.setDirty(True)


def _all_answers(project: QgsProject) -> dict:
    text, _ok = project.readEntry(STORAGE_SCOPE, KEY, "{}")
    try:
        data = json.loads(text or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


# Is it ready? ------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Problem:
    text: str  # a plain sentence, with {} where each of the values goes
    values: tuple = ()

    def sentence(self, tr=str) -> str:
        return tr(self.text).format(*self.values)


def value_of(question: Question, text: str):
    """The answer in its own type, or None if it is empty. Raises ValueError."""
    text = str(text or "").strip()
    if not text:
        return None
    if question.type == NUMBER:
        number = float(text.replace(" ", "").replace(",", "."))
        if number != number or abs(number) == float("inf"):
            raise ValueError(text)
        return int(number) if number == int(number) else number
    if question.type == DATE:
        return date.fromisoformat(text).isoformat()
    if question.type == CHOICE and text not in question.options:
        raise ValueError(text)
    return text


def words_in(chapter: Chapter) -> int:
    return len(re.sub(r"<[^>]+>", " ", clean_html(chapter.body_html or "")).split())


def missing_columns(slot: LayerSlot, layer: QgsVectorLayer) -> list:
    have = {f.name().lower() for f in layer.fields()}
    return [c for c in slot.columns if c.lower() not in have]


def fits(slot: LayerSlot, layer) -> bool:
    if not isinstance(layer, QgsVectorLayer):
        return False
    shape = roles._geometry(layer)
    return shape in GEOMETRIES if slot.geometry == "any" else shape == slot.geometry


def problems(template: Template, answers: Answers, chapter: Chapter | None,
             project: QgsProject | None = None, refusals=None) -> list:
    """Everything to put right before Submit. An empty list means it can go."""
    project = project or QgsProject.instance()
    out = []
    if chapter is None:
        out.append(Problem("Choose a chapter for this report."))
    else:
        story = Story(intro=Intro(title="-"), chapters=[chapter])
        out += [Problem("{}", (p,)) for p in story.problems()]
        out += [Problem("{}", (p,)) for p in
                consent.problems(story, refusals or consent.for_project(project))]
        words = words_in(chapter)
        if not words:
            out.append(Problem("The chapter has no text."))
        elif template.max_words and words > template.max_words:
            out.append(Problem("The chapter has {} words. The limit is {}.",
                               (words, template.max_words)))
        if template.photo_required and not chapter.image.path:
            out.append(Problem("The chapter needs a photo."))
    for question in template.questions:
        try:
            value = value_of(question, answers.values.get(question.id, ""))
        except ValueError:
            out.append(Problem({
                NUMBER: "{}: type a number.",
                DATE: "{}: write the date as year-month-day, such as 2026-03-04.",
            }.get(question.type, "{}: choose one of the answers."), (question.label,)))
            continue
        if value is None and question.required:
            out.append(Problem("{}: this needs an answer.", (question.label,)))
    for slot in template.layers:
        layer = project.mapLayer(answers.layers.get(slot.id) or "")
        if layer is None:
            if slot.required:
                out.append(Problem("{}: choose a layer.", (slot.label,)))
            continue
        missing = missing_columns(slot, layer) if fits(slot, layer) else []
        if not fits(slot, layer):
            out.append(Problem("{}: this layer is the wrong kind.", (slot.label,)))
        elif missing:
            out.append(Problem("{}: the layer {} has no column called {}.",
                               (slot.label, layer.name(), ", ".join(missing))))
        elif not layer.featureCount():
            out.append(Problem("{}: the layer {} is empty.", (slot.label, layer.name())))
        elif layer.featureCount() > MAX_FEATURES:
            out.append(Problem("{}: the layer {} has more than {} features.",
                               (slot.label, layer.name(), MAX_FEATURES)))
        elif roles.sensitive_warning(layer):
            out.append(Problem(
                "{}: the layer {} may show places people need kept hidden. Send a layer of "
                "wards instead.", (slot.label, layer.name())))
    return out
