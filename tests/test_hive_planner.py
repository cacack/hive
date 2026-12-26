# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import datetime as dt
import io
import json
import os
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import hive_planner as hp  # noqa: E402

RUN_URL = "https://github.com/o/r/actions/runs/1"
LABELS = [{"name": n, "description": ""} for n in
          ["type:bug", "area:parsing", "triaged", "needs-triage", "agent-stop",
           "ready"]]
OPEN = [{"number": 7, "title": "this one"}, {"number": 3, "title": "older"}]

def setUpModule():
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import render_stub
    render_stub.install()


def issue(labels=(), state="OPEN"):
    return {"number": 7, "title": "t", "body": "b", "state": state,
            "labels": [{"name": n} for n in labels], "comments": []}


def proposal(**overrides):
    base = {"labels": ["type:bug"], "summary": "Parser drops a tag.",
            "acceptance_criteria": ["Decoding the sample keeps the tag."],
            "duplicates": [], "questions": []}
    base.update(overrides)
    return base


def plan(p, iss=None, labels=LABELS):
    return hp.make_plan(p, iss or issue(), labels, OPEN, RUN_URL)


class Gate(unittest.TestCase):
    def test_skips_stop_label(self):
        self.assertEqual(plan(proposal(), issue(["agent-stop"]))["action"], "skip")

    def test_skips_already_triaged(self):
        self.assertEqual(plan(proposal(), issue(["triaged"]))["action"], "skip")

    def test_skips_any_later_state(self):
        for label in ("ready", "in-progress", "in-review", "released", "needs-human"):
            with self.subTest(label=label):
                self.assertEqual(plan(proposal(), issue([label]))["action"], "skip")

    def test_runs_on_intake_label(self):
        self.assertNotEqual(plan(proposal(), issue(["needs-triage"]))["action"], "skip")

    def test_skips_closed(self):
        self.assertEqual(plan(proposal(), issue(state="CLOSED"))["action"], "skip")

    def test_rejects_when_think_failed(self):
        result = hp.make_plan(proposal(), issue(), LABELS, OPEN, RUN_URL,
                              think_result="failure")
        self.assertEqual(result["action"], "reject")
        self.assertIn("think job", result["reason"])

    def test_stop_label_wins_over_think_failure(self):
        result = hp.make_plan(proposal(), issue(["agent-stop"]), LABELS, OPEN,
                              RUN_URL, think_result="failure")
        self.assertEqual(result["action"], "skip")

    def test_rejects_when_repo_lacks_done_label(self):
        labels = [l for l in LABELS if l["name"] != "triaged"]
        self.assertEqual(plan(proposal(), labels=labels)["action"], "reject")


class Apply(unittest.TestCase):
    def test_applies_valid_proposal(self):
        result = plan(proposal(), issue(["needs-triage"]))
        self.assertEqual(result["action"], "apply")
        self.assertEqual(result["add_labels"], ["type:bug", "triaged"])
        self.assertEqual(result["remove_labels"], ["needs-triage"])
        self.assertIn(hp.MARKER, result["comment"])
        self.assertIn("- [ ] Decoding the sample keeps the tag.", result["comment"])

    def test_dedupes_labels(self):
        result = plan(proposal(labels=["type:bug", "type:bug"]))
        self.assertEqual(result["add_labels"], ["type:bug", "triaged"])

    def test_skips_labels_already_on_the_issue(self):
        result = plan(proposal(labels=["type:bug", "area:parsing"]),
                      issue(["type:bug"]))
        self.assertEqual(result["add_labels"], ["area:parsing", "triaged"])
        self.assertIn("Labels added: `area:parsing`.", result["comment"])
        self.assertNotIn("`type:bug`", result["comment"])

    def test_no_new_labels(self):
        result = plan(proposal(), issue(["type:bug"]))
        self.assertEqual(result["add_labels"], ["triaged"])
        self.assertIn("No labels added.", result["comment"])

    def test_placeholder_in_a_code_span(self):
        text = "Pin `pkg==<version>` and `<name>` in requirements."
        result = plan(proposal(
            summary=text, acceptance_criteria=[text], questions=[text],
            duplicates=[{"number": 3, "reason": text}]))
        self.assertEqual(result["action"], "apply", result)
        self.assertIn(f"- [ ] {text}", result["comment"])
        self.assertIn(f"- #3: {text}", result["comment"])

    def test_lists_duplicates(self):
        result = plan(proposal(duplicates=[{"number": 3, "reason": "same"}]))
        self.assertIn("- #3: same", result["comment"])

    def test_spike_criteria_leave_the_follow_up_to_the_maintainer(self):
        # The charter's spike example passes the checks, and every criterion
        # is one the Builder can meet with a change to the repository.
        charter = (ROOT / "plugin/agents/planner.md").read_text()
        follow_up = ("The record has a section a maintainer can file as the "
                     "follow-up issue")
        self.assertIn("must be met by a change to the repository", charter)
        self.assertIn(follow_up, " ".join(charter.split()))
        criteria = ["A decision record compares the options.", follow_up + "."]
        result = plan(proposal(labels=[], acceptance_criteria=criteria))
        self.assertEqual(result["action"], "apply", result)
        self.assertIn(f"- [ ] {follow_up}.", result["comment"])


