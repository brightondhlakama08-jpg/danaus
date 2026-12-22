# SPDX-License-Identifier: GPL-2.0-or-later
"""Allow-list HTML sanitiser for all text that reaches an export.

Uses only the standard library. Anything not on the allow-list is dropped:
unknown tags keep their text, and script-like tags lose their content too.
It also turns the styled spans that Qt's rich text editor writes into plain
strong and em tags.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

ALLOWED_TAGS = {"h2", "h3", "h4", "p", "strong", "em", "a", "ul", "ol", "li", "br"}
VOID_TAGS = {"br"}
RENAMES = {"b": "strong", "i": "em", "h1": "h2", "h5": "h4", "h6": "h4"}
# Their content is code or metadata, never story text.
DROP_CONTENT = {"script", "style", "iframe", "object", "embed", "svg", "math", "template", "head",
                "title", "textarea", "noscript", "frameset", "applet"}
SAFE_SCHEMES = {"http", "https", "mailto"}
DROPPED_LINK = "dropped-link"

_CONTROL = re.compile(r"[\x00-\x20\x7f-\x9f]+")
_BOLD = re.compile(r"font-weight\s*:\s*(bold|[6-9]\d\d)", re.I)
_ITALIC = re.compile(r"font-style\s*:\s*italic", re.I)


def safe_url(url: str) -> str:
    """Return the URL if its scheme is allowed, otherwise an empty string."""
    # Browsers ignore control characters inside a scheme, so "java\tscript:" still runs.
    compact = _CONTROL.sub("", html.unescape(url or ""))
    if not compact:
        return ""
    try:
        parts = urlsplit(compact)
    except ValueError:
        return ""
    if parts.scheme.lower() not in SAFE_SCHEMES:
        return ""
    if parts.scheme.lower() != "mailto" and not parts.netloc:
        return ""
    return compact


class _Cleaner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.stack = []  # output tags still open
        self.spans = []  # for each open span, the tags it opened
        self.dropping = None  # the DROP_CONTENT tag we are inside
        self.drop_depth = 0

    def handle_starttag(self, tag, attrs):
        if self.dropping:
            if tag == self.dropping:
                self.drop_depth += 1
            return
        if tag in DROP_CONTENT:
            self.dropping, self.drop_depth = tag, 1
            return
        attrs = dict(attrs)
        if tag == "span":
            style = attrs.get("style") or ""
            opened = []
            if _BOLD.search(style):
                opened.append("strong")
            if _ITALIC.search(style):
                opened.append("em")
            for name in opened:
                self._open(name)
            self.spans.append(opened)
            return
        tag = RENAMES.get(tag, tag)
        if tag not in ALLOWED_TAGS:
            return
        if tag == "a":
            href = safe_url(attrs.get("href") or "")
            if not href:
                self.stack.append(DROPPED_LINK)  # keep the text; no link
                return
            self.out.append(f'<a href="{html.escape(href, quote=True)}" rel="noopener noreferrer">')
            self.stack.append("a")
            return
        if tag in VOID_TAGS:
            self.out.append(f"<{tag}>")
            return
        self._open(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def _open(self, tag):
        self.out.append(f"<{tag}>")
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if self.dropping:
            if tag == self.dropping:
                self.drop_depth -= 1
                if self.drop_depth == 0:
                    self.dropping = None
            return
        if tag == "span":
            if self.spans:
                for name in reversed(self.spans.pop()):
                    self._close(name)
            return
        tag = RENAMES.get(tag, tag)
        if tag == "a":
            for i in range(len(self.stack) - 1, -1, -1):
                if self.stack[i] == DROPPED_LINK:
                    del self.stack[i]
                    return
                if self.stack[i] == "a":
                    break
        if tag in ALLOWED_TAGS and tag not in VOID_TAGS:
            self._close(tag)

    def _close(self, tag):
        if tag not in self.stack:
            return
        while self.stack:
            name = self.stack.pop()
            if name != DROPPED_LINK:
                self.out.append(f"</{name}>")
            if name == tag:
                break

    def handle_data(self, data):
        if not self.dropping:
            self.out.append(html.escape(data, quote=False))

    def result(self) -> str:
        while self.stack:
            name = self.stack.pop()
            if name != DROPPED_LINK:
                self.out.append(f"</{name}>")
        return "".join(self.out)


def clean_html(text: str) -> str:
    """Sanitise an HTML fragment down to the allow-list."""
    if not text:
        return ""
    # Qt's toHtml() wraps everything in a full document; keep only the body.
    match = re.search(r"<body[^>]*>(.*)</body>", text, re.I | re.S)
    if match:
        text = match.group(1)
    parser = _Cleaner()
    parser.feed(text)
    parser.close()
    out = parser.result()
    out = re.sub(r"<p>\s*(<br>)?\s*</p>", "", out)
    return out.strip()


def plain_text(text: str) -> str:
    """Escape text for use as plain text inside HTML."""
    return html.escape(text or "", quote=True)
