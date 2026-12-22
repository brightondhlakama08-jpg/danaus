# SPDX-License-Identifier: GPL-2.0-or-later
"""Story data model.

Plain dataclasses with no Qt dependency, so the whole story can be
serialised to JSON, stored in the project and unit tested.

AI text never goes straight into a field. It is stored as a Draft and only
copied into the field when the user accepts it (see Draft and accept_draft).
"""

from __future__ import annotations

import copy
import uuid
from dataclasses import asdict, dataclass, field, fields

from .migrate import migrate

SCHEMA_VERSION = 3

LAYOUT_SIDE = "side"  # map beside text
LAYOUT_FULL = "full"  # full-screen map with a text card
LAYOUT_SWIPE = "swipe"  # before/after swipe between two map themes
LAYOUTS = (LAYOUT_SIDE, LAYOUT_FULL, LAYOUT_SWIPE)

MAP_MODE_IMAGE = "image"
MAP_MODE_INTERACTIVE = "interactive"

# Emotion modes. "facts" shows drivers and values but keeps a neutral tone, with no
# colour grade and no music. It is the default for statutory ESIA disclosure.
EMOTION_FULL = "full"
EMOTION_FACTS = "facts"

DRAFT_PENDING = "pending"
DRAFT_ACCEPTED = "accepted"
DRAFT_REJECTED = "rejected"


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def _from_dict(cls, data):
    """Build a dataclass from a dict, ignoring unknown keys (forward compatible)."""
    if data is None:
        return cls()
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in names})


@dataclass
class Image:
    path: str = ""
    alt: str = ""
    caption: str = ""
    credit: str = ""

    @property
    def is_set(self) -> bool:
        return bool(self.path)

    @property
    def is_valid(self) -> bool:
        """An image is valid when it is empty, or when it has alt text."""
        return not self.path or bool(self.alt.strip())


@dataclass
class MapView:
    """A captured map canvas view."""

    xmin: float = 0.0
    ymin: float = 0.0
    xmax: float = 0.0
    ymax: float = 0.0
    crs: str = ""
    scale: float = 0.0
    rotation: float = 0.0
    layers: list = field(default_factory=list)  # visible layer ids, top first
    theme: str = ""  # optional map theme name

    @property
    def is_set(self) -> bool:
        return bool(self.crs) and self.xmax > self.xmin and self.ymax > self.ymin

    def bounds(self) -> list:
        return [self.xmin, self.ymin, self.xmax, self.ymax]


@dataclass
class Draft:
    """A piece of AI-written text waiting for review."""

    target: str = ""  # field it fills, e.g. "title", "body_html", "image.alt"
    text: str = ""
    action: str = ""  # which assistant action produced it
    language: str = "en"
    model: str = ""
    status: str = DRAFT_PENDING
    id: str = field(default_factory=new_id)


@dataclass
class Driver:
    """What feeds the Emotion Engine: a metric, or a layer field, and its direction."""

    id: str = field(default_factory=new_id)
    metric: str = ""  # built-in metric id, or "field" for a chosen layer field
    label: str = ""
    layer_id: str = ""
    field_name: str = ""
    unit: str = ""
    effect: str = "tense"  # "tense": higher is more tense; "hopeful": higher is more hopeful
    weight: float = 1.0
    range_min: float | None = None  # fixed reference range; without it, scores are relative
    range_max: float | None = None
    params: dict = field(default_factory=dict)


@dataclass
class DriverResult:
    """One driver's measured value for one chapter. The value is never altered by a mood."""

    driver_id: str = ""
    label: str = ""
    value: float | None = None
    unit: str = ""
    source: str = ""
    effect: str = "tense"
    weight: float = 1.0
    score: float | None = None  # 0 to 1 after normalising
    basis: str = ""  # "story" (compared with this story) or "range" (against a set range)


