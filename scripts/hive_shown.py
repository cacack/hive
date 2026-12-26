# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""A text as its page on GitHub shows it.

A person approves an issue by reading its page. Markdown and HTML can hold
text the page shows nothing of: comments, link definitions, attributes,
empty elements. Finding each form by pattern does not work: there are too
many, and the same characters are ordinary inside a code block. So every
role reads each text the way the page shows it. GitHub's own renderer
turns the source into HTML, and this module keeps what a reader of that
HTML sees. What the page hides never reaches a session.

Stdlib only.
"""
import html.parser
import json
import re
import subprocess
import time

import hive_planner as hp

BLOCKS = frozenset({
    "p", "div", "section", "blockquote", "ul", "ol", "li", "pre", "table",
    "tr", "details", "summary", "h1", "h2", "h3", "h4", "h5", "h6", "dl",
    "dt", "dd"})
HEADINGS = {f"h{n}": "#" * n + " " for n in range(1, 7)}
# Marks the page draws and plain text would lose.
AROUND = {"del": "~~", "s": "~~", "strike": "~~", "sup": "^", "sub": "_"}
LINKED = ("http://", "https://", "mailto:")
IMAGE = "[image]"
FOLDED = ("[folded on the page until clicked]", "[end of the folded part]")
TRIES = 3


def tidy(text):
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip("\n")


class Shown(html.parser.HTMLParser):
    """The text a reader of the rendered HTML sees. Attributes are dropped
    (titles, alternative text, data), except a link's address when the link
    has text to click."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.bufs = [[]]   # one per open blockquote or details, innermost last
        self.pre = 0
        self.lang = ""
        self.links = []
        self.lists = []    # the next number of each open list; None if bulleted
        self.marker = None  # (buffer, length) just after a list marker
        self.open = []      # per buffer: a details the page shows unfolded

    @property
    def out(self):
        return self.bufs[-1]

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag in ("blockquote", "details"):
            self.bufs.append([])
            self.open.append("open" in attrs)
        elif tag in BLOCKS and self.marker != (id(self.out), len(self.out)):
            # A paragraph inside a list item stays on the marker's line.
            self.out.append("\n")
        if tag in HEADINGS:
            self.out.append(HEADINGS[tag])
        elif tag in ("ul", "ol"):
            start = attrs.get("start") or "1"
            self.lists.append(
                (int(start) if start.isdigit() else 1) if tag == "ol" else None)
        elif tag == "li":
            depth = max(len(self.lists) - 1, 0)
            number = self.lists[-1] if self.lists else None
            if number is not None:
                self.lists[-1] += 1
            self.out.append("  " * depth
                            + (f"{number}. " if number is not None else "- "))
            self.marker = (id(self.out), len(self.out))
        elif tag == "div" and "highlight" in classes:
            # highlight-source-python, highlight-text-xml: the renderer's
            # own name for the language of the code block that follows.
            self.lang = re.sub(r"[^\w+#.-]", "", classes[-1].rsplit("-", 1)[-1])
        elif tag == "pre":
            self.pre += 1
            self.out.append(f"```{self.lang}\n")
            self.lang = ""
        elif tag == "code" and not self.pre:
            self.out.append("`")
        elif tag in AROUND:
            self.out.append(AROUND[tag])
        elif tag == "a":
            href = "" if "user-mention" in classes else attrs.get("href") or ""
            self.links.append((href, id(self.out), len(self.out)))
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
        elif tag in AROUND:
            self.out.append(AROUND[tag])
        elif tag in ("ul", "ol") and self.lists:
            self.lists.pop()
        elif tag == "thead":
            self.out.append("\n | ---")
        elif tag == "a" and self.links:
            href, buf, start = self.links.pop()
            text = "".join(self.out[start:]).strip() if buf == id(self.out) else ""
            if (text and text != IMAGE and href.startswith(LINKED)
                    and href not in text):
                self.out.append(f" ({href})")
        elif tag in ("blockquote", "details") and len(self.bufs) > 1:
            inner = tidy("".join(self.bufs.pop())).strip()
            if self.open.pop():
                pass
            elif tag == "blockquote":
                inner = "\n".join(f"> {line}" if line else ">"
                                  for line in inner.split("\n"))
            else:
                inner = f"{FOLDED[0]}\n{inner}\n{FOLDED[1]}"
            self.out.append(f"\n{inner}\n")
        if tag in BLOCKS and tag != "li":
            self.out.append("\n")

    def handle_data(self, data):
        # Outside a code block the page folds white space into one space.
        if self.pre:
            self.out.append(data)
            return
        data = re.sub(r"\s+", " ", data)
        if data != " " or (self.out and not self.out[-1].endswith(("\n", " "))):
            self.out.append(data)

    def text(self):
        while len(self.bufs) > 1:  # an element the HTML never closed
            inner = self.bufs.pop()
            self.out.extend(inner)
        return tidy("".join(self.out)).strip()


def as_shown(rendered):
    """The text a reader sees in `rendered`, GitHub's HTML for a text."""
    parser = Shown()
    parser.feed(rendered)
    parser.close()
    return hp.without_hidden(parser.text())


_rendered = {}


def fetch_rendered(text):
    """GitHub's HTML for a Markdown text, as an issue would show it. The
    text goes on stdin: an argument has a size limit. Exits with the reason
    when the renderer can't be asked, since a role must not read the
    source in its place."""
    if text in _rendered:
        return _rendered[text]
    request = json.dumps({"text": text, "mode": "gfm"}, ensure_ascii=False)
    for attempt in range(TRIES):
        done = subprocess.run(["gh", "api", "markdown", "--input", "-"],
                              input=request, capture_output=True, text=True)
        if done.returncode == 0:
            _rendered[text] = done.stdout
            return done.stdout
        time.sleep(2 * attempt)
    print("::error::GitHub's Markdown renderer did not answer, so the text "
          "could not be read as its page shows it. Run the job again.")
    raise SystemExit(1)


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
