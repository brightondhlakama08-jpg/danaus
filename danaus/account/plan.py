# SPDX-License-Identifier: GPL-2.0-or-later
"""The signed-in account, as the server describes it. For showing only.

Nothing in the plugin decides anything from this: every paid action asks the server, and the
server answers.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone

NAMES = {
    "free": "Free",
    "story_pass": "Story Pass",  # nosec B105 (a plan's name)
    "pro": "Pro",
    "organisation": "Organisation",
    "partner_reporting": "Partner Reporting",
    "enterprise": "Enterprise",
}


def plan_name(plan: str) -> str:
    """A plan this version doesn't know still gets a readable name."""
    return NAMES.get(plan) or plan.replace("_", " ").strip().capitalize() or NAMES["free"]


def _count(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


@dataclass
class Account:
    name: str = ""
    email: str = ""
    plan: str = "free"
    trial_plan: str = ""
    trial_ends: datetime | None = None
    credits: int | None = None
    stories: int | None = None
    story_limit: int | None = None
    organisations: list = field(default_factory=list)

    def trial_days(self, now: datetime | None = None) -> int:
        """Days left, counting today. 0 when there is no trial or it is over."""
        if self.trial_ends is None:
            return 0
        left = (self.trial_ends - (now or datetime.now(timezone.utc))).total_seconds()
        return max(0, math.ceil(left / 86400))

    def lines(self, tr, now: datetime | None = None) -> list:
        """The account in plain sentences."""
        plan = tr(plan_name(self.plan))
        out = [tr("Your plan: {}").format(plan)]
        days = self.trial_days(now)
        if days:
            out.append(tr(
                "{trial} trial: {days} days left. After that you're on {plan}, and you keep "
                "everything you made.").format(
                    trial=tr(plan_name(self.trial_plan)), days=days, plan=plan))
        if self.stories is not None:
            out.append(
                tr("Stories online: {}").format(self.stories) if self.story_limit is None else
                tr("Stories online: {used} of {limit}").format(
                    used=self.stories, limit=self.story_limit))
        if self.credits is not None:
            out.append(tr("AI credits left: {}").format(self.credits))
        if self.organisations:
            out.append(tr("Organisations: {}").format(", ".join(self.organisations)))
        return out


def _when(text) -> datetime | None:
    try:
        when = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def account_from(data: dict) -> Account:
    """Read /api/me. Anything missing or odd is left out, never guessed."""
    trial = data.get("trial") if isinstance(data.get("trial"), dict) else {}
    hosted = data.get("stories") if isinstance(data.get("stories"), dict) else {}
    groups = data.get("organisations") if isinstance(data.get("organisations"), list) else []
    return Account(
        name=str(data.get("name") or ""),
        email=str(data.get("email") or ""),
        plan=str(data.get("plan") or "free"),
        trial_plan=str(trial.get("plan") or "pro"),
        trial_ends=_when(trial.get("ends_at")),
        credits=_count(data.get("credits")),
        stories=_count(hosted.get("online")),
        story_limit=_count(hosted.get("limit")),
        organisations=[str(g["name"]) for g in groups if isinstance(g, dict) and g.get("name")],
    )