@dataclass
class Mood:
    """A chapter's mood. An empty name means there was no data to score."""

    name: str = ""
    valence: float | None = None
    arousal: float | None = None
    drivers: list = field(default_factory=list)
    locked: bool = False  # set when the user overrides the mood

    @classmethod
    def from_dict(cls, data: dict) -> Mood:
        data = dict(data or {})
        data["drivers"] = [_from_dict(DriverResult, d) for d in data.get("drivers", [])]
        return _from_dict(cls, data)


@dataclass
class AudioTrack:
    kind: str = ""  # "narration", "ambience" or "music"
    path: str = ""
    volume: float = 1.0
    muted: bool = False
    captions: str = ""  # WebVTT text, for narration
    transcript: str = ""
    source: str = ""  # library id, "recorded", "imported" or "tts"
    licence: str = ""


@dataclass
class TimeSetting:
    mode: str = ""  # "", "date", "range", "swipe" or "slider"
    start: str = ""
    end: str = ""
    layers: list = field(default_factory=list)  # dated layer ids, for the slider
    scenario: bool = False  # "Two futures": labelled scenario, not a prediction
    assumptions: list = field(default_factory=list)


@dataclass
class Chapter:
    id: str = field(default_factory=new_id)
    title: str = ""
    place_name: str = ""
    body_html: str = ""
    narration_script: str = ""  # spoken words; the transcript comes from here
    notes: str = ""  # the author's own notes, may be sent to the AI if allowed
    image: Image = field(default_factory=Image)
    show_legend: bool = False
    layout: str = LAYOUT_SIDE
    view: MapView = field(default_factory=MapView)
    swipe_theme_before: str = ""
    swipe_theme_after: str = ""
    map_caption: str = ""
    map_alt: str = ""
    comments_enabled: bool = False
    mood: Mood = field(default_factory=Mood)
    audio: list = field(default_factory=list)
    time: TimeSetting = field(default_factory=TimeSetting)
    travelled_km: float | None = None  # from the journey's last stop to this one
    facts: list = field(default_factory=list)  # lines for the chapter's facts box
    drafts: list = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> Chapter:
        data = dict(data or {})
        data["image"] = _from_dict(Image, data.get("image"))
        data["view"] = _from_dict(MapView, data.get("view"))
        data["mood"] = Mood.from_dict(data.get("mood"))
        data["time"] = _from_dict(TimeSetting, data.get("time"))
        data["audio"] = [_from_dict(AudioTrack, t) for t in data.get("audio", [])]
        data["drafts"] = [_from_dict(Draft, d) for d in data.get("drafts", [])]
        if data.get("layout") not in LAYOUTS:
            data["layout"] = LAYOUT_SIDE
        return _from_dict(cls, data)

    def duplicate(self) -> Chapter:
        twin = copy.deepcopy(self)
        twin.id = new_id()
        twin.drafts = []
        return twin


@dataclass
class Intro:
    title: str = ""
    subtitle: str = ""
    author: str = ""
    date: str = ""
    cover: Image = field(default_factory=Image)
    drafts: list = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> Intro:
        data = dict(data or {})
        data["cover"] = _from_dict(Image, data.get("cover"))
        data["drafts"] = [_from_dict(Draft, d) for d in data.get("drafts", [])]
        return _from_dict(cls, data)


@dataclass
class Closing:
    enabled: bool = True
    title: str = "About this story"
    credits: str = ""
    data_sources: str = ""
    contact: str = ""


