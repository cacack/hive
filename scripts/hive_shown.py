# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""A text as its page on GitHub shows it.

A person approves an issue by reading its page. Markdown and HTML can hold
text the page shows nothing of: comments, link definitions, attributes,
empty elements. Finding each form by pattern does not work: there are too
many, and the same characters are ordinary inside a code block. So the
Builder, the Inspector and the Judge read each text the way the page shows
it. GitHub's own renderer turns the source into HTML, and this module keeps
what a reader of that HTML sees. What the page hides never reaches them.

Stdlib only.
"""
import html.parser
import re
import subprocess

import hive_planner as hp

BLOCKS = frozenset({
    "p", "div", "section", "blockquote", "ul", "ol", "li", "pre", "table",
    "tr", "details", "summary", "h1", "h2", "h3", "h4", "h5", "h6", "dl",
    "dt", "dd"})
HEADINGS = {f"h{n}": "#" * n + " " for n in range(1, 7)}
LINKED = ("http://", "https://", "mailto:")
IMAGE = "[image]"


class Shown(html.parser.HTMLParser):
    """The text a reader of the rendered HTML sees. Attributes are dropped
    (titles, alternative text, data), except a link's address when the link
    has text to click."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.pre = 0
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in BLOCKS:
            self.out.append("\n")
        if tag in HEADINGS:
            self.out.append(HEADINGS[tag])
        elif tag == "li":
            self.out.append("- ")
        elif tag == "pre":
            self.pre += 1
            self.out.append("```\n")
        elif tag == "code" and not self.pre:
            self.out.append("`")
        elif tag == "a":
            self.links.append((attrs.get("href") or "", len(self.out)))
        elif tag == "img":
            self.out.append(IMAGE)
        elif tag == "input" and attrs.get("type") == "checkbox":
            self.out.append("[x]" if "checked" in attrs else "[ ]")
        elif tag == "br":
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" | ")
        elif tag == "hr":
            self.out.append("\n---\n")

    def handle_endtag(self, tag):
        if tag == "pre" and self.pre:
            self.pre -= 1
            self.out.append("\n```\n")
        elif tag == "code" and not self.pre:
            self.out.append("`")
        elif tag == "a" and self.links:
            href, start = self.links.pop()
            text = "".join(self.out[start:]).strip()
            if (text and text != IMAGE and href.startswith(LINKED)
                    and href not in text):
                self.out.append(f" ({href})")
        if tag in BLOCKS:
            self.out.append("\n")

    def handle_data(self, data):
        # Outside a code block the page folds white space into one space.
        self.out.append(data if self.pre else re.sub(r"\s+", " ", data))

    def text(self):
        text = re.sub(r"[ \t]+\n", "\n", "".join(self.out))
        return re.sub(r"\n{3,}", "\n\n", text).strip()


def as_shown(rendered):
    """The text a reader sees in `rendered`, GitHub's HTML for a text."""
    parser = Shown()
    parser.feed(rendered)
    parser.close()
    return hp.without_hidden(parser.text())


_rendered = {}


def fetch_rendered(text):
    """GitHub's HTML for a Markdown text, as an issue would show it."""
    if text not in _rendered:
        _rendered[text] = subprocess.run(
            ["gh", "api", "markdown", "-f", f"text={text}", "-f", "mode=gfm"],
            check=True, capture_output=True, text=True).stdout
    return _rendered[text]


def shown(text):
    """`text`, a body or a comment, as its page shows it."""
    return as_shown(fetch_rendered(text)) if (text or "").strip() else ""


def show_context(value):
    """A role's context with every body and comment as its page shows it,
    and every title without hidden characters (a title is plain text).
    Changes `value` in place and returns it."""
    if isinstance(value, list):
        for item in value:
            show_context(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key == "body" and isinstance(item, str):
                value[key] = shown(item)
            elif key == "title" and isinstance(item, str):
                value[key] = hp.without_hidden(item)
            elif key == "comments" and isinstance(item, list):
                value[key] = [shown(c) if isinstance(c, str) else show_context(c)
                              for c in item]
            else:
                show_context(item)
    return value
