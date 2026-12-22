# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a story for the AFINA server on this computer. Building sends nothing."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field

from .exporter import ExportJob, ExportOptions


@dataclass
class HostedStory:
    payload: dict
    bytes: int
    note: str = ""  # what the export left out, if anything
    key: str = field(default_factory=lambda: uuid.uuid4().hex)  # the same for every retry


class HostedJob(ExportJob):
    """The same story a saved file holds, with everything inline, kept instead of written."""

    def __init__(self, story, project=None, map_mode="image", with_sound=True, ffmpeg="",
                 parent=None):
        super().__init__(story, ExportOptions(
            "", map_mode=map_mode, with_sound=with_sound, ffmpeg=ffmpeg), project, parent)
        self.hosted = None

    def _write(self, done, fail) -> None:
        payload = {"id": self.story.id, "story": self.build_document(inline=True),
                   "theme_css": self.theme_css()}
        size = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        self.hosted = HostedStory(payload, size, self.result.message)
        done()
