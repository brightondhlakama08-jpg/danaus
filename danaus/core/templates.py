# SPDX-License-Identifier: GPL-2.0-or-later
"""Story templates: chapter skeletons, suggested layers and AI guidance."""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import EMOTION_FACTS, EMOTION_FULL, Chapter, Intro, Story


@dataclass
class Template:
    id: str
    title: str
    description: str
    chapters: list  # (title, what to show)
    suggested_layers: list
    ai_instructions: str
    emotion_mode: str = EMOTION_FULL
    comment_chapters: list = field(default_factory=list)


TEMPLATES = [
    Template(
        id="esia",
        title="ESIA public disclosure",
        description="Share a project's impacts and collect comments from the public.",
        chapters=[
            ("Project location", "Where the project is and who lives nearby."),
            ("Project description", "What will be built and how it will operate."),
            ("Environmental baseline", "Soil, water, air and nature today."),
            ("Social baseline", "People, livelihoods and services today."),
            ("Key impacts", "The main expected effects, good and bad."),
            ("Mitigation", "What will be done to avoid or reduce each impact."),
            ("Grievance mechanism", "How people can raise a concern, and what happens next."),
            ("Consultation dates", "Where and when people can take part."),
            ("Have your say", "Tell people how to comment and how comments are used."),
        ],
        suggested_layers=[
            "Project boundary", "Settlements", "Water bodies", "Sensitive receptors",
        ],
        ai_instructions=(
            "This is a statutory public disclosure. Stay factual and balanced. State impacts "
            "plainly, both positive and negative. Do not persuade readers for or against the "
            "project. Use plain words that a community member can follow."
        ),
        emotion_mode=EMOTION_FACTS,
        comment_chapters=["Have your say"],
    ),
    Template(
        id="groundwater",
        title="Groundwater and borehole siting",
        description="Explain a survey and where to drill, for a client.",
        chapters=[
            ("Study area", "Where the survey took place and why."),
            ("Geology and hydrogeology", "The rocks and how groundwater moves through them."),
            ("Survey lines and methods", "What was measured and how."),
            ("Results", "What the survey found."),
            ("Recommended drilling points", "Where to drill, with expected depths."),
            ("Next steps", "What the client should do next."),
        ],
        suggested_layers=[
            "Study area", "Geology", "Survey lines", "Recommended drilling points",
        ],
        ai_instructions=(
            "Write for a client who is not a hydrogeologist. Explain methods briefly. Give "
            "expected depths as ranges and say they are estimates until drilling confirms them."
        ),
    ),
    Template(
        id="nature",
        title="Nature and carbon project update",
        description="Show progress on a nature or carbon project.",
        chapters=[
            ("Project boundary", "Where the project is."),
            ("Land cover change over time", "What has changed, shown with a swipe."),
            ("Community benefits", "What local people have gained."),
            ("Monitoring results", "What the measurements show."),
            ("Project status", "Where the project stands and what comes next."),
        ],
        suggested_layers=["Project boundary", "Land cover before", "Land cover after"],
        ai_instructions=(
            "Report results honestly, including what has not gone well. Never claim a carbon "
            "or biodiversity outcome that the data does not show."
        ),
    ),
]


def template(template_id: str) -> Template | None:
    return next((t for t in TEMPLATES if t.id == template_id), None)


def new_story(template_id: str = "", title: str = "") -> Story:
    """Create a blank story, or one from a template's chapter skeleton."""
    story = Story(intro=Intro(title=title))
    chosen = template(template_id)
    if chosen is None:
        return story
    story.template = chosen.id
    story.ai_instructions = chosen.ai_instructions
    story.emotion_mode = chosen.emotion_mode
    for name, hint in chosen.chapters:
        story.chapters.append(
            Chapter(title=name, notes=hint, comments_enabled=name in chosen.comment_chapters)
        )
    return story
