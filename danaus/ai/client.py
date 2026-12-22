# SPDX-License-Identifier: GPL-2.0-or-later
"""Request building and reply handling for the Anthropic Messages API.

No network code lives here: a transport function is passed in, so every reply
can be tested. The key is added to the headers only at the moment of sending.
"""

from __future__ import annotations

import contextlib
import json
from dataclasses import dataclass
from urllib.parse import urlsplit

from ..core import log
from . import prompts, validate

ANTHROPIC_VERSION = "2026-10-21"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models that take Anthropic's server-side fallback for refused requests.
FALLBACK_MODELS = ("claude-sonnet-5-5", "claude-opus-5-5")
RETRIES_ON_BAD_JSON = 1

NO_KEY = "no_key"
BAD_KEY = "bad_key"
RATE_LIMIT = "rate_limit"
BUSY = "busy"
OFFLINE = "offline"
TIMEOUT = "timeout"
CANCELLED = "cancelled"
REFUSED = "refused"
TOO_LONG = "too_long"
BAD_JSON = "bad_json"
BAD_REQUEST = "bad_request"
NOT_AVAILABLE = "not_available"

MESSAGES = {
    NO_KEY: "No API key is saved. Add your Anthropic key in Settings, then try again.",
    BAD_KEY: "Anthropic didn't accept this API key. Check the key in Settings, then try again.",
    RATE_LIMIT: "Anthropic is limiting requests on this key. Wait a minute, then try again.",
    BUSY: "Anthropic is busy right now. Your story is unchanged. Try again in a few minutes.",
    OFFLINE: "Couldn't reach Anthropic. Check your internet connection, then try again.",
    TIMEOUT: "Anthropic took too long to reply. Try again, or raise the time limit in Settings.",
    CANCELLED: "Cancelled. Your story is unchanged.",
    REFUSED: "The AI declined to write this. Your story is unchanged. Try rewording your notes.",
    TOO_LONG: "The draft was too long and got cut off. Try one chapter at a time.",
    BAD_JSON: "The AI's reply wasn't in the expected format, even after a retry. Try again.",
    BAD_REQUEST: "Anthropic rejected the request: {detail}",
    NOT_AVAILABLE: "Sign-in isn't available yet. Use your own Anthropic key in Settings.",
}


class AiError(Exception):
    def __init__(self, kind: str, detail: str = "", retry_after: str = ""):
        self.kind = kind
        self.detail = detail
        self.retry_after = retry_after
        super().__init__(MESSAGES[kind].format(detail=detail))


@dataclass
class Request:
    url: str
    headers: dict  # never holds the key
    body: bytes
    preview: str  # the exact text sent, for the privacy window
    model: str
    action: str


def build_request(
    action_id: str,
    context_text: str,
    draft_model: str,
    fast_model: str,
    base_url: str = "https://api.anthropic.com",
    language: str = "en",
    chapter_id: str = "",
    author_guidance: str = "",
    extra: str = "",
) -> Request:
    action = prompts.ACTIONS[action_id]
    model = fast_model if action.fast else draft_model
    message = prompts.user_message(
        action_id, context_text, language, chapter_id, author_guidance, extra
    )
    body = {
        "model": model,
        "max_tokens": action.max_tokens,
        "system": prompts.system_for(action_id),
        "messages": [{"role": "user", "content": message}],
        "output_config": {
            "effort": "low" if action.fast else "medium",
            "format": {"type": "json_schema", "schema": prompts.schema_for(action_id)},
        },
    }
    headers = {
        "content-type": "application/json",
        "anthropic-version": ANTHROPIC_VERSION,
    }
    if model in FALLBACK_MODELS:
        body["fallbacks"] = "default"
        headers["anthropic-beta"] = FALLBACK_BETA
    return Request(
        url=base_url.rstrip("/") + "/v1/messages",
        headers=headers,
        body=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        preview=f"{prompts.system_for(action_id)}\n\n{message}",
        model=model,
        action=action_id,
    )


def error_from_status(status: int, body: bytes, headers: dict) -> AiError:
    detail = ""
    with contextlib.suppress(ValueError, AttributeError, UnicodeDecodeError):
        detail = json.loads(body.decode("utf-8")).get("error", {}).get("message", "")
    if status in (401, 403):
        return AiError(BAD_KEY, detail)
    if status == 429:
        return AiError(RATE_LIMIT, detail, headers.get("retry-after", ""))
    if status >= 500:
        return AiError(BUSY, detail)
    return AiError(BAD_REQUEST, log.mask(detail) or f"HTTP {status}")


def text_from_reply(body: bytes) -> str:
    """Pull the text from a 200 reply, after checking why the model stopped."""
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise AiError(BAD_JSON, str(exc)) from exc
    stop = data.get("stop_reason")
    if stop == "refusal":
        raise AiError(REFUSED)
    if stop == "max_tokens":
        raise AiError(TOO_LONG)
    if stop == "schema_enforcement_failed":
        return ""  # not the shape we asked for, so send() tries once more
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def _is_safe_address(url: str) -> bool:
    """Keys go only over https, or to this computer."""
    parts = urlsplit(url)
    return parts.scheme == "https" or parts.hostname in ("127.0.0.1", "localhost", "::1")


def send(request: Request, key: str, transport, feedback=None):
    """Send a request and return the validated result. Raises AiError.

    transport(url, headers, body, feedback) returns (status, headers, body),
    and status 0 means the network failed. It raises AiError for timeouts.
    """
    if not key:
        raise AiError(NO_KEY)
    if not _is_safe_address(request.url):
        raise AiError(BAD_REQUEST, "The API address must start with https://")
    headers = dict(request.headers)
    headers["x-api-key"] = key
    body = request.body
    for attempt in range(RETRIES_ON_BAD_JSON + 1):
        if feedback is not None and feedback.isCanceled():
            raise AiError(CANCELLED)
        status, reply_headers, reply = transport(request.url, headers, body, feedback)
        if feedback is not None and feedback.isCanceled():
            raise AiError(CANCELLED)
        if status == 0:
            raise AiError(OFFLINE)
        if status != 200:
            raise error_from_status(status, reply, reply_headers)
        text = text_from_reply(reply)
        log.debug(f"AI reply for {request.action}: {len(text)} characters")
        try:
            return validate.parse(request.action, text)
        except ValueError as exc:
            log.warning(f"AI reply failed validation (attempt {attempt + 1}): {exc}")
            body = _with_retry_note(request.body)
    raise AiError(BAD_JSON)


def _with_retry_note(body: bytes) -> bytes:
    data = json.loads(body.decode("utf-8"))
    data["messages"][0]["content"] += (
        "\n\nYour last reply did not match the required JSON format. Reply again with only "
        "valid JSON."
    )
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


class AccountClient:
    """Sends through the AFINA account. The server doesn't exist yet (Phase 5)."""

    def send(self, request: Request, token: str, transport, feedback=None):
        raise AiError(NOT_AVAILABLE)