@dataclass
class Story:
    schema_version: int = SCHEMA_VERSION
    id: str = field(default_factory=new_id)
    template: str = ""  # template id this story was created from, if any
    language: str = "en"
    intro: Intro = field(default_factory=Intro)
    chapters: list = field(default_factory=list)
    closing: Closing = field(default_factory=Closing)
    # The story's look: a theme package id and version, plus the author's own changes.
    theme_id: str = "afina-classic"
    theme_version: str = ""
    theme_overrides: dict = field(default_factory=dict)
    map_mode: str = MAP_MODE_IMAGE
    ai_instructions: str = ""  # tailored guidance from the template, editable
    show_footer: bool = True
    emotion_mode: str = EMOTION_FULL
    drivers: list = field(default_factory=list)
    slug: str = ""
    licence: str = ""
    sources: list = field(default_factory=list)
    ai_agreed: bool = False  # the author has seen what is sent, for this project
    ai_privacy: dict = field(default_factory=dict)
    created: str = ""  # first publish time
    opening_audio: AudioTrack = field(default_factory=AudioTrack)
    closing_audio: AudioTrack = field(default_factory=AudioTrack)
    # Per layer, by QGIS layer id: {"popup_fields": [...], "simplify": 0.0}. Attributes stay
    # out of a published story unless the author chooses them here.
    layer_options: dict = field(default_factory=dict)

    @property
    def title(self) -> str:
        return self.intro.title

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Story:
        data = migrate(dict(data or {}), SCHEMA_VERSION)
        data["intro"] = Intro.from_dict(data.get("intro"))
        data["closing"] = _from_dict(Closing, data.get("closing"))
        data["chapters"] = [Chapter.from_dict(c) for c in data.get("chapters", [])]
        data["drivers"] = [_from_dict(Driver, d) for d in data.get("drivers", [])]
        data["opening_audio"] = _from_dict(AudioTrack, data.get("opening_audio"))
        data["closing_audio"] = _from_dict(AudioTrack, data.get("closing_audio"))
        return _from_dict(cls, data)

    # Chapter helpers -----------------------------------------------------

    def chapter(self, chapter_id: str) -> Chapter | None:
        return next((c for c in self.chapters if c.id == chapter_id), None)

    def index_of(self, chapter_id: str) -> int:
        for i, c in enumerate(self.chapters):
            if c.id == chapter_id:
                return i
        return -1

    def move_chapter(self, old: int, new: int) -> None:
        chapter = self.chapters.pop(old)
        self.chapters.insert(max(0, min(new, len(self.chapters))), chapter)

    def pending_drafts(self) -> list:
        out = [d for d in self.intro.drafts if d.status == DRAFT_PENDING]
        for c in self.chapters:
            out.extend(d for d in c.drafts if d.status == DRAFT_PENDING)
        return out

    def problems(self) -> list:
        """Things that must be fixed before publishing, as readable sentences."""
        out = []
        if not self.intro.title.strip():
            out.append("The story needs a title.")
        if not self.intro.cover.is_valid:
            out.append("The cover image needs alt text.")
        if not self.chapters:
            out.append("Add at least one chapter.")
        for n, c in enumerate(self.chapters, 1):
            name = c.title or f"Chapter {n}"
            if not c.image.is_valid:
                out.append(f"{name}: the image needs alt text.")
            if not c.view.is_set:
                out.append(f"{name}: capture a map view.")
            if c.layout == LAYOUT_SWIPE and not (
                c.swipe_theme_before and c.swipe_theme_after
            ):
                out.append(f"{name}: choose two map themes for the swipe.")
        return out


def set_field(obj, path: str, value) -> None:
    """Set a dotted field such as 'image.alt' on a chapter or intro."""
    *parents, last = path.split(".")
    for name in parents:
        obj = getattr(obj, name)
    if not hasattr(obj, last):
        raise AttributeError(path)
    setattr(obj, last, value)


def get_field(obj, path: str):
    for name in path.split("."):
        obj = getattr(obj, name)
    return obj


def accept_draft(owner, draft: Draft, text: str | None = None) -> None:
    """Copy an accepted draft (optionally edited by the user) into its field."""
    set_field(owner, draft.target, draft.text if text is None else text)
    draft.status = DRAFT_ACCEPTED


def reject_draft(draft: Draft) -> None:
    draft.status = DRAFT_REJECTED
