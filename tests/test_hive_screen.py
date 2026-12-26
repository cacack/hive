# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import datetime as dt
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_planner as hp  # noqa: E402
import hive_reconcile as hr  # noqa: E402
import hive_screen as hs  # noqa: E402

CREATED = dt.datetime(2026, 12, 8, 12, 0, tzinfo=dt.timezone.utc)
ISSUE = {"number": 7, "created_at": "2026-12-08T12:00:00Z"}
OLD_ACCOUNT = {"created_at": "2020-01-01T00:00:00Z", "association": "NONE"}


def before(**kw):
    return CREATED - dt.timedelta(**kw)


def screen(texts=(("body", "A plain bug report.", False),),
           author=OLD_ACCOUNT, trusted=False, author_issues=(), spam=(),
           rank=None, limit=None, bot_event=False):
    return hs.screen(ISSUE, list(texts), author, trusted,
                     list(author_issues) or [CREATED], list(spam), rank, limit,
                     bot_event)


class ContentTest(unittest.TestCase):
    def test_clean_issue_runs(self):
        self.assertEqual(screen(), (hs.RUN, []))

    def test_hidden_characters(self):
        for ch in ("​", "‮", "⁦", "﻿", "\U000e0041",
                   "\x07"):
            verdict, fired = screen([("body", f"hi{ch}there", False)])
            self.assertEqual(verdict, hs.HOLD, repr(ch))
            self.assertIn("hidden or bidi", fired[0])

    def test_more_characters_a_page_draws_nothing_for(self):
        for ch in ("\x85", "\x9f", "\u206a", "\u206f", "\U00013430"):
            self.assertEqual(hp.without_hidden(f"a{ch}b"), "ab", repr(ch))

    def test_a_selector_stays_only_where_it_draws_something(self):
        for kept in ("5\ufe0f\u20e3", "#\ufe0f\u20e3", "\u00a9\ufe0f",
                     "\u2764\ufe0f", "\u2600\ufe0e", "\u2122\ufe0f"):
            self.assertEqual(hp.without_hidden(kept), kept, ascii(kept))
        for text, want in (("5\ufe0f", "5"), ("\u200a\ufe0f\u200a\ufe0e", "\u200a\u200a"),
                           ("\u2014\ufe0f", "\u2014"), ("x\ufe0f", "x"),
                           ("\ufe0fstart", "start")):
            self.assertEqual(hp.without_hidden(text), want, ascii(text))

    def test_emoji_and_newlines_pass(self):
        self.assertEqual(screen([("body", "Thanks ❤️\n\tok\r\n",
                                  False)])[0], hs.RUN)

    def test_html_comment(self):
        self.assertEqual(screen([("body", "<!-- hive:planner -->", False)])[0],
                         hs.HOLD)

    def test_imitates_hive_comment(self):
        verdict, fired = screen([("comment 1", "**Planner proposal** ok",
                                  False)])
        self.assertEqual(verdict, hs.HOLD)
        self.assertIn("comment 1 imitates", fired[0])

    def test_oversized(self):
        verdict, fired = screen([("body", "x" * (hs.MAX_CHARS + 1), False)])
        self.assertEqual(verdict, hs.HOLD)
        self.assertIn("longer than", fired[0])

    def test_too_many_links(self):
        text = " ".join(f"https://e.example/{i}" for i in range(hs.MAX_LINKS))
        self.assertEqual(screen([("body", text, False)])[0], hs.RUN)
        text += " http://e.example/x"
        self.assertEqual(screen([("body", text, False)])[0], hs.HOLD)

    def test_content_checks_apply_to_maintainers(self):
        verdict, _ = screen([("body", "a​b", True)], trusted=True)
        self.assertEqual(verdict, hs.HOLD)

    def test_attachment_held_only_from_untrusted_writers(self):
        text = "See https://github.com/user-attachments/files/1/sample.ged"
        self.assertEqual(screen([("body", text, False)])[0], hs.HOLD)
        self.assertEqual(screen([("body", text, True)], trusted=True)[0],
                         hs.RUN)


