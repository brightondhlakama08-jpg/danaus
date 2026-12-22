# SPDX-License-Identifier: GPL-2.0-or-later
"""The AFINA API: sign-in, hosted stories, partner reporting, themes and voices.

The contract is docs/afina-api.md. The server decides what an account may do. Nothing here
checks a licence.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from urllib.parse import quote, urlsplit

from ..core import log

NOT_SET_UP = "not_set_up"
OFFLINE = "offline"
TIMEOUT = "timeout"
SIGNED_OUT = "signed_out"
NOT_ALLOWED = "not_allowed"
PLAN = "plan_required"
NOT_FOUND = "not_found"
CONFLICT = "conflict"
TOO_LARGE = "too_large"
REJECTED = "rejected"
RATE_LIMIT = "rate_limit"
BUSY = "busy"
UNEXPECTED = "unexpected"
CANCELLED = "cancelled"

MESSAGES = {
    NOT_SET_UP: "AFINA accounts aren't open yet.",
    OFFLINE: "Couldn't reach AFINA. Check your connection and try again. Nothing was lost.",
    TIMEOUT: "AFINA took too long to answer. Try again. Nothing was lost.",
    SIGNED_OUT: "Please sign in again.",
    NOT_ALLOWED: "Your account can't do this.",
    PLAN: "This needs a different plan.",
    NOT_FOUND: "This isn't there any more.",
    CONFLICT: "This changed while you had it open. Refresh it, then try again.",
    TOO_LARGE: "This is too large to send. Use a smaller photo or fewer features.",
    REJECTED: "Some answers need changing.",
    RATE_LIMIT: "Too many tries. Wait a minute, then try again.",
    BUSY: "AFINA is having trouble. Try again later. Nothing was lost.",
    UNEXPECTED: "AFINA sent an answer this version can't read. Look for a plugin update.",
    CANCELLED: "Cancelled.",
}
_BY_STATUS = {401: SIGNED_OUT, 403: NOT_ALLOWED, 404: NOT_FOUND, 409: CONFLICT, 413: TOO_LARGE,
              422: REJECTED, 400: REJECTED, 429: RATE_LIMIT}


class ApiError(Exception):
    def __init__(self, kind: str, message: str = "", fields=(), feature: str = "", plans=()):
        super().__init__(message or MESSAGES[kind])
        self.kind = kind
        self.from_server = bool(message)  # already a sentence for the user; don't translate
        self.fields = list(fields)  # (id, message)
        self.feature = feature  # what needs a plan, with kind PLAN; see moments.py
        self.plans = list(plans)  # names of the plans that have it


def is_safe_address(url: str) -> bool:
    """Tokens go only over https, or to this computer."""
    try:
        parts = urlsplit(str(url))
        host = parts.hostname
    except ValueError:
        return False
    if parts.scheme == "https":
        return bool(host)
    return parts.scheme == "http" and host in ("127.0.0.1", "localhost", "::1")


@dataclass
class Call:
    method: str
    path: str
    payload: dict | None = None
    headers: dict = field(default_factory=dict)


class Api:
    """transport(method, url, headers, body, feedback) returns (status, headers, body).
    Status 0 means the network failed."""

    def __init__(self, base_url: str, transport, token: str | None = None):
        self.base_url = str(base_url).rstrip("/")
        self.transport = transport
        self.token = token

    @property
    def is_set_up(self) -> bool:
        return is_safe_address(self.base_url)

    @property
    def pricing_url(self) -> str:
        """The server sends the browser on to AFINA's pricing page, so it can move."""
        return f"{self.base_url}/pricing"

    def send(self, call: Call, feedback=None) -> dict:
        """Send one request and return its JSON object. Raises ApiError."""
        if not self.is_set_up:
            raise ApiError(NOT_SET_UP)
        headers = {"accept": "application/json", **call.headers}
        if self.token:
            headers["authorization"] = f"Bearer {self.token}"
        body = b""
        if call.payload is not None:
            headers["content-type"] = "application/json"
            body = json.dumps(call.payload, ensure_ascii=False).encode("utf-8")
        status, reply_headers, reply = self.transport(
            call.method, self.base_url + call.path, headers, body, feedback)
        if feedback is not None and feedback.isCanceled():
            raise ApiError(CANCELLED)
        log.debug(f"AFINA {call.method} {call.path}: {status}, {len(reply)} bytes")
        if status == 0:
            raise ApiError(OFFLINE)
        if not 200 <= status < 300:
            raise _error(status, reply)
        try:
            data = json.loads(reply.decode("utf-8")) if reply.strip() else {}
        except (ValueError, UnicodeDecodeError) as exc:
            raise ApiError(UNEXPECTED) from exc
        if not isinstance(data, dict):
            raise ApiError(UNEXPECTED)
        return data


def _error(status: int, reply: bytes) -> ApiError:
    kind = _BY_STATUS.get(status, BUSY if status >= 500 else UNEXPECTED)
    message, fields, feature, plans = "", [], "", []
    try:
        error = json.loads(reply.decode("utf-8"))["error"]
        message = str(error.get("message") or "")[:500]
        if error.get("code") == PLAN and status in (402, 403):
            kind = PLAN
            feature = str(error.get("feature") or "")
            plans = [str(p)[:60] for p in error.get("plans") or []][:6]
        fields = [(str(f["id"]), str(f["message"])[:300]) for f in error.get("fields") or []]
    except (ValueError, KeyError, TypeError, AttributeError):
        pass  # a proxy's error page: say it in our own words
    return ApiError(kind, "" if kind in (SIGNED_OUT, BUSY) else message, fields, feature,
                    plans)


# Requests -----------------------------------------------------------------------------------

def request_code(email: str) -> Call:
    return Call("POST", "/api/auth/code", {"email": email})


def exchange_code(email: str, code: str) -> Call:
    return Call("POST", "/api/auth/token", {"email": email, "code": code})


def sign_out() -> Call:
    return Call("POST", "/api/auth/sign-out", {})


def me() -> Call:
    return Call("GET", "/api/me")


def link(to: str, **about) -> Call:
    """Ask for a page on the AFINA website, already signed in: statistics, invitations, exports."""
    return Call("POST", "/api/links", {"to": to, **about})


def check_story(payload: dict) -> Call:
    """Would the server take this? Asked before anything is built or uploaded."""
    return Call("POST", "/api/stories/check", payload)


def publish(payload: dict, key: str) -> Call:
    return Call("POST", "/api/stories", payload, {"idempotency-key": key})


def story(story_id: str) -> Call:
    return Call("GET", f"/api/stories/{quote(story_id, safe='')}")


def unpublish(story_id: str) -> Call:
    return Call("POST", f"/api/stories/{quote(story_id, safe='')}/unpublish", {})


def themes() -> Call:
    return Call("GET", "/api/themes")


def theme_package(theme_id: str) -> Call:
    return Call("GET", f"/api/themes/{quote(theme_id, safe='')}/package")


def voice_over(text: str, language: str) -> Call:
    return Call("POST", "/api/voice-overs", {"text": text, "language": language})


def templates() -> Call:
    return Call("GET", "/api/reporting/templates")


def template(template_id: str) -> Call:
    return Call("GET", f"/api/reporting/templates/{quote(template_id, safe='')}")


def submit(template_id: str, payload: dict, key: str) -> Call:
    return Call("POST", f"/api/reporting/templates/{quote(template_id, safe='')}/submissions",
                payload, {"idempotency-key": key})


def programme_story(template_id: str) -> Call:
    return Call("GET", f"/api/reporting/templates/{quote(template_id, safe='')}/story")
