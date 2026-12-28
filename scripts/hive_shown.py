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
AROUND = {"del": "~~", "s": "~~", "strike": "~~", "sup": "^", "sub": "_",
          "code": "`"}
LINKED = ("http://", "https://", "mailto:")
IMAGE = "[image]"
FOLDED = ("[folded on the page until clicked]", "[end of the folded part]")
# The page draws these code blocks as a picture. A reader sees the picture,
# not every word of its source.
DRAWN = "[the page draws the next block as a diagram; this is its source]"
DRAWN_LANGS = frozenset({"mermaid"})
DRAWN_FENCE = re.compile(
    r"^(?:[ \t>]|(?:[-*+]|\d+[.)])[ \t])*(?:`{3,}|~{3,})[ \t]*"
    r"(geojson|topojson|stl)(?![\w-])", re.M | re.I)
DRAWN_NOTE = ("[the page draws a {0} block of this text as a map or a model; "
              "a reader does not see its source]")
LANG_CLASS = ("highlight-source-", "highlight-text-")
MAX_INDENT = 12
MAX_NEST = 20  # quotes, folds and links inside each other
TRIES = 3
WAIT = 60


def tidy(text):
    text = "\n".join(line.rstrip(" \t") for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip("\n")


def small_number(value):
    """A list number from an attribute, or None when it is not a plain one."""
    value = value or ""
    return int(value) if value.isascii() and value.isdigit() and len(value) < 10 else None


class Shown(html.parser.HTMLParser):
    """The text a reader of the rendered HTML sees. Attributes are dropped
    (titles, alternative text, data), except a link's address when the link
    has text to click."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.bufs = [[]]   # one per open blockquote or details, innermost last
        self.pre = []      # where each open code block's first fence is
        self.lang = ""
        self.links = []
        self.lists = []    # the next number of each open list; None if bulleted
        self.marker = None  # (buffer, length) just after a list marker
        self.open = []      # per buffer: a details the page shows unfolded
        self.unseen = 0     # open elements the page draws nothing of
        self.deep = 0       # quotes and folds opened past MAX_NEST
        self.marks = []     # where each open mark of AROUND was written
        self.table = 0
        self.cols = 0

    @property
    def out(self):
        return self.bufs[-1]

    def line(self):
        """Start a new line; a table's rows stay next to each other."""
        if not (self.table and self.out and self.out[-1].endswith("\n")):
            self.out.append("\n")

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "rp":
            # A fallback for browsers without ruby text: the page hides it.
            self.unseen += 1
        elif tag in BLOCKS:
            self.unseen = 0  # an <rp> the HTML never closed ends with its line
        if self.unseen:
            return
        if tag in ("blockquote", "details") and len(self.bufs) > MAX_NEST:
            self.deep += 1
            self.line()
        elif tag in ("blockquote", "details"):
            self.bufs.append([])
            self.open.append(tag == "details" and "open" in attrs)
        elif tag in BLOCKS and self.marker != (id(self.out), len(self.out)):
            # A paragraph inside a list item stays on the marker's line.
            self.line()
        if tag in HEADINGS:
            self.out.append(HEADINGS[tag])
        elif tag in ("ul", "ol"):
            start = small_number(attrs.get("start"))
            self.lists.append(
                None if tag == "ul" else 1 if start is None else start)
        elif tag == "li":
            depth = min(max(len(self.lists) - 1, 0), MAX_INDENT)
            number = self.lists[-1] if self.lists else None
            if number is not None:
                given = small_number(attrs.get("value"))
                number = number if given is None else given
                self.lists[-1] = number + 1
            self.out.append("  " * depth
                            + (f"{number}. " if number is not None else "- "))
            self.marker = (id(self.out), len(self.out))
        elif tag == "div" and "highlight" in classes:
            # highlight-source-python, highlight-text-xml: the renderer's
            # own name for the language of the code block that follows.
            named = [c for c in classes if c.startswith(LANG_CLASS)]
            self.lang = re.sub(r"[^\w+#.-]", "",
                               named[0].rsplit("-", 1)[-1]) if named else ""
        elif tag == "pre" and self.pre:
            pass  # a block inside a block is the outer block's text
        elif tag == "pre":
            if self.lang in DRAWN_LANGS:
                self.out.append(f"{DRAWN}\n")
            self.pre.append((id(self.out), len(self.out), self.lang))
            self.out.append("")  # the fence, once the block's text is known
            self.lang = ""
        elif tag == "code" and self.pre:
            pass
        elif tag in AROUND:
            self.marks.append((id(self.out), len(self.out)))
            self.out.append(AROUND[tag])
        elif tag == "a":
            href = "" if "user-mention" in classes else attrs.get("href") or ""
            self.links.append((href, id(self.out), len(self.out))
                              if len(self.links) < MAX_NEST else ("", None, 0))
        elif tag == "img":
            self.out.append(IMAGE)
        elif tag == "input" and attrs.get("type") == "checkbox":
            self.out.append("[x]" if "checked" in attrs else "[ ]")
        elif tag == "br":
            self.out.append("\n")
        elif tag == "table":
            self.table += 1
            self.cols = 0
        elif tag in ("td", "th"):
            self.cols += tag == "th"
            self.out.append("| ")
        elif tag == "hr":
            self.out.append("\n---\n")

    def handle_endtag(self, tag):
        if tag == "rp" and self.unseen:
            self.unseen -= 1
            return
        if tag == "ruby" or tag in BLOCKS:
            self.unseen = 0
        if self.unseen:
            return
        if tag == "pre" and self.pre:
            buf, start, lang = self.pre.pop()
            if buf == id(self.out):
                # A fence longer than any run of backticks in the block, so
                # no line of the block reads as its end.
                runs = re.findall(r"`+", "".join(self.out[start:]))
                fence = "`" * max(3, 1 + max(map(len, runs), default=0))
                self.out[start] = f"{fence}{lang}\n"
                self.out.append(f"\n{fence}\n")
        elif tag == "code" and self.pre:
            pass
        elif tag in AROUND:
            at = self.marks.pop() if self.marks else None
            if at == (id(self.out), len(self.out) - 1):
                self.out.pop()  # an empty element: the page shows nothing
            else:
                self.out.append(AROUND[tag])
        elif tag in ("ul", "ol") and self.lists:
            self.lists.pop()
        elif tag in ("td", "th"):
            self.out.append(" ")
        elif tag == "tr":
            self.out.append("|")
        elif tag == "thead":
            self.line()
            self.out.append("| --- " * max(self.cols, 1) + "|")
            self.cols = 0
        elif tag == "table" and self.table:
            self.table -= 1
        elif tag == "a" and self.links:
            href, buf, start = self.links.pop()
            text = "".join(self.out[start:]) if buf == id(self.out) else ""
            text = hp.without_hidden(text).strip()
            if (text and text != IMAGE and href.lower().startswith(LINKED)
                    and href != text):
                self.out.append(f" ({href})")
        elif tag in ("blockquote", "details") and self.deep:
            self.deep -= 1
        elif tag in ("blockquote", "details") and len(self.bufs) > 1:
            inner = tidy("".join(self.bufs.pop())).strip()
            if self.open.pop():
                pass
            elif tag == "blockquote":
                inner = "\n".join(f"> {line}" if line else ">"
                                  for line in inner.split("\n"))
            else:
                # The folded text can't end its own fold.
                inner = inner.replace(FOLDED[1], f"({FOLDED[1][1:-1]})")
                inner = f"{FOLDED[0]}\n{inner}\n{FOLDED[1]}"
            self.out.append(f"\n{inner}\n")
        if tag in BLOCKS and tag != "li":
            self.line()

    def handle_data(self, data):
        if self.unseen:
            return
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
        for _, start, lang in self.pre:  # a code block it never closed
            if start < len(self.out) and self.out[start] == "":
                self.out[start] = f"```{lang}\n"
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
    why = ""
    for attempt in range(TRIES):
        if attempt:
            time.sleep(5 * attempt)
        try:
            done = subprocess.run(["gh", "api", "markdown", "--input", "-"],
                                  input=request, capture_output=True,
                                  text=True, timeout=WAIT)
        except subprocess.TimeoutExpired:
            why = f"no answer in {WAIT} seconds"
            continue
        if done.returncode == 0:
            _rendered[text] = done.stdout
            return done.stdout
        why = " ".join(re.findall(r"[\w.:()/-]+", done.stderr))[:200]
    print("::error::GitHub's Markdown renderer did not answer, so the text "
          f"could not be read as its page shows it ({why or 'no reason given'}"
          "). Run the job again.")
    raise SystemExit(1)


def shown(text):
    """`text`, a body or a comment, as its page shows it."""
    if not (text or "").strip():
        return ""
    seen = as_shown(fetch_rendered(text))
    drawn = sorted({m.lower() for m in DRAWN_FENCE.findall(text)})
    return "\n\n".join([seen] + [DRAWN_NOTE.format(kind) for kind in drawn])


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