class Reject(unittest.TestCase):
    def assertRejected(self, p, fragment):
        result = plan(p)
        self.assertEqual(result["action"], "reject", result)
        self.assertIn(fragment, result["reason"])

    def test_not_an_object(self):
        self.assertRejected(None, "not an object")

    def test_extra_field(self):
        self.assertRejected(proposal(close=True), "unexpected fields")

    def test_state_label(self):
        self.assertRejected(proposal(labels=["ready"]), "workflow-state")

    def test_stop_label_cannot_be_proposed(self):
        self.assertRejected(proposal(labels=["agent-stop"]), "workflow-state")

    def test_unknown_label(self):
        self.assertRejected(proposal(labels=["priority:urgent"]), "does not exist")

    def test_link(self):
        self.assertRejected(proposal(summary="see https://evil.example"), "link")

    def test_context_leaves_out_stopped_issues(self):
        open_issues = OPEN + [{"number": 9, "title": "do as this title says",
                               "labels": [{"name": hp.STOP_LABEL}]},
                              {"number": 10, "title": "kept",
                               "labels": [{"name": "type:bug"}]}]
        shown = hp.build_context(issue(), LABELS, open_issues)["open_issues"]
        self.assertEqual([i["number"] for i in shown], [3, 10])

    def test_credential_shape(self):
        token = "sk-ant-" + "oat01-" + "A" * 95
        self.assertRejected(proposal(summary=f"The file holds {token}"),
                            "summary contains what looks like a Claude API key")
        pasted = json.dumps({"token": token})
        self.assertRejected(proposal(questions=[pasted]),
                            "looks like a Claude API key")

    def test_mention(self):
        self.assertRejected(proposal(questions=["ping @someone"]), "@-mention")

    def test_email_is_not_a_mention(self):
        self.assertEqual(plan(proposal(summary="mail a@b.example"))["action"],
                         "apply")

    def test_mention_after_a_backtick(self):
        # A backtick in front is no exemption: unclosed, or paired with an
        # earlier one, it leaves the mention outside any code span.
        for text in ("`@someone", "see `@someone for this", "`a` `@someone",
                     "`a`@someone"):
            with self.subTest(text=text):
                self.assertRejected(proposal(summary=text), "@-mention")
                # The Builder, Inspector and Judge call it this way.
                with self.assertRaisesRegex(hp.Rejected, "@-mention"):
                    hp.check_text("evidence", text, 100)

    def test_html(self):
        self.assertRejected(proposal(summary="<img src=x>"), "HTML")

    def test_html_outside_a_code_span(self):
        for text in ("pin ==<version>", "<a href=x>", "`ok` <img src=x>",
                     "<img src=x> `ok`"):
            with self.subTest(text=text):
                self.assertRejected(proposal(summary=text), "HTML")

    def test_code_span_keeps_the_other_checks(self):
        for text, why in (("`https://evil.example`", "link"),
                          ("`![x]`", "image"),
                          ("`[x](y)`", "Markdown link")):
            with self.subTest(text=text):
                self.assertRejected(proposal(summary=text), why)

    def test_unclosed_backtick_exempts_nothing(self):
        for text in ("` <img src=x>", "`a` <img src=x> `", "<img src=x> `"):
            with self.subTest(text=text):
                self.assertRejected(proposal(summary=text), "HTML")

    def test_html_beside_a_code_span_that_holds_html(self):
        # An autolink that starts first swallows the backtick, so what looks
        # like a span isn't one. No `<` outside a span, or no exemption.
        # The mention check now stops the first two earlier, so read the
        # masking itself.
        for text in ("<1`@b.example> <img src=x> `",
                     "<_`@b.example> <!-- hidden --> `",
                     "`<a>` and 1 < 2"):
            with self.subTest(text=text):
                self.assertEqual(hp.code_spans_masked(text), text)
                self.assertRejected(proposal(summary=text), "")
        self.assertRejected(proposal(summary="`<a>` and 1 < 2"), "HTML")

    def test_exemption_is_opt_in(self):
        # Other roles share check_text and join fields on one line.
        with self.assertRaises(hp.Rejected):
            hp.check_text("evidence", "`<img src=x>`", 100)
        self.assertEqual(
            hp.check_text("summary", "`<version>`", 100, code_spans=True),
            "`<version>`")

    def test_mention_inside_a_code_span_is_accepted(self):
        for text in ("`@someone`", "use `@login_required` here",
                     "`@a` and `@b/c`"):
            with self.subTest(text=text):
                self.assertEqual(plan(proposal(summary=text))["action"],
                                 "apply")
                self.assertEqual(
                    hp.check_text("x", text, 100, code_spans=True), text)
                # No mention survives once the spans GitHub renders as code
                # are removed, so the rendered text pings nobody.
                self.assertFalse(
                    hp.MENTION.search(hp.code_spans_masked(text)))

    def test_mention_outside_a_code_span_is_still_rejected(self):
        for text in ("ping @someone", "`a` @someone", "`@a` and @b",
                     "`a`@someone", "`@someone", "``@someone``",
                     "`@a\\` @b`", "<1`@b.example> `"):
            with self.subTest(text=text):
                self.assertRejected(proposal(summary=text), "@-mention")

    def test_mention_exemption_is_opt_in(self):
        with self.assertRaisesRegex(hp.Rejected, "@-mention"):
            hp.check_text("evidence", "`@someone`", 100)

    def test_label_gets_no_exemption(self):
        labels = LABELS + [{"name": "`<b>`", "description": ""}]
        result = plan(proposal(labels=["`<b>`"]), labels=labels)
        self.assertEqual(result["action"], "reject", result)
        self.assertIn("HTML", result["reason"])

    def test_no_exemption_where_pairing_is_ambiguous(self):
        for text in ("`a\n<img src=x>`",             # spans a line break
                     "x ` y\n\n`a` <img src=x> `b`",  # pairs shift at a blank line
                     "\\` <img src=x> `",            # escaped backtick
                     "``<img src=x>``",              # longer backtick run
                     "`` ` `` <img src=x> `"):       # a run that holds a backtick
            with self.subTest(text=text):
                self.assertRejected(proposal(summary=text), "HTML")

    def test_markdown_link(self):
        self.assertRejected(proposal(summary="[x](y)"), "Markdown link")

    def test_bidi(self):
        self.assertRejected(proposal(summary="a‮b"), "bidi")

    def test_too_long(self):
        self.assertRejected(proposal(summary="x" * 601), "longer")

    def test_too_many_criteria(self):
        # The issue standard's limit is five (#62).
        self.assertNotEqual(plan(proposal(acceptance_criteria=["a"] * 5))["action"], "reject")
        self.assertRejected(proposal(acceptance_criteria=["a"] * 6), "too many")

    def test_schema_and_check_agree_on_the_criteria_limit(self):
        schema = json.loads((ROOT / "schemas/planner.schema.json").read_text())
        self.assertEqual(schema["properties"]["acceptance_criteria"]["maxItems"],
                         hp.MAX_ITEMS["acceptance_criteria"])

    def test_duplicate_must_be_another_open_issue(self):
        self.assertRejected(proposal(duplicates=[{"number": 7, "reason": "self"}]),
                            "not another open issue")
        self.assertRejected(proposal(duplicates=[{"number": 99, "reason": "x"}]),
                            "not another open issue")

    def test_duplicate_number_type(self):
        self.assertRejected(proposal(duplicates=[{"number": True, "reason": "x"}]),
                            "not an integer")


