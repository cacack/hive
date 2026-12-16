# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import contextlib
import datetime
import hashlib
import io
import pathlib
import re
import shutil
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_pins as hp  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
NOW = datetime.datetime(2026, 12, 15, tzinfo=datetime.timezone.utc)
CUTOFF = NOW - hp.MIN_AGE


def ago(days):
    return (NOW - datetime.timedelta(days=days)).isoformat().replace("+00:00", "Z")


def release(tag, days, prerelease=False):
    return {"tag_name": tag, "published_at": ago(days), "draft": False,
            "prerelease": prerelease}


def fetcher(responses):
    def fetch(url):
        for prefix, doc in responses.items():
            if url.startswith(prefix):
                return doc
        raise AssertionError(f"unexpected fetch {url}")
    return fetch


class EveryPinHasAnUpdatePath(unittest.TestCase):
    """A pin added without an update path fails here (#26)."""

    def test_every_builder_env_value_is_accounted_for(self):
        env = hp.workflow_env((ROOT / hp.WORKFLOW).read_text())
        known = (set(hp.PINS) | set(hp.MANUAL) | hp.NOT_PINS) - {"PLUGINS_SHA"}
        self.assertEqual(set(env), known)
        self.assertEqual(set(hp.LATEST), set(hp.PINS))

    def test_not_pins_hold_no_pinned_value(self):
        env = hp.workflow_env((ROOT / hp.WORKFLOW).read_text())
        for name in hp.NOT_PINS:
            self.assertNotRegex(env[name], r"\d+\.\d+|[0-9a-f]{12}", name)

    def test_no_pin_outside_the_env_pins(self):
        self.assertEqual(hp.unaccounted_pins((ROOT / hp.WORKFLOW).read_text()), [])

    def test_a_pin_hardcoded_in_a_step_is_reported(self):
        text = (ROOT / hp.WORKFLOW).read_text()
        anchor = re.search(r"(?m)^( +)uses: jdx/mise-action@.*\n", text)
        indent = anchor.group(1)
        extra = [f"{indent}with:", f"{indent}  tool-versions: node 20.11.0",
                 f"{indent}  ref: {'d' * 40}",
                 f"{indent}  image: alpine@sha256:{'e' * 64}"]
        text = text[:anchor.end()] + "\n".join(extra) + "\n" + text[anchor.end():]
        self.assertEqual([line for _, line in hp.unaccounted_pins(text)], extra[1:])

    def test_a_new_env_pin_is_reported(self):
        text = (ROOT / hp.WORKFLOW).read_text().replace(
            "\njobs:", "  NODE_VERSION: 20.11.0\n\njobs:", 1)
        self.assertEqual([line for _, line in hp.unaccounted_pins(text)],
                         ["  NODE_VERSION: 20.11.0"])

    def test_dockerfile_pins_are_dependabots(self):
        text = (ROOT / "builder/Dockerfile").read_text()
        froms = re.findall(r"^FROM (\S+)", text, re.M)
        self.assertTrue(froms)
        for image in froms:
            self.assertRegex(image, r"@sha256:[0-9a-f]{64}$")
        # An ARG with a default is a pin nothing updates.
        self.assertNotRegex(text, r"(?m)^ARG \w+=")
        dependabot = (ROOT / ".github/dependabot.yml").read_text()
        self.assertRegex(dependabot,
                         r"package-ecosystem: docker\n\s+directory: /builder\n")

    def test_plugins_pin_is_bumped(self):
        self.assertEqual(hp.PINS["PLUGINS_SHA"][0], ".github/plugins.sha")
        self.assertRegex(hp.current(ROOT, "PLUGINS_SHA"), r"^[0-9a-f]{40}$")

    def test_contributing_lists_every_pin(self):
        text = (ROOT / "CONTRIBUTING.md").read_text()
        section = text.split("### The Builder's pins", 1)[1].split("\n## ", 1)[0]
        for name in [*hp.PINS, *hp.MANUAL, "builder/Dockerfile"]:
            self.assertIn(f"`{name}`", section, name)


class MinimumAge(unittest.TestCase):
    def test_newest_skips_a_release_younger_than_two_weeks(self):
        self.assertEqual(hp.newest([("1.0.0", NOW - datetime.timedelta(days=20)),
                                    ("1.1.0", NOW - datetime.timedelta(days=3))],
                                   CUTOFF), "1.0.0")

    def test_newest_takes_the_highest_old_version(self):
        old = NOW - datetime.timedelta(days=30)
        self.assertEqual(hp.newest([("1.10.0", old), ("1.9.0", old),
                                    ("2.0.0-beta.1", old)], CUTOFF), "1.10.0")

    def test_newest_is_none_when_nothing_is_old_enough(self):
        self.assertIsNone(hp.newest([("1.0.0", NOW)], CUTOFF))

    def test_claude_code_from_npm(self):
        fetch = fetcher({"https://registry.npmjs.org/": {"time": {
            "created": ago(400), "modified": ago(1),
            "2.1.330": ago(30), "2.1.334": ago(15), "2.1.340": ago(2)}}})
        self.assertEqual(hp.latest_claude_code("2.1.332", CUTOFF, fetch), "2.1.334")

    def test_github_release_skips_prereleases_and_young_ones(self):
        fetch = fetcher({"https://api.github.com/repos/jdx/mise/releases": [
            release("v2026.12.5", 1), release("v2026.12.1", 20, prerelease=True),
            release("v2026.12.0", 16), release("v2026.11.14", 30)]})
        self.assertEqual(hp.latest_mise("2026.11.14", CUTOFF, fetch), "2026.12.0")

    def test_image_digest_waits_for_two_quiet_weeks(self):
        current = "python:3.13-slim@sha256:" + "a" * 64
        url = "https://hub.docker.com/v2/namespaces/library/repositories/python/tags/3.13-slim"
        young = fetcher({url: {"digest": "sha256:" + "b" * 64, "tag_last_pushed": ago(3)}})
        self.assertIsNone(hp.latest_image(current, CUTOFF, young))
        old = fetcher({url: {"digest": "sha256:" + "b" * 64, "tag_last_pushed": ago(15)}})
        self.assertEqual(hp.latest_image(current, CUTOFF, old),
                         "python:3.13-slim@sha256:" + "b" * 64)

    def test_plugins_never_step_back(self):
        api = "https://api.github.com/repos/cacack/claude-code-plugins/"
        commits = {api + "commits?until=2026-12-01": [{"sha": "b" * 40}]}
        ahead = fetcher({**commits, api + "compare/": {"status": "ahead"}})
        self.assertEqual(hp.latest_plugins("a" * 40, CUTOFF, ahead), "b" * 40)
        behind = fetcher({**commits, api + "compare/": {"status": "behind"}})
        self.assertIsNone(hp.latest_plugins("a" * 40, CUTOFF, behind))


