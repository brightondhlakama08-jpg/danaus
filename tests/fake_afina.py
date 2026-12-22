# SPDX-License-Identifier: GPL-2.0-or-later
"""A stand-in for the AFINA API that follows docs/afina-api.md, for tests and screenshots.

It listens on this computer only and keeps nothing.
"""

import base64
import copy
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CODE = "246810"
TOKEN = "test-token-for-the-local-stand-in"  # noqa: S105 (test-only value)
TEMPLATE = {
    "id": "tpl_1", "title": "Quarter 1 report", "programme": "Rukato water programme",
    "lead": "Clean Water Trust", "due_at": "2099-04-15", "role": "partner",
    "status": "not_started", "story_ready": False, "version": 3,
    "instructions": "Say what changed this quarter, and what comes next.",
    "chapter": {"title": "Our ward this quarter", "hint": "Two or three short paragraphs.",
                "photo_required": True, "max_words": 60},
    "fields": [
        {"id": "wells", "label": "Water points repaired", "type": "number", "required": True,
         "help": "Since 1 January"},
        {"id": "ward", "label": "Ward", "type": "choice", "required": True,
         "options": ["Ward 1", "Ward 2", "Ward 3", "Ward 4"]},
        {"id": "next", "label": "Next visit", "type": "date"},
        {"id": "note", "label": "What got in the way?", "type": "long_text"},
    ],
    "layers": [{"id": "points", "label": "Water points", "geometry": "point", "required": True,
                "columns": ["wp_name", "status"]}],
    "max_bytes": 26214400, "submission": None,
}
LEAD = {"id": "tpl_2", "title": "Annual story", "programme": "Rukato water programme",
        "lead": "Clean Water Trust", "due_at": "", "role": "lead", "story_ready": True}
SUMMARY = ("id", "title", "programme", "lead", "due_at", "role", "status", "story_ready")


ME = {"name": "Tariro M.", "email": "tariro@example.org", "plan": "free", "credits": 5,
      "trial": None, "stories": {"online": 1, "limit": 1}, "features": [],
      "organisations": [{"id": "org_1", "name": "Hope Wells", "role": "partner"}]}


class Refuse(Exception):
    def __init__(self, status, message="", fields=(), **more):
        super().__init__(message)
        self.status = status
        self.body = {"error": {"code": "refused", "message": message, "fields": list(fields),
                               **more}}