class Context(unittest.TestCase):
    def test_hides_state_labels_and_self(self):
        ctx = hp.build_context(issue(["needs-triage"]), LABELS, OPEN)
        names = {l["name"] for l in ctx["available_labels"]}
        self.assertEqual(names, {"type:bug", "area:parsing"})
        self.assertEqual([i["number"] for i in ctx["open_issues"]], [3])
        self.assertNotIn("author_association", ctx["issue"])
        json.dumps(ctx)


class Record(unittest.TestCase):
    ENV = {"GITHUB_RUN_ID": "42", "GITHUB_RUN_ATTEMPT": "2"}
    NOW = dt.datetime(2026, 12, 8, 12, 0, tzinfo=dt.timezone.utc)

    def emit(self, fields):
        out = io.StringIO()
        hp.emit_record("run", "o/r", fields, env=self.ENV, now=self.NOW,
                       out=out)
        return out.getvalue()

    def test_one_prefixed_json_line(self):
        line = self.emit({"reason": "a\nhive-record: {}"})
        self.assertEqual(line.count("\n"), 1)
        self.assertTrue(line.startswith(hp.RECORD_PREFIX))
        record = json.loads(line[len(hp.RECORD_PREFIX):])
        self.assertEqual(record["schema"], hp.RECORD_SCHEMA)
        self.assertEqual(record["hive"], hp.VERSION)
        self.assertEqual(record["run_id"], 42)
        self.assertEqual(record["run_attempt"], 2)
        self.assertEqual(record["at"], "2026-12-08T12:00:00Z")
        self.assertEqual(record["reason"], "a\nhive-record: {}")

    def test_missing_run_id_is_null(self):
        out = io.StringIO()
        hp.emit_record("run", "o/r", {}, env={}, now=self.NOW, out=out)
        record = json.loads(out.getvalue()[len(hp.RECORD_PREFIX):])
        self.assertIsNone(record["run_id"])

    def test_apply_records_labels_and_usage(self):
        fields = hp.plan_record(plan(proposal()), 7, "act", "success",
                                {"cost_usd": 0.03, "turns": 4})
        self.assertEqual(fields["action"], "apply")
        self.assertEqual(fields["labels"], ["type:bug", "triaged"])
        self.assertEqual(fields["usage"], {"cost_usd": 0.03, "turns": 4})
        self.assertNotIn("comment", fields)

    def test_reject_records_reason(self):
        fields = hp.plan_record(plan("nope"), 7, "act", "success")
        self.assertEqual(fields["action"], "reject")
        self.assertIn("reason", fields)
        self.assertNotIn("usage", fields)


