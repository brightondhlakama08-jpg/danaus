# SPDX-License-Identifier: GPL-2.0-or-later
"""Make my story: a pipeline of steps that can fail or be cancelled safely.

Each step saves its work before the next begins, so a failure keeps what came
before. The steps are passed in, which lets tests run the whole flow.
A step calls done() when finished, or fail(message) to stop gently.
"""

from __future__ import annotations

from dataclasses import dataclass

STEP_CHAPTERS = "Choosing chapters"
STEP_MOODS = "Working out each chapter's mood"
STEP_DRAFT = "Writing a draft"
STEP_SOUND = "Suggesting sounds"
STEP_SUGGEST = "Checking the story"


@dataclass
class Step:
    name: str
    run: object  # run(done, fail)
    optional: bool = False  # the flow carries on if this step fails


class Pipeline:
    """Runs steps in order. Reports progress through callbacks."""

    def __init__(self, steps: list, on_step=None, on_note=None, on_finish=None):
        self.steps = steps
        self.index = -1
        self.cancelled = False
        self.running = False
        self.notes = []
        self.on_step = on_step or (lambda name, done, total: None)
        self.on_note = on_note or (lambda text: None)
        self.on_finish = on_finish or (lambda ok: None)

    def start(self) -> None:
        self.running = True
        self._next()

    def cancel(self) -> None:
        self.cancelled = True

    def _next(self) -> None:
        if self.cancelled:
            self._finish(False)
            return
        self.index += 1
        if self.index >= len(self.steps):
            self._finish(True)
            return
        step = self.steps[self.index]
        self.on_step(step.name, self.index, len(self.steps))
        token = self.index

        def done():
            if token == self.index and self.running:
                self._next()

        def fail(message):
            if token != self.index or not self.running:
                return
            self.notes.append(message)
            self.on_note(message)
            if step.optional:
                self._next()
            else:
                self._finish(False)

        try:
            step.run(done, fail)
        except Exception as exc:  # noqa: BLE001 (keep earlier steps if one breaks)
            fail(str(exc))

    def _finish(self, ok: bool) -> None:
        self.running = False
        self.on_finish(ok)


def suggestions(story) -> list:
    """A short list of what to do next, shown in the panel."""
    out = []
    pending = len(story.pending_drafts())
    if pending:
        out.append(f"{pending} AI drafts are waiting for your review.")
    no_mood = [c for c in story.chapters if not c.mood.name]
    if no_mood and story.drivers:
        out.append(f"{len(no_mood)} chapters have no mood, because no driver gave a number.")
    if not story.drivers:
        out.append("Add mood drivers to work out how each chapter should feel.")
    relative = any(
        r.basis == "story" for c in story.chapters for r in c.mood.drivers
    )
    if relative:
        out.append("Moods compare chapters with each other. Add a set range for a fixed scale.")
    no_alt = [c for c in story.chapters if not c.map_alt]
    if no_alt:
        out.append(f"{len(no_alt)} maps need alt text.")
    return out[:4]
