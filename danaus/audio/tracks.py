# SPDX-License-Identifier: GPL-2.0-or-later
"""Chapter tracks, plus captions and transcripts from a narration script."""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from ..core.model import AudioTrack, Chapter

NARRATION = "narration"
AMBIENCE = "ambience"
MUSIC = "music"
KINDS = (NARRATION, AMBIENCE, MUSIC)
IMPORT_SUFFIXES = (".mp3", ".ogg", ".wav", ".m4a")
SPOKEN_WORDS_PER_SECOND = 2.5
MIMES = {".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".wav": "audio/wav", ".m4a": "audio/mp4"}
HUMAN_VOICE_ADVICE = (
    "For Shona and Ndebele, record a fluent human voice. Computer voices for these "
    "languages are unreliable."
)


def new_file(suffix: str) -> Path:
    """A place for a new recording in the QGIS profile. A temporary folder could be emptied
    while a project still points at it."""
    from qgis.core import QgsApplication

    folder = Path(QgsApplication.qgisSettingsDirPath()) / "danaus" / "voice"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{uuid.uuid4().hex}{suffix}"


def track(chapter: Chapter, kind: str) -> AudioTrack | None:
    return next((t for t in chapter.audio if t.kind == kind), None)


def set_track(chapter: Chapter, new: AudioTrack) -> None:
    """Add a track, replacing any of the same kind. A chapter has at most one of each."""
    if new.kind not in KINDS:
        raise ValueError(f"Unknown track type: {new.kind}")
    chapter.audio = [t for t in chapter.audio if t.kind != new.kind] + [new]


def remove_track(chapter: Chapter, kind: str) -> None:
    chapter.audio = [t for t in chapter.audio if t.kind != kind]


def check_import(path: str) -> None:
    if Path(path).suffix.lower() not in IMPORT_SUFFIXES:
        raise ValueError("Use an MP3, OGG, WAV or M4A file.")


def split_sentences(text: str) -> list:
    parts = re.split(r"(?<=[.!?])\s+", " ".join((text or "").split()))
    return [p for p in parts if p]


def estimate_seconds(script: str) -> float:
    return max(1.0, len(script.split()) / SPOKEN_WORDS_PER_SECOND)


def _stamp(seconds: float) -> str:
    whole = int(seconds)
    millis = int(round((seconds - whole) * 1000))
    return f"{whole // 3600:02d}:{whole % 3600 // 60:02d}:{whole % 60:02d}.{millis:03d}"


def captions(script: str, duration: float | None = None) -> str:
    """WebVTT with one cue per sentence, timed in proportion to its words.

    These timings are estimates from the word count, not aligned to the recording.
    """
    sentences = split_sentences(script)
    if not sentences:
        return ""
    total_words = sum(len(s.split()) for s in sentences)
    duration = duration or estimate_seconds(script)
    lines = ["WEBVTT", ""]
    start = 0.0
    for sentence in sentences:
        end = start + duration * len(sentence.split()) / total_words
        lines += [f"{_stamp(start)} --> {_stamp(end)}", sentence, ""]
        start = end
    return "\n".join(lines)


def attach_script(chapter: Chapter, duration: float | None = None) -> None:
    """Give the chapter's narration track its captions and transcript."""
    narration = track(chapter, NARRATION)
    if narration is not None and chapter.narration_script.strip():
        narration.captions = captions(chapter.narration_script, duration)
        narration.transcript = chapter.narration_script.strip()
