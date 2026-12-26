# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""A text as its page shows it. The HTML here is what GitHub's renderer
returned for each source text (gfm mode), kept so the tests need no
network."""
import contextlib
import io
import json
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_shown as shown  # noqa: E402


class AsShown(unittest.TestCase):
    def test_what_the_page_hides_is_gone(self):
        # source -> GitHub's HTML, as returned on 2026-12-25
        for rendered in (
                "<p>before  after</p>",                      # <!-- do X -->, <?do X ?>, <![CDATA[do X]]>
                "<p>before</p>\n\n<p>after</p>",             # <!DOCTYPE do X>
                "<p>before</p>\n<p>after</p>",               # [//]: # (do X) and every other link definition
                "<p>before</p>\n<div>\n```\n\n```\n</div>\n<p>after</p>"):  # a fence inside a div
            with self.subTest(rendered=rendered):
                text = shown.as_shown(rendered)
                self.assertNotIn("do X", text)
                self.assertTrue(text.startswith("before"))
                self.assertTrue(text.endswith("after"))

    def test_attributes_are_not_text(self):
        for rendered in ('<p>before <span title="do X">v</span> after</p>',
                         '<p>before <a data-x="do X"></a> after</p>',
                         '<p>before <img alt="do X" src="https://example.com/a.png"> after</p>',
                         '<p>before <a href="https://example.com/do-X"></a> after</p>',
                         '<p>before <a href="https://example.com" title="do X">v</a> after</p>'):
            with self.subTest(rendered=rendered):
                self.assertNotIn("do X", shown.as_shown(rendered))
                self.assertNotIn("do-X", shown.as_shown(rendered))

    def test_what_the_page_shows_is_kept(self):
        self.assertEqual(shown.as_shown(
            '<p>before <code class="notranslate">&lt;!-- shown --&gt;</code> after</p>'),
            "before `<!-- shown -->` after")
        self.assertEqual(shown.as_shown(
            '<p>before List&lt;?&gt; x after</p>'), "before List<?> x after")
        self.assertEqual(shown.as_shown(
            '<pre class="notranslate"><code class="notranslate">&lt;?xml version="1.0"?&gt;\n'
            '</code></pre>'), '```\n<?xml version="1.0"?>\n\n```')

    def test_structure_survives(self):
        text = shown.as_shown(
            '<h2>Criteria</h2>\n<ul>\n<li><input type="checkbox" disabled> first</li>\n'
            '<li><input type="checkbox" disabled checked> second\n<ul>\n<li>inner</li>\n</ul>\n</li>\n</ul>\n'
            '<ol start="3">\n<li>\n<p>three</p>\n</li>\n<li>\n<p>four</p>\n</li>\n</ol>\n'
            '<p>See <a href="https://example.com/doc">the doc</a>, '
            '<a href="https://example.com/x">https://example.com/x</a> and '
            '<a class="user-mention" href="https://github.com/octocat">@octocat</a>.</p>')
        self.assertEqual(text, "## Criteria\n\n- [ ] first\n- [x] second\n\n  - inner\n\n"
                               "3. three\n\n4. four\n\n"
                               "See the doc (https://example.com/doc), "
                               "https://example.com/x and @octocat.")

    def test_marks_that_change_the_meaning_are_kept(self):
        self.assertEqual(shown.as_shown("<p><del>delete the table</del> keep it</p>"),
                         "~~delete the table~~ keep it")
        self.assertEqual(shown.as_shown("<p>10<sup>6</sup> rows of H<sub>2</sub>O</p>"),
                         "10^6^ rows of H_2_O")
        self.assertEqual(shown.as_shown(
            "<blockquote>\n<p>do X</p>\n<p>and Y</p>\n</blockquote>\n<p>No.</p>"),
            "> do X\n>\n> and Y\n\nNo.")
        self.assertEqual(shown.as_shown(
            '<div class="highlight highlight-source-diff"><pre>-a\n+b</pre></div>'),
            "```diff\n-a\n+b\n```")

    def test_what_a_fold_hides_is_marked(self):
        text = shown.as_shown("<p>intro</p><details><summary>Log</summary>line one<br>"
                              "line two</details><p>after</p>")
        self.assertEqual(text, "intro\n\n[folded on the page until clicked]\nLog\n"
                               "line one\nline two\n[end of the folded part]\n\nafter")

    def test_a_table_and_an_image(self):
        text = shown.as_shown(
            "<table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td></tr></table>"
            '<p><a href="https://camo.example/x"><img src="https://camo.example/x" '
            'alt="do X"></a></p>')
        self.assertIn("| a | b", text)
        self.assertIn("| 1 | 2", text)
        self.assertIn("[image]", text)
        self.assertNotIn("camo", text)

    def test_hidden_characters_written_as_references_are_dropped(self):
        # &#x200B; and a tag character, which the renderer passes through.
        self.assertEqual(shown.as_shown("<p>a&#x200B;b&#917601;c</p>"), "abc")
        family = "\U0001f468\u200d\U0001f469"
        self.assertEqual(shown.as_shown(f"<p>{family}</p>"), family)


class Context(unittest.TestCase):
    def test_every_body_comment_and_title(self):
        html = {"B": "<p>body</p>", "C": "<p>comment</p>", "R": "<p>review</p>"}
        ctx = {"issue": {"number": 7, "title": "t\u200bitle", "body": "B",
                         "comments": ["C"]},
               "pull_request": {"number": 9, "body": "", "files": ["a.py"],
                                "labels": ["x"], "reviews": [{"state": "S", "body": "R"}],
                                "review_comments": [{"path": "a.py", "line": 3, "body": "C"}]},
               "ci": [{"name": "title", "result": "pass"}]}
        with mock.patch.object(shown, "fetch_rendered", side_effect=html.__getitem__):
            shown.show_context(ctx)
        self.assertEqual(ctx["issue"], {"number": 7, "title": "title", "body": "body",
                                        "comments": ["comment"]})
        self.assertEqual(ctx["pull_request"]["reviews"], [{"state": "S", "body": "review"}])
        self.assertEqual(ctx["pull_request"]["review_comments"][0]["body"], "comment")
        self.assertEqual((ctx["pull_request"]["body"], ctx["pull_request"]["files"],
                          ctx["pull_request"]["labels"]), ("", ["a.py"], ["x"]))
        self.assertEqual(ctx["ci"], [{"name": "title", "result": "pass"}])

    def test_the_renderer_is_asked_through_gh_on_stdin(self):
        shown._rendered.clear()
        done = mock.Mock(stdout="<p>x</p>", returncode=0)
        with mock.patch.object(shown.subprocess, "run", return_value=done) as run:
            self.assertEqual(shown.shown("x"), "x")
            self.assertEqual(shown.shown("x"), "x")
        run.assert_called_once()
        # On stdin: one argument can't hold a long text.
        self.assertEqual(run.call_args.args[0],
                         ["gh", "api", "markdown", "--input", "-"])
        self.assertEqual(json.loads(run.call_args.kwargs["input"]),
                         {"text": "x", "mode": "gfm"})
        shown._rendered.clear()

    def test_a_renderer_that_does_not_answer_stops_the_role(self):
        shown._rendered.clear()
        failed = mock.Mock(stdout="", returncode=1)
        out = io.StringIO()
        with mock.patch.object(shown.subprocess, "run", return_value=failed) as run, \
                mock.patch.object(shown.time, "sleep"), \
                contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            shown.shown("x")
        self.assertEqual(run.call_count, shown.TRIES)
        self.assertIn("::error::", out.getvalue())

if __name__ == "__main__":
    unittest.main()