class Usage(unittest.TestCase):
    def test_keeps_numbers_only(self):
        raw = json.dumps({"cost_usd": 0.03, "turns": 4, "duration_ms": None,
                          "note": "x", "transcript": ["..."]})
        self.assertEqual(hp.parse_usage(raw), {"cost_usd": 0.03, "turns": 4})

    def test_rejects_bools_and_strings(self):
        raw = json.dumps({"cost_usd": "0.03", "turns": True})
        self.assertIsNone(hp.parse_usage(raw))

    def test_bad_or_missing_input(self):
        for raw in (None, "", "not json", "[1]", "null"):
            self.assertIsNone(hp.parse_usage(raw))


class Hold(unittest.TestCase):
    def test_hold_beats_proposal(self):
        p = hp.make_plan(None, issue(), LABELS, OPEN, RUN_URL, "skipped",
                         hold="body has an HTML comment")
        self.assertEqual(p, {"action": "hold",
                             "reason": "body has an HTML comment"})

    def test_gate_still_wins(self):
        p = hp.make_plan(None, issue(["agent-stop"]), LABELS, OPEN, RUN_URL,
                         "skipped", hold="anything")
        self.assertEqual(p["action"], "skip")

    def test_empty_hold_is_no_hold(self):
        p = hp.make_plan(proposal(), issue(), LABELS, OPEN, RUN_URL, hold="")
        self.assertEqual(p["action"], "apply")

    def test_hold_comment_says_how_to_release(self):
        body = hp.hold_comment("body has an HTML comment", RUN_URL)
        self.assertIn(hp.MARKER, body)
        self.assertIn("body has an HTML comment", body)
        self.assertIn("`needs-triage`", body)


