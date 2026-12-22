# SPDX-License-Identifier: GPL-2.0-or-later
"""Prepare audio for the web with ffmpeg, if the user has it.

QGIS doesn't ship ffmpeg, so everything here is optional: without it, files are
kept as provided and the export warns about their size. Arguments are always a
list and never go through a shell, so a file name can't run anything.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

NARRATION_BITRATE = "56k"
BED_BITRATE = "64k"
TARGET_LUFS = -16.0
TIMEOUT_S = 300
HIDE_WINDOW = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW


class EncodeError(Exception):
    pass


def find_ffmpeg(configured: str = "") -> str:
    """The configured ffmpeg if it exists, otherwise whatever is on PATH."""
    if configured and Path(configured).is_file():
        return configured
    return shutil.which("ffmpeg") or ""


def _run(args: list) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(  # noqa: S603 (a list, no shell)
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT_S,
            creationflags=HIDE_WINDOW,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise EncodeError(str(exc)) from exc


def _safe_input(path: str) -> str:
    """An absolute path, so a name starting with a dash can't be read as an option."""
    return str(Path(path).resolve())


def duration_seconds(ffmpeg: str, path: str) -> float | None:
    result = _run([ffmpeg, "-hide_banner", "-i", _safe_input(path)])
    match = re.search(r"Duration: (\d+):(\d\d):(\d\d\.\d+)", result.stderr)
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def measure_lufs(ffmpeg: str, path: str) -> float | None:
    """Integrated loudness, read from ffmpeg's loudnorm analysis."""
    result = _run(
        [ffmpeg, "-hide_banner", "-i", _safe_input(path), "-af",
         "loudnorm=print_format=json", "-f", "null", "-"]
    )
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", result.stderr, re.S)
    if not match:
        return None
    try:
        value = float(json.loads(match.group(0))["input_i"])
    except (ValueError, KeyError):
        return None
    return value if value > -70 else None  # silence has no meaningful loudness


def gain_db(lufs: float | None, target: float = TARGET_LUFS) -> float:
    """The gain that brings a track to the target. Limited so quiet noise isn't blasted."""
    if lufs is None:
        return 0.0
    return round(max(-20.0, min(12.0, target - lufs)), 1)


def encode(ffmpeg: str, source: str, target: str, kind: str) -> None:
    """Encode to mono AAC, which every current browser plays."""
    bitrate = NARRATION_BITRATE if kind == "narration" else BED_BITRATE
    result = _run(
        [ffmpeg, "-y", "-v", "error", "-i", _safe_input(source), "-vn", "-ac", "1", "-ar",
         "44100", "-c:a", "aac", "-b:a", bitrate, _safe_input(target)]
    )
    if result.returncode != 0 or not Path(target).exists():
        raise EncodeError(result.stderr.strip()[-300:] or "ffmpeg failed")
