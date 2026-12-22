# SPDX-License-Identifier: GPL-2.0-or-later
"""What to say when the server answers that something needs a plan.

These are the only moments an upgrade message can appear. Each follows something the user
asked for, and none of them touches work kept on this computer.
"""

from __future__ import annotations

from dataclasses import dataclass

NO_BADGE = "no_badge"
PASSWORD = "password"  # noqa: S105  # nosec B105 (a feature's name)
VOICE = "voice_over"
THEME = "premium_theme"
EDITOR = "editors"
PARTNER = "partners"
DONOR_PDF = "donor_pdf"
DATA_EXPORT = "data_export"
STATISTICS = "statistics"

SAFE = "Your work is safe. You can still save and export it on this computer, for free."


@dataclass(frozen=True)
class Moment:
    title: str
    about: str
    plans: tuple  # used only when the server doesn't name them


STORY = ("story_pass", "pro", "organisation")
MOMENTS = {
    NO_BADGE: Moment(
        "Publish without the badge",
        "Free stories online show “Made with {name}” at the end. A paid plan takes it off.",
        STORY),
    PASSWORD: Moment(
        "Ask readers for a password",
        "Only people with the password can read the story. Good for client work and drafts.",
        STORY),
    VOICE: Moment(
        "Add an AI voice-over",
        "AFINA reads your narration aloud. Recording your own voice is always free.", STORY),
    THEME: Moment(
        "Use a premium theme",
        "Premium themes come with their own map styles, fonts and sounds. The four themes you "
        "already have stay free.", STORY),
    EDITOR: Moment(
        "Invite an editor", "Work on online stories together, with a role for each person.",
        ("organisation",)),
    PARTNER: Moment(
        "Invite a partner",
        "Each partner sends a chapter, and you review them in one place.",
        ("partner_reporting",)),
    DONOR_PDF: Moment(
        "Make a donor PDF",
        "Every approved chapter in one report. A PDF of your own story is always free: use "
        "Save as PDF in Publish.", ("partner_reporting",)),
    DATA_EXPORT: Moment(
        "Export the reporting data", "Every partner's answers and layers, in one file.",
        ("partner_reporting",)),
    STATISTICS: Moment(
        "See reader statistics", "How many people read your story, and how far they got.",
        STORY),
}
UNKNOWN = Moment("This needs a different plan", "", ())


def moment(feature: str) -> Moment:
    """A feature added to the server later still gets a calm message, in the server's words."""
    return MOMENTS.get(feature, UNKNOWN)