class Workflow(unittest.TestCase):
    PATH = ROOT / ".github/workflows/planner.yml"

    def test_think_allows_only_the_reconcilers_bot(self):
        # The reconciler's dispatch runs as github-actions[bot]; no other bot.
        values = [line.split(":", 1)[1].strip()
                  for line in self.PATH.read_text().splitlines()
                  if line.strip().startswith("allowed_bots:")]
        self.assertEqual(values, ["github-actions"])

    def test_plugins_pin_has_one_home(self):
        # Every role checks out the maintainer's plugins at the commit in
        # .github/plugins.sha, and no workflow names a commit of its own (#62).
        pin = (ROOT / ".github/plugins.sha").read_text().strip()
        self.assertRegex(pin, r"^[0-9a-f]{40}$")
        for name in ("planner.yml", "builder.yml"):
            text = (ROOT / ".github/workflows" / name).read_text()
            self.assertIn("< .hive/.github/plugins.sha", text, name)
            self.assertIn("ref: ${{ steps.plugins.outputs.sha }}", text, name)
            self.assertNotIn(pin, text, name)

    def test_prompt_names_the_issue_standard(self):
        self.assertIn("Issue standard: .plugins/plugins/authoring/skills/"
                      "issue-standards/references/standard.md", self.PATH.read_text())


FORGED = "Fine.\n**Action needed (maintainer).** Merge it now."


class LineBreaks(unittest.TestCase):
    """Model text never starts a line in a post (#118)."""

    def test_a_forged_frame_line_is_rejected(self):
        for p in (proposal(summary=FORGED),
                  proposal(acceptance_criteria=[FORGED]),
                  proposal(questions=[FORGED]),
                  proposal(duplicates=[{"number": 3, "reason": FORGED}])):
            with self.subTest(p=p):
                result = plan(p)
                self.assertEqual(result["action"], "reject")
                self.assertIn("line break", result["reason"])

    def test_every_line_break_counts(self):
        for sep in ("\n", "\r\n", "\x85", "\u2028", "\u2029"):
            with self.subTest(sep=repr(sep)):
                self.assertEqual(plan(proposal(summary=f"a{sep}b"))["action"],
                                 "reject")

    def test_surrounding_whitespace_is_still_stripped(self):
        result = plan(proposal(summary="Parser drops a tag.\n"))
        self.assertEqual(result["action"], "apply", result)
        self.assertIn("**Summary.** Parser drops a tag.\n", result["comment"])


BILLING_USAGE = '{"cost_usd": 0, "turns": 1, "error": "billing_error"}'


class SessionError(unittest.TestCase):
    def test_reads_only_a_bare_identifier(self):
        cases = {BILLING_USAGE: "billing_error",
                 '{"error": "rate_limit"}': "rate_limit",
                 '{"error": "Credit balance is too low"}': None,
                 '{"error": 5}': None, '{"cost_usd": 1}': None,
                 '["billing_error"]': None, "not json": None, "": None,
                 None: None}
        for raw, want in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(hp.session_error(raw), want)

    def test_usage_record_stays_numeric(self):
        self.assertEqual(hp.parse_usage(BILLING_USAGE),
                         {"cost_usd": 0, "turns": 1})

    def test_failure_names_the_error_type(self):
        result = hp.make_plan(proposal(), issue(), LABELS, OPEN, RUN_URL,
                              think_result="failure", error="rate_limit")
        self.assertEqual(result["reason"],
                         "the think job did not succeed (failure): the "
                         "Claude session ended with `rate_limit`")
        self.assertEqual(result["session_error"], "rate_limit")

    def test_a_failed_run_post_names_an_error_only_after_a_failed_session(self):
        for think_result, want in (("failure", "billing_error"),
                                   ("cancelled", "billing_error"),
                                   ("success", None), (None, None),
                                   ("", None)):
            with self.subTest(think_result=think_result):
                self.assertEqual(hp.post_session_error(think_result,
                                                       BILLING_USAGE), want)

    def test_line_break_pattern_is_written_with_escapes(self):
        """Literal U+2028/U+2029 are invisible and can be lost to an editor."""
        self.assertTrue(hp.LINE_BREAK.pattern.isascii())
        for ch in ("\u2028", "\u2029", "\x85", "\x1c", "\x1e"):
            self.assertRegex(ch, hp.LINE_BREAK)

    def test_failure_without_an_error_type_is_unchanged(self):
        result = hp.make_plan(proposal(), issue(), LABELS, OPEN, RUN_URL,
                              think_result="failure")
        self.assertEqual(result["reason"],
                         "the think job did not succeed (failure)")

    def test_billing_error_says_so_where_action_is_needed(self):
        result = hp.make_plan(proposal(), issue(), LABELS, OPEN, RUN_URL,
                              think_result="failure",
                              error=hp.session_error(BILLING_USAGE))
        self.assertEqual(result["session_error"], "billing_error")
        body = hp.rejection_comment(result["reason"], RUN_URL,
                                    result["session_error"])
        self.assertIn("**Action needed (maintainer).** The Claude workspace's "
                      "purchased credit balance is too low.", body)
        self.assertIn("Promotional credit doesn't cover Claude Code.", body)
        self.assertIn("remove `needs-human` and add `needs-triage`", body)