class Bump(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / ".github/workflows").mkdir(parents=True)
        shutil.copy(ROOT / hp.WORKFLOW, self.root / hp.WORKFLOW)
        shutil.copy(ROOT / hp.PLUGINS, self.root / hp.PLUGINS)

    def env(self):
        return hp.workflow_env((self.root / hp.WORKFLOW).read_text())

    def test_gitleaks_bump_carries_the_new_checksum(self):
        tarball = b"gitleaks 99.0.0"
        digest = hashlib.sha256(tarball).hexdigest()
        files = {"_checksums.txt": f"{'0' * 64}  gitleaks_99.0.0_darwin_x64.tar.gz\n"
                                   f"{digest}  gitleaks_99.0.0_linux_x64.tar.gz\n".encode(),
                 "_linux_x64.tar.gz": tarball}

        def download(url, accept):
            return next(v for k, v in files.items() if url.endswith(k))
        fetch = fetcher({"https://api.github.com/repos/gitleaks/gitleaks/releases":
                         [release("v99.0.0", 20)]})
        before = self.env()
        self.assertEqual(hp.bump(self.root, "GITLEAKS_VERSION", NOW, fetch, download),
                         "99.0.0")
        after = self.env()
        self.assertEqual(after["GITLEAKS_VERSION"], "99.0.0")
        self.assertEqual(after["GITLEAKS_SHA256"], digest)
        del before["GITLEAKS_VERSION"], before["GITLEAKS_SHA256"]
        del after["GITLEAKS_VERSION"], after["GITLEAKS_SHA256"]
        self.assertEqual(before, after)

    def test_gitleaks_checksum_must_match_the_release(self):
        files = {"_checksums.txt": f"{'0' * 64}  gitleaks_99.0.0_linux_x64.tar.gz\n".encode(),
                 "_linux_x64.tar.gz": b"something else"}

        def download(url, accept):
            return next(v for k, v in files.items() if url.endswith(k))
        with self.assertRaises(SystemExit):
            hp.gitleaks_sha256("99.0.0", download)

    def test_no_bump_when_current_or_older(self):
        before = (self.root / hp.WORKFLOW).read_text()
        current = self.env()["MISE_VERSION"]
        for tag in (current, "2020.1.1"):
            fetch = fetcher({"https://api.github.com/repos/jdx/mise/releases":
                             [release("v" + tag, 30)]})
            self.assertIsNone(hp.bump(self.root, "MISE_VERSION", NOW, fetch))
        self.assertEqual((self.root / hp.WORKFLOW).read_text(), before)

    def test_plugins_bump_writes_the_file(self):
        api = "https://api.github.com/repos/cacack/claude-code-plugins/"
        fetch = fetcher({api + "commits": [{"sha": "c" * 40}],
                         api + "compare/": {"status": "ahead"}})
        self.assertEqual(hp.bump(self.root, "PLUGINS_SHA", NOW, fetch), "c" * 12)
        self.assertEqual((self.root / hp.PLUGINS).read_text(), "c" * 40 + "\n")

    def test_one_failing_pin_does_not_stop_the_rest(self):
        tried, cmds = [], []

        def open_pr(root, repo, base, now, name, header, url):
            tried.append(name)
            if name == "PROXY_IMAGE":
                raise SystemExit("docker hub is down")

        self.patch("open_pr", open_pr)
        self.patch("git", lambda *args, root: cmds.append(args))
        with unittest.mock.patch.dict("os.environ", {"GH_TOKEN": "t"}), \
                contextlib.redirect_stderr(io.StringIO()) as err, \
                self.assertRaisesRegex(SystemExit, "PROXY_IMAGE"):
            hp.open_prs(self.root, "o/r", "main", NOW)
        self.assertEqual(tried, list(hp.PINS))
        self.assertIn(("checkout", "--quiet", "--", "."), cmds)
        self.assertIn("PROXY_IMAGE: failed: docker hub is down", err.getvalue())

    def patch(self, name, value):
        patcher = unittest.mock.patch.object(hp, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_set_env_needs_exactly_one_line(self):
        with self.assertRaises(SystemExit):
            hp.set_env("env:\n  OTHER: 1\n", "MISSING", "2")


if __name__ == "__main__":
    unittest.main()