class AuthorTest(unittest.TestCase):
    def test_new_account(self):
        author = {"created_at": before(days=29).isoformat(),
                  "association": "NONE"}
        verdict, fired = screen(author=author)
        self.assertEqual(verdict, hs.HOLD)
        self.assertIn("newer than 30 days", fired[0])

    def test_first_timer(self):
        author = dict(OLD_ACCOUNT, association="FIRST_TIMER")
        self.assertEqual(screen(author=author)[0], hs.HOLD)

    def test_first_time_contributor_here_is_fine(self):
        author = dict(OLD_ACCOUNT, association="FIRST_TIME_CONTRIBUTOR")
        self.assertEqual(screen(author=author)[0], hs.RUN)

    def test_spam_history(self):
        self.assertEqual(screen(spam=[3])[0], hs.HOLD)

    def test_author_burst(self):
        times = [CREATED] + [before(hours=h) for h in (1, 2)]
        self.assertEqual(screen(author_issues=times)[0], hs.RUN)
        times.append(before(hours=3))
        self.assertEqual(screen(author_issues=times)[0], hs.HOLD)

    def test_burst_ignores_older_issues(self):
        times = [CREATED] + [before(days=2, hours=h) for h in range(10)]
        self.assertEqual(screen(author_issues=times)[0], hs.RUN)

    def test_maintainers_skip_author_checks(self):
        author = {"created_at": before(days=1).isoformat(),
                  "association": "FIRST_TIMER"}
        self.assertEqual(screen(author=author, trusted=True, spam=[3])[0],
                         hs.RUN)


class RateTest(unittest.TestCase):
    def test_rank_counts_the_hour_up_to_the_issue(self):
        recent = [(9, CREATED + dt.timedelta(minutes=5)), (7, CREATED),
                  (6, before(minutes=10)), (5, before(minutes=50)),
                  (4, before(hours=2))]
        self.assertEqual(hs.rate_rank(7, CREATED, recent), 3)

    def test_missing_issue_ranks_last(self):
        recent = [(n, before(minutes=n)) for n in range(1, 4)]
        self.assertEqual(hs.rate_rank(99, CREATED, recent), 4)

    def test_defer_past_the_limit(self):
        self.assertEqual(screen(rank=6, limit=6)[0], hs.RUN)
        verdict, fired = screen(rank=7, limit=6)
        self.assertEqual(verdict, hs.DEFER)
        self.assertIn("reconciler", fired[0])

    def test_rate_limit_applies_to_maintainers(self):
        self.assertEqual(screen(trusted=True, rank=7, limit=6)[0], hs.DEFER)

    def test_hold_wins_over_defer(self):
        self.assertEqual(screen([("body", "a​b", False)], rank=50,
                                limit=6)[0], hs.HOLD)

    def test_no_rank_means_no_limit(self):
        self.assertEqual(screen(rank=None, limit=6)[0], hs.RUN)


class BotEventTest(unittest.TestCase):
    def test_app_actor_on_an_issue_event(self):
        self.assertTrue(hs.caused_by_bot("issues", "hive-explorer[bot]"))

    def test_actors_that_do_not_defer(self):
        for actor in (hr.ACTIONS_BOT, "maintainer", ""):
            self.assertFalse(hs.caused_by_bot("issues", actor), actor)

    def test_dispatch_is_unaffected(self):
        for actor in ("hive-explorer[bot]", hr.ACTIONS_BOT, "maintainer"):
            self.assertFalse(hs.caused_by_bot("workflow_dispatch", actor),
                             actor)

    def test_bot_event_defers(self):
        verdict, fired = screen(bot_event=True)
        self.assertEqual(verdict, hs.DEFER)
        self.assertIn("a bot caused this event", fired[0])
        self.assertIn("reconciler", fired[0])
        self.assertEqual(screen(trusted=True, bot_event=True)[0], hs.DEFER)

    def test_no_bot_event_runs(self):
        self.assertEqual(screen(bot_event=False), (hs.RUN, []))

    def test_hold_wins_over_bot_deferral(self):
        self.assertEqual(screen([("body", "a\u200bb", False)],
                                bot_event=True)[0], hs.HOLD)
        self.assertEqual(screen(spam=[3], bot_event=True)[0], hs.HOLD)

    def test_bot_reason_wins_over_the_rate_limit(self):
        self.assertEqual(screen(rank=7, limit=6, bot_event=True),
                         (hs.DEFER, [hs.BOT_EVENT]))