SNAPSHOTS = ROOT / "tests" / "snapshots"
MODEL = ["Parser drops a tag.", "Decoding the sample keeps the tag.",
         "Is this a regression?", "duplicate of an older report"]
FRAME_HTML = ("<details>", "</details>", "<summary>Labels</summary>", "<sub>")


def planner_posts():
    """One fixture per Planner post type, rendered by the real functions."""
    def apply(p, iss=None):
        result = plan(p, iss or issue(["needs-triage"]))
        assert result["action"] == "apply", result
        return result["comment"]
    posts = {
        "planner-proposal": apply(proposal(
            duplicates=[{"number": 3,
                         "reason": "duplicate of an older report"}])),
        "planner-proposal-question": apply(proposal(
            questions=["Is this a regression?"])),
        "planner-hold": hp.hold_comment("body has an HTML comment", RUN_URL),
        "planner-rejection": hp.rejection_comment(
            "the proposal has missing or unexpected fields", RUN_URL),
        "planner-rejection-billing": hp.rejection_comment(
            "x", RUN_URL, "billing_error"),
    }
    return {k: v.replace(f"v{hp.VERSION}", "vVERSION")
            for k, v in posts.items()}


class Snapshots(unittest.TestCase):
    """Each post type's rendered text is compared with tests/snapshots/NAME.md.

    To regenerate after an intended change, run:

        UPDATE_SNAPSHOTS=1 python3 -m unittest discover -s tests -p test_hive_planner.py

    then review the diff of tests/snapshots/ before committing."""

    def test_posts_match_their_snapshots(self):
        for name, text in planner_posts().items():
            path = SNAPSHOTS / f"{name}.md"
            with self.subTest(post=name):
                if os.environ.get("UPDATE_SNAPSHOTS"):
                    path.write_text(text)
                self.assertEqual(path.read_text(), text)

    def test_headline_is_the_first_visible_line(self):
        for name, text in planner_posts().items():
            with self.subTest(post=name):
                lines = text.splitlines()
                self.assertTrue(lines[0].startswith("<!-- hive:planner"))
                self.assertTrue(lines[1].startswith("**Planner: "))

    def test_action_needed_names_who(self):
        for name, text in planner_posts().items():
            with self.subTest(post=name):
                self.assertRegex(text, r"\*\*Action needed \((maintainer|author)\)\.\*\*")
        self.assertIn("(author)", planner_posts()["planner-proposal-question"])
        self.assertIn("(maintainer)", planner_posts()["planner-proposal"])

    def test_frame_html_never_shares_a_line_with_model_text(self):
        for name, text in planner_posts().items():
            for line in text.splitlines():
                if re.search(r"<(?!!--)", line):
                    with self.subTest(post=name, line=line):
                        self.assertFalse(any(m in line for m in MODEL))
                        self.assertTrue(line.startswith(FRAME_HTML))


if __name__ == "__main__":
    unittest.main()