class FakeAfina:
    def __init__(self):
        self.requests = []  # (method, path, headers, payload), everything that ever arrived
        self.template = copy.deepcopy(TEMPLATE)
        self.received = []  # submissions, newest last
        self.keys = {}
        self.me = copy.deepcopy(ME)
        self.features = set()  # what this account's plan has
        self.stories = {}  # id: the public record
        self.contents = {}  # id: the last payload
        self.max_bytes = 26214400
        self.theme = {}  # {"info": {...}, "package": bytes}
        self.fail_next = None  # (status, bytes) for the next request
        self.redirect_to = ""
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def _any(self):
                fake._handle(self)

            do_GET = do_POST = _any  # noqa: N815

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def uploads(self):
        return [r for r in self.requests if r[1].endswith("/submissions")]

    def comment(self, body, about=""):
        """The lead asks for changes."""
        self.template["submission"]["status"] = self.template["status"] = "changes_requested"
        self.template["submission"]["comments"].append({
            "id": "c1", "author": "T. Moyo", "body": body, "about": about,
            "created_at": "2026-04-02T08:00:00Z"})

    def _handle(self, handler):
        size = int(handler.headers.get("content-length") or 0)
        raw = handler.rfile.read(size)
        payload = json.loads(raw) if raw else None
        headers = {k.lower(): v for k, v in handler.headers.items()}
        self.requests.append((handler.command, handler.path, headers, payload))
        if self.redirect_to:
            target, self.redirect_to = self.redirect_to, ""
            handler.send_response(302)
            handler.send_header("location", target)
            handler.send_header("content-length", "0")
            handler.end_headers()
            return
        if self.fail_next:
            status, body = self.fail_next
            self.fail_next = None
        else:
            try:
                status, reply = self._route(handler.command, handler.path, headers, payload)
            except Refuse as exc:
                status, reply = exc.status, exc.body
            body = json.dumps(reply).encode()
        handler.send_response(status)
        handler.send_header("content-type", "application/json")
        handler.send_header("content-length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    def _route(self, method, path, headers, payload):
        if (method, path) == ("POST", "/api/auth/code"):
            return 202, {}
        if (method, path) == ("POST", "/api/auth/token"):
            if payload["code"] != CODE:
                raise Refuse(422, "That code is wrong or has expired.")
            return 200, {"token": TOKEN, "expires_at": "2099-01-01T00:00:00Z"}
        if headers.get("authorization") != f"Bearer {TOKEN}":
            raise Refuse(401, "Sign in.")
        if (method, path) == ("POST", "/api/auth/sign-out"):
            return 200, {}
        if (method, path) == ("GET", "/api/me"):
            return 200, self.me
        if path == "/api/links":
            self._need(payload["to"])
            return 200, {"url": f"{self.url}/page/{payload['to']}"}
        if path.startswith("/api/stories"):
            return self._story(method, path, headers, payload)
        if (method, path) == ("GET", "/api/themes"):
            return 200, {"themes": [self.theme["info"]] if self.theme else []}
        if path.startswith("/api/themes/"):
            self._need("premium_theme")
            data = self.theme["package"]
            return 200, {"package": base64.b64encode(data).decode(),
                         "sha256": self.theme.get("sha256") or hashlib.sha256(data).hexdigest()}
        if path == "/api/voice-overs":
            self._need("voice_over")
            return 200, {"mime": "audio/mpeg", "audio": base64.b64encode(b"ID3 test").decode()}
        if (method, path) == ("GET", "/api/reporting/templates"):
            return 200, {"templates": [{k: self.template[k] for k in SUMMARY}, LEAD]}
        if (method, path) == ("GET", "/api/reporting/templates/tpl_1"):
            return 200, self.template
        if (method, path) == ("GET", "/api/reporting/templates/tpl_2/story"):
            return 200, {"url": f"{self.url}/story/abc", "expires_at": "2099-01-01T00:00:00Z"}
        if (method, path) == ("POST", "/api/reporting/templates/tpl_1/submissions"):
            return self._submit(headers["idempotency-key"], payload)
        raise Refuse(404, "Not found.")

    def _need(self, feature, plans=("story_pass", "pro")):
        if feature not in self.features:
            raise Refuse(402, "This needs a paid plan.", code="plan_required", feature=feature,
                         plans=list(plans))

    def _allowed(self, payload, password):
        if not payload["badge"]:
            self._need("no_badge")
        if password:
            self._need("password")

    def _story(self, method, path, headers, payload):
        if path == "/api/stories/check":
            self._allowed(payload, payload["password"])
            return 200, {"max_bytes": self.max_bytes}
        if path == "/api/stories":
            return self._publish(headers["idempotency-key"], payload)
        story_id = path.split("/")[3]
        if story_id not in self.stories:
            raise Refuse(404, "Not found.")
        if path.endswith("/unpublish"):
            del self.stories[story_id]
            return 200, {}
        return 200, self.stories[story_id]

    def _publish(self, key, payload):
        if key in self.keys:
            return 201, self.keys[key]
        self._allowed(payload, payload["password"]["mode"] != "none")
        now = self.stories.get(payload["id"])
        if payload["replaces_version"] != (now or {}).get("version"):
            raise Refuse(409, "Someone published a newer version of this story.")
        mode = payload["password"]["mode"]
        self.contents[payload["id"]] = payload
        self.stories[payload["id"]] = self.keys[key] = {
            "id": payload["id"], "online": True, "url": f"{self.url}/s/{payload['id']}",
            "version": (now or {}).get("version", 0) + 1, "badge": payload["badge"],
            "password_set": mode != "none", "published_at": "2026-12-22T08:00:00Z"}
        return 201, self.stories[payload["id"]]

    def _submit(self, key, payload):
        if key in self.keys:
            return 201, self.keys[key]
        current = self.template["submission"]
        if payload["replaces_version"] != (current or {}).get("version"):
            raise Refuse(409, "Someone sent a newer version of this report.")
        self.received.append(payload)
        self.template["submission"] = self.keys[key] = {
            "id": "sub_1", "version": len(self.received), "status": "submitted",
            "submitted_at": "2026-04-01T08:00:00Z", "values": payload["values"],
            "comments": list((current or {}).get("comments", []))}
        self.template["status"] = "submitted"
        return 201, self.template["submission"]