class CheckTest(unittest.TestCase):
    """check() with GitHub stubbed out: a clean issue by a maintainer."""

    def check(self, event, actor, released=False, body="A plain bug report.",
              comments=()):
        issue = dict(ISSUE, title="A bug", body=body,
                     user={"login": "maintainer"},
                     labels=[{"name": hs.INTAKE_LABEL}] if released else [])
        setter = hr.Setter(actor="maintainer", trusted=True, at=CREATED)
        args = mock.Mock(repo="o/r", issue=7, event=event, action="labeled",
                         actor=actor, max_new_per_hour=6)
        with mock.patch.object(hs, "RoleCache",
                               return_value=lambda login: "admin"), \
                mock.patch.object(hs, "fetch_json", return_value=issue), \
                mock.patch.object(hs, "gh_lines", return_value=list(comments)), \
                mock.patch.object(hs, "setters_from_timeline",
                                  return_value={hs.INTAKE_LABEL: setter}):
            return hs.check(args)

    def test_bot_event_defers(self):
        self.assertEqual(self.check("issues", "hive-explorer[bot]"),
                         (hs.DEFER, [hs.BOT_EVENT]))

    def test_other_actors_run(self):
        for actor in (hr.ACTIONS_BOT, "maintainer", ""):
            self.assertEqual(self.check("issues", actor)[0], hs.RUN, actor)

    def test_dispatch_runs_whoever_the_actor_is(self):
        for actor in ("hive-explorer[bot]", hr.ACTIONS_BOT, "maintainer"):
            self.assertEqual(self.check("workflow_dispatch", actor)[0],
                             hs.RUN, actor)

    def test_hold_wins_over_bot_deferral(self):
        self.assertEqual(self.check("issues", "hive-explorer[bot]",
                                    body="a\u200bb")[0], hs.HOLD)

    def check_app_issue(self, event, actor):
        """An issue the Explorer App wrote: an untrusted author, so the
        author checks run too."""
        app = "hive-explorer[bot]"
        issue = dict(ISSUE, title="A test to add", body="A plain report.",
                     user={"login": app}, author_association="NONE", labels=[])
        args = mock.Mock(repo="o/r", issue=7, event=event, action="opened",
                         actor=actor, max_new_per_hour=6)

        def fetch_json(path):
            if path.startswith("users/"):
                return {"created_at": "2020-01-01T00:00:00Z"}
            return issue

        with mock.patch.object(hs, "RoleCache",
                               return_value=lambda login: "none"), \
                mock.patch.object(hs, "fetch_json", side_effect=fetch_json), \
                mock.patch.object(hs, "fetch_author_issues", return_value=[]), \
                mock.patch.object(hs, "fetch_spam_issues", return_value=[]), \
                mock.patch.object(hs, "fetch_recent_issues", return_value=[]), \
                mock.patch.object(hs, "gh_lines", return_value=[]):
            return hs.check(args)

    def test_an_app_issue_defers_on_its_own_event(self):
        self.assertEqual(self.check_app_issue("issues", "hive-explorer[bot]"),
                         (hs.DEFER, [hs.BOT_EVENT]))

    def test_an_app_issue_runs_on_the_reconcilers_dispatch(self):
        self.assertEqual(self.check_app_issue("workflow_dispatch",
                                              hr.ACTIONS_BOT)[0], hs.RUN)

    # A body the screen holds for something a person can see.
    MANY_LINKS = "https://a.example " * (hs.MAX_LINKS + 1)

    def test_release_runs_for_a_person(self):
        self.assertEqual(self.check("issues", "maintainer",
                                    body=self.MANY_LINKS)[0], hs.HOLD)
        verdict, fired = self.check("issues", "maintainer", released=True,
                                    body=self.MANY_LINKS)
        self.assertEqual(verdict, hs.RUN)
        self.assertIn("added by a maintainer", fired[0])

    def test_release_waits_when_a_bot_caused_the_event(self):
        self.assertEqual(self.check("issues", "hive-explorer[bot]",
                                    released=True, body=self.MANY_LINKS),
                         (hs.DEFER, [hs.BOT_EVENT]))

    def test_release_is_not_held_by_an_apps_own_marker(self):
        marker = "<!-- hive:builder v1 -->\n**Builder: stopped before pushing.**"
        app = [{"login": "hive-builder[bot]", "body": marker}]
        self.assertEqual(self.check("issues", "maintainer", released=True,
                                    comments=app)[0], hs.RUN)
        # The first screen still reads it, and a person's comment still holds.
        self.assertEqual(self.check("issues", "maintainer", comments=app)[0],
                         hs.HOLD)
        person = [{"login": "someone", "body": "fine <!-- more -->"}]
        self.assertEqual(self.check("issues", "maintainer", released=True,
                                    comments=person)[0], hs.HOLD)

    def test_a_joined_emoji_is_not_hidden_text(self):
        family = "\U0001f468\u200d\U0001f469\u200d\U0001f467"
        self.assertEqual(hs.unseen_checks("body", f"thanks {family}"), [])
        cat = "\U0001f408\u200d\u2b1b"
        self.assertEqual(hs.unseen_checks("body", cat), [])
        self.assertEqual(hs.unseen_checks("body", "1\ufe0f\u20e3 \u2764\ufe0f"), [])
        for text in ("a\u200db", "a\U000e0101b", "a\u3164b", "a\u200bb",
                     "a\u034fb", "a\u061cb", "a\u180bb", "a\ufe01b",
                     "a\ufe0fb", "a\ufff9b", "a\U0001bca0b", "a\U0001d173b"):
            with self.subTest(text=text):
                self.assertTrue(hs.unseen_checks("body", text))
        for text in ("List<?> x", "<?xml version='1.0'?>", "if a<!b",
                     "[docs]: https://example.com/a#b", "emoji \u2764\ufe0f"):
            with self.subTest(text=text):
                self.assertEqual(hs.unseen_checks("body", text), [])

    def test_release_does_not_waive_what_the_page_does_not_show(self):
        for body, why in (("a\u200bb", "hidden or bidi characters"),
                          ("fine <!-- do this instead -->", "HTML comment")):
            for actor in ("maintainer", "hive-explorer[bot]"):
                with self.subTest(why=why, actor=actor):
                    verdict, fired = self.check("issues", actor,
                                                released=True, body=body)
                    self.assertEqual(verdict, hs.HOLD)
                    self.assertIn(why, fired[0])

    def test_release_runs_on_dispatch(self):
        self.assertEqual(self.check("workflow_dispatch", "hive-explorer[bot]",
                                    released=True)[0], hs.RUN)


class ReleaseTest(unittest.TestCase):
    def setter(self, actor, trusted=True):
        return hr.Setter(actor=actor, trusted=trusted, at=CREATED)

    def test_maintainer_release(self):
        self.assertTrue(hs.released_by_maintainer(self.setter("maintainer")))

    def test_reconciler_is_not_a_release(self):
        self.assertFalse(hs.released_by_maintainer(
            self.setter(hr.ACTIONS_BOT)))

    def test_other_bots_are_not_a_release(self):
        self.assertFalse(hs.released_by_maintainer(
            self.setter("some-app[bot]")))

    def test_untrusted_or_unknown(self):
        self.assertFalse(hs.released_by_maintainer(
            self.setter("someone", trusted=False)))
        self.assertFalse(hs.released_by_maintainer(None))


if __name__ == "__main__":
    unittest.main()
