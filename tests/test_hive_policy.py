# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import base64
import contextlib
import io
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_policy as hpol  # noqa: E402

REPO = "o/r"
MAIN_SHA = "a" * 40
PR_SHA = "b" * 40

FULL = """
[apps]
builder = "hive-builder"
inspector = "hive-inspector"
judge = "hive-judge"

[builder]
protected_paths = ["infra/", "Makefile"]
setup_hosts = ["dl.google.com", "proxy.golang.org", "sum.golang.org"]
max_in_flight = 2
pr_title = "plain"

[review]
dependency_lockfile = "uv.lock"
human_prs = true
dependency_bumps = true

[merge]
ordinary = "auto"
human_merge_paths = ["pyproject.toml", "src/pkg/commands*.py"]

[product_owner]
standing_issue = 7
"""
STRICT = '[merge]\nordinary = "human"\nhuman_merge_paths = ["src/"]\n'
LOOSE = '[merge]\nordinary = "auto"\n'

LEGACY = {
    "builder": {"protected-paths": "docs/", "trusted-reviewer-apps": "old-app"},
    "inspector": {"human-merge-paths": "uv.lock", "dependency-lockfile": "uv.lock",
                  "reviewer-login": "old-inspector[bot]",
                  "builder-login": "old-builder[bot]"},
    "judge": {"inspector-login": "old-inspector[bot]",
              "judge-login": "old-judge[bot]", "auto-merge": "true",
              "dependency-lockfile": "uv.lock"},
    "reconciler": {"trusted-apps": "old-app,other-app"},
    "product-owner": {},
}


def not_found():
    return subprocess.CalledProcessError(
        1, ["gh"], stderr="gh: Not Found (HTTP 404)")


class FakeApi:
    """Stands in for `gh api`. `files` maps a commit SHA to the policy text
    there; a commit without one answers 404."""

    def __init__(self, files, default_branch="main", heads=None, fail=None):
        self.files = files
        self.default_branch = default_branch
        self.heads = heads or {"main": MAIN_SHA, "hive/issue-7": PR_SHA}
        self.fail = fail  # a path prefix that answers HTTP 500
        self.calls = []

    def __call__(self, *args):
        assert args[0] == "api" and len(args) == 2, args
        path = args[1]
        self.calls.append(path)
        if self.fail and path.startswith(self.fail):
            raise subprocess.CalledProcessError(
                1, ["gh"], stderr="gh: Server Error (HTTP 500)")
        if path == f"repos/{REPO}":
            return {"default_branch": self.default_branch}
        prefix = f"repos/{REPO}/git/ref/heads/"
        if path.startswith(prefix):
            return {"object": {"sha": self.heads[path[len(prefix):]]}}
        prefix = f"repos/{REPO}/contents/{hpol.POLICY_PATH}?ref="
        if path.startswith(prefix):
            text = self.files.get(path[len(prefix):])
            if text is None:
                raise not_found()
            return {"type": "file", "encoding": "base64",
                    "content": base64.encodebytes(text.encode()).decode()}
        raise AssertionError(f"unexpected call {path}")


class Parse(unittest.TestCase):
    def test_reads_a_full_file(self):
        self.assertEqual(hpol.parse(FULL), {
            "apps": {"builder": "hive-builder", "inspector": "hive-inspector",
                     "judge": "hive-judge"},
            "builder": {"protected_paths": ("infra/", "Makefile"),
                        "setup_hosts": ("dl.google.com", "proxy.golang.org",
                                        "sum.golang.org"),
                        "max_in_flight": 2, "pr_title": "plain"},
            "review": {"dependency_lockfile": "uv.lock", "human_prs": True,
                       "dependency_bumps": True},
            "merge": {"ordinary": "auto", "human_merge_paths": (
                "pyproject.toml", "src/pkg/commands*.py")},
            "product_owner": {"standing_issue": 7}})

    def test_an_empty_file_is_all_defaults(self):
        self.assertEqual(hpol.parse(""), {
            "apps": {"builder": "", "inspector": "", "judge": ""},
            "builder": {"protected_paths": (), "setup_hosts": (),
                        "max_in_flight": 0, "pr_title": "any"},
            "review": {"dependency_lockfile": "", "human_prs": False,
                       "dependency_bumps": False},
            "merge": {"ordinary": "human", "human_merge_paths": ()},
            "product_owner": {"standing_issue": 0}})

    def test_a_partial_table_keeps_the_other_defaults(self):
        policy = hpol.parse('[apps]\njudge = "hive-judge"\n')
        self.assertEqual(policy["apps"], {"builder": "", "inspector": "",
                                          "judge": "hive-judge"})
        self.assertEqual(policy["merge"]["ordinary"], "human")

    def assert_invalid(self, text, message):
        with self.assertRaises(hpol.PolicyError) as caught:
            hpol.parse(text)
        self.assertIn(message, str(caught.exception))

    def test_rejects_invalid_toml(self):
        self.assert_invalid("[merge\n", "not valid TOML")

    def test_rejects_an_unknown_table(self):
        self.assert_invalid("[planner]\n", "unknown table 'planner'")

    def test_rejects_an_unknown_top_level_key(self):
        self.assert_invalid('ordinary = "auto"\n', "unknown table 'ordinary'")

    def test_rejects_an_unknown_key(self):
        self.assert_invalid('[merge]\nordinery = "auto"\n',
                            "unknown key merge.'ordinery'")

    def test_rejects_a_table_that_is_not_a_table(self):
        self.assert_invalid('merge = "auto"\n', "merge is not a table")

    def test_rejects_a_wrong_type_for_a_string(self):
        self.assert_invalid("[apps]\njudge = 1\n", "apps.judge is not a string")
        self.assert_invalid('[review]\ndependency_lockfile = ["uv.lock"]\n',
                            "review.dependency_lockfile is not a string")

    def test_rejects_a_wrong_type_for_a_list(self):
        self.assert_invalid('[builder]\nprotected_paths = "infra/"\n',
                            "builder.protected_paths is not a list")

    def test_reads_a_boolean(self):
        for text, value in (("true", True), ("false", False)):
            with self.subTest(text=text):
                policy = hpol.parse(f"[review]\nhuman_prs = {text}\n")
                self.assertIs(policy["review"]["human_prs"], value)

    def test_a_boolean_defaults_to_false(self):
        self.assertIs(hpol.parse("[review]\n")["review"]["human_prs"], False)

    def test_rejects_a_wrong_type_for_a_boolean(self):
        for value in ('"true"', '"false"', "1", "0", '["true"]'):
            with self.subTest(value=value):
                self.assert_invalid(f"[review]\nhuman_prs = {value}\n",
                                    "review.human_prs is not true or false")

    def test_reads_a_build_limit(self):
        for value in (1, 2, 10):
            with self.subTest(value=value):
                policy = hpol.parse(f"[builder]\nmax_in_flight = {value}\n")
                self.assertEqual(policy["builder"]["max_in_flight"], value)

    def test_a_build_limit_defaults_to_no_limit(self):
        self.assertEqual(hpol.parse("[builder]\n")["builder"]["max_in_flight"],
                         0)

    def test_rejects_a_build_limit_that_is_not_a_whole_number_of_1_or_more(self):
        for value in ("0", "-1", '"2"', "true", "1.5", "[2]"):
            with self.subTest(value=value):
                self.assert_invalid(
                    f"[builder]\nmax_in_flight = {value}\n",
                    "builder.max_in_flight is not a whole number of 1 or more")

    def test_reads_the_standing_issue(self):
        for value in (1, 7, 183):
            with self.subTest(value=value):
                policy = hpol.parse(
                    f"[product_owner]\nstanding_issue = {value}\n")
                self.assertEqual(policy["product_owner"]["standing_issue"],
                                 value)

    def test_the_standing_issue_defaults_to_none(self):
        for text in ("", "[product_owner]\n"):
            with self.subTest(text=text):
                self.assertEqual(
                    hpol.parse(text)["product_owner"]["standing_issue"], 0)

    def test_rejects_a_standing_issue_that_is_not_a_whole_number_of_1_or_more(
            self):
        for value in ("0", "-1", '"7"', "true", "false", "1.5", "[7]"):
            with self.subTest(value=value):
                self.assert_invalid(
                    f"[product_owner]\nstanding_issue = {value}\n",
                    "product_owner.standing_issue is not a whole number of 1 "
                    "or more")

    def test_rejects_an_unknown_product_owner_key(self):
        self.assert_invalid("[product_owner]\nstanding_isue = 7\n",
                            "unknown key product_owner.'standing_isue'")

    def test_rejects_a_list_with_a_non_string_item(self):
        self.assert_invalid('[merge]\nhuman_merge_paths = ["a", 1]\n',
                            "an item of merge.human_merge_paths is not a string")

    def test_rejects_a_merge_mode_outside_human_and_auto(self):
        for value in ('"always"', '"Auto"', '""', "true"):
            with self.subTest(value=value):
                with self.assertRaises(hpol.PolicyError):
                    hpol.parse(f"[merge]\nordinary = {value}\n")

    def test_rejects_a_line_break_in_any_string(self):
        self.assert_invalid('[apps]\njudge = "a\\nauto-merge=true"\n',
                            "apps.judge contains a line break")
        self.assert_invalid('[review]\ndependency_lockfile = "a\\rb"\n',
                            "contains a line break")
        self.assert_invalid('[merge]\nhuman_merge_paths = ["a\\nb"]\n',
                            "contains a line break")

    def test_rejects_a_comma_in_a_list_item(self):
        self.assert_invalid('[builder]\nprotected_paths = ["a,b"]\n',
                            "contains a comma")

    def test_rejects_a_blank_list_item(self):
        for item in ("", " "):
            with self.subTest(item=item):
                self.assert_invalid(
                    f'[merge]\nhuman_merge_paths = ["{item}"]\n', "is empty")

    def test_rejects_a_login_where_a_slug_belongs(self):
        # The legacy login inputs ended in [bot]; pasting one would become
        # "name[bot][bot]" and match no App.
        self.assert_invalid('[apps]\ninspector = "hive-inspector[bot]"\n',
                            'apps.inspector is an App slug; drop the "[bot]"')

    def test_rejects_a_slug_that_would_name_two_apps(self):
        for slug in ("a,b", "a b", "a_b"):
            with self.subTest(slug=slug):
                self.assert_invalid(f'[apps]\njudge = "{slug}"\n',
                                    "apps.judge is not an App slug")

    def test_reads_the_setup_hosts(self):
        policy = hpol.parse(
            '[builder]\nsetup_hosts = ["dl.google.com", "proxy.golang.org", '
            '"sum.golang.org"]\n')
        self.assertEqual(policy["builder"]["setup_hosts"], (
            "dl.google.com", "proxy.golang.org", "sum.golang.org"))

    def test_setup_hosts_default_to_none(self):
        for text in ("", "[builder]\n", "[builder]\nsetup_hosts = []\n"):
            with self.subTest(text=text):
                self.assertEqual(hpol.parse(text)["builder"]["setup_hosts"], ())

    def test_rejects_a_setup_host_that_is_not_a_plain_hostname(self):
        for host in ("*.example.com", "*", "example.com:443",
                     "https://example.com/x", "example.com/x", "1.2.3.4",
                     "[::1]", "Example.com", "localhost", "example.com.",
                     ".example.com", "a..example.com", " example.com",
                     "example.com ", "a b.example.com", "a\\tb.example.com",
                     "-a.example.com", "a-.example.com", "a_b.example.com",
                     "example.c0m", "a" * 64 + ".example.com",
                     ".".join(["a" * 60] * 4) + ".example.com"):
            with self.subTest(host=host):
                self.assert_invalid(
                    f'[builder]\nsetup_hosts = ["proxy.golang.org", "{host}"]\n',
                    "an item of builder.setup_hosts is not a hostname")

    def test_accepts_a_setup_host_at_the_length_limits(self):
        label = "a" * 63
        longest = ".".join([label] * 3 + ["a" * 57, "com"])
        self.assertEqual(len(longest), hpol.HOST_MAX)
        for host in (f"{label}.example.com", longest, "x.io"):
            with self.subTest(host=host):
                policy = hpol.parse(f'[builder]\nsetup_hosts = ["{host}"]\n')
                self.assertEqual(policy["builder"]["setup_hosts"], (host,))

    def test_every_item_check_names_a_list_key(self):
        # A check keyed on a name the schema no longer has would never run.
        for table, key in hpol.ITEM_CHECKS:
            with self.subTest(key=f"{table}.{key}"):
                self.assertIs(hpol.SCHEMA[table][key][0], list)

    def test_a_setup_host_keeps_the_list_checks(self):
        self.assert_invalid('[builder]\nsetup_hosts = ["a.com,b.com"]\n',
                            "an item of builder.setup_hosts contains a comma; "
                            "give each one its own item")
        self.assert_invalid('[builder]\nsetup_hosts = ["a.com\\nb.com"]\n',
                            "an item of builder.setup_hosts contains a line "
                            "break")
        self.assert_invalid('[builder]\nsetup_hosts = [""]\n',
                            "an item of builder.setup_hosts is empty")
        self.assert_invalid('[builder]\nsetup_hosts = [1]\n',
                            "an item of builder.setup_hosts is not a string")

    def test_reads_the_pr_title_rule(self):
        for value in ("any", "plain"):
            with self.subTest(value=value):
                policy = hpol.parse(f'[builder]\npr_title = "{value}"\n')
                self.assertEqual(policy["builder"]["pr_title"], value)

    def test_rejects_an_unknown_pr_title_rule(self):
        for value in ('"conventional"', '"Plain"', '""', "true"):
            with self.subTest(value=value):
                with self.assertRaises(hpol.PolicyError):
                    hpol.parse(f"[builder]\npr_title = {value}\n")

    def test_rejects_setup_hosts_that_are_not_a_list(self):
        for value in ('"dl.google.com"', "true", "443"):
            with self.subTest(value=value):
                self.assert_invalid(f"[builder]\nsetup_hosts = {value}\n",
                                    "builder.setup_hosts is not a list")


class Fetch(unittest.TestCase):
    def test_reads_the_file_at_the_default_branch_head(self):
        api = FakeApi({MAIN_SHA: FULL})
        self.assertEqual(hpol.fetch(REPO, gh_json=api), (FULL, MAIN_SHA))

    def test_resolves_the_default_branch_once(self):
        api = FakeApi({MAIN_SHA: FULL})
        hpol.fetch(REPO, gh_json=api)
        self.assertEqual(api.calls, [
            f"repos/{REPO}", f"repos/{REPO}/git/ref/heads/main",
            f"repos/{REPO}/contents/{hpol.POLICY_PATH}?ref={MAIN_SHA}"])

    def test_follows_a_default_branch_that_is_not_main(self):
        api = FakeApi({"c" * 40: STRICT}, default_branch="trunk",
                      heads={"trunk": "c" * 40, "main": MAIN_SHA})
        self.assertEqual(hpol.fetch(REPO, gh_json=api), (STRICT, "c" * 40))

    def test_a_missing_file_is_none(self):
        api = FakeApi({})
        self.assertEqual(hpol.fetch(REPO, gh_json=api), (None, MAIN_SHA))

    def test_an_empty_file_is_not_missing(self):
        api = FakeApi({MAIN_SHA: ""})
        self.assertEqual(hpol.fetch(REPO, gh_json=api), ("", MAIN_SHA))

    def test_another_failure_on_the_file_is_an_error(self):
        api = FakeApi({MAIN_SHA: FULL}, fail=f"repos/{REPO}/contents/")
        with self.assertRaises(subprocess.CalledProcessError):
            hpol.fetch(REPO, gh_json=api)

    def test_a_404_before_the_file_is_an_error(self):
        def api(*args):
            raise not_found()
        with self.assertRaises(subprocess.CalledProcessError):
            hpol.fetch(REPO, gh_json=api)

    def test_a_directory_at_the_path_is_an_error(self):
        def api(*args):
            if "/contents/" in args[1]:
                return [{"type": "file", "name": "x"}]
            return FakeApi({})(*args)
        with self.assertRaises(hpol.PolicyError):
            hpol.fetch(REPO, gh_json=api)

    def test_takes_no_ref(self):
        with self.assertRaises(TypeError):
            hpol.fetch(REPO, PR_SHA, FakeApi({}))
        with self.assertRaises(TypeError):
            hpol.fetch(REPO, ref=PR_SHA)


class SelfJudging(unittest.TestCase):
    """A pull request can't change the rules it is judged by."""

    def test_a_looser_file_on_the_pull_request_head_changes_nothing(self):
        api = FakeApi({MAIN_SHA: STRICT, PR_SHA: LOOSE})
        text, sha = hpol.fetch(REPO, gh_json=api)
        self.assertEqual(sha, MAIN_SHA)
        settings, _ = hpol.resolve("judge", hpol.parse(text), {})
        self.assertEqual(settings["auto-merge"], "false")
        inspector, _ = hpol.resolve("inspector", hpol.parse(text), {})
        self.assertEqual(inspector["human-merge-paths"], "src/")
        # The looser file would have allowed the merge.
        loose, _ = hpol.resolve("judge", hpol.parse(LOOSE), {})
        self.assertEqual(loose["auto-merge"], "true")

    def test_every_read_names_the_default_branch_commit(self):
        api = FakeApi({MAIN_SHA: STRICT, PR_SHA: LOOSE})
        hpol.fetch(REPO, gh_json=api)
        reads = [c for c in api.calls if "/contents/" in c]
        self.assertEqual(len(reads), 1)
        for call in reads:
            self.assertTrue(call.endswith(f"?ref={MAIN_SHA}"), call)
        for call in api.calls:
            self.assertNotIn(PR_SHA, call)
            self.assertNotIn("hive/issue-7", call)

    def test_a_file_only_on_the_pull_request_head_is_missing(self):
        api = FakeApi({PR_SHA: LOOSE})
        self.assertEqual(hpol.fetch(REPO, gh_json=api), (None, MAIN_SHA))


class ResolveWithoutAFile(unittest.TestCase):
    def test_legacy_inputs_pass_through_for_every_role(self):
        for role, inputs in LEGACY.items():
            with self.subTest(role=role):
                settings, warnings = hpol.resolve(role, None, inputs)
                self.assertEqual(warnings, [])
                self.assertEqual(
                    {name: value for name, value in settings.items()
                     if name not in hpol.POLICY_ONLY}, inputs)

    def test_human_prs_is_off_without_a_file(self):
        for inputs in ({}, LEGACY["inspector"]):
            settings, _ = hpol.resolve("inspector", None, inputs)
            self.assertEqual(settings["human-prs"], "false")

    def test_human_prs_has_no_input(self):
        for policy in (None, hpol.parse(FULL)):
            for value in ("true", "false"):
                with self.subTest(policy=policy, value=value):
                    with self.assertRaises(ValueError):
                        hpol.resolve("inspector", policy, {"human-prs": value})

    def test_setup_hosts_are_empty_without_a_file(self):
        for inputs in ({}, LEGACY["builder"]):
            settings, _ = hpol.resolve("builder", None, inputs)
            self.assertEqual(settings["setup-hosts"], "")

    def test_pr_title_is_any_without_a_file(self):
        settings, _ = hpol.resolve("builder", None, LEGACY["builder"])
        self.assertEqual(settings["pr-title"], "any")

    def test_pr_title_has_no_input(self):
        with self.assertRaises(ValueError):
            hpol.resolve("builder", None, {"pr-title": "plain"})

    def test_setup_hosts_have_no_input(self):
        for policy in (None, hpol.parse(FULL)):
            with self.subTest(policy=policy):
                with self.assertRaises(ValueError):
                    hpol.resolve("builder", policy,
                                 {"setup-hosts": "evil.example.com:443"})

    def test_unset_inputs_take_the_legacy_defaults(self):
        self.assertEqual(hpol.resolve("judge", None, {}), ({
            "inspector-login": "", "judge-login": "", "auto-merge": "false",
            "dependency-lockfile": ""}, []))
        self.assertEqual(hpol.resolve("builder", None, {}), (
            {"protected-paths": "", "trusted-reviewer-apps": "",
             "setup-hosts": "", "max-in-flight": "0", "pr-title": "any"},
            []))

    def test_the_standing_issue_is_none_without_a_file(self):
        self.assertEqual(hpol.resolve("product-owner", None, {}), (
            {"standing-issue": "0", "max-in-flight": "0",
             "builder-protected-paths": ""}, []))
        for inputs in ({}, LEGACY["reconciler"]):
            settings, _ = hpol.resolve("reconciler", None, inputs)
            self.assertEqual(settings["standing-issue"], "0")

    def test_every_role_resolves_the_legacy_input_names(self):
        self.assertEqual(
            {r: set(o) - hpol.POLICY_ONLY for r, o in hpol.ROLES.items()},
            {r: set(i) for r, i in LEGACY.items()})

    def test_a_policy_only_output_belongs_to_a_role(self):
        self.assertLessEqual(hpol.POLICY_ONLY,
                             set().union(*hpol.ROLES.values()))


class ResolveWithAFile(unittest.TestCase):
    def test_builder(self):
        self.assertEqual(hpol.resolve("builder", hpol.parse(FULL), {}), ({
            "protected-paths": "infra/,Makefile",
            "trusted-reviewer-apps": "hive-inspector,hive-judge",
            "setup-hosts": "dl.google.com:443 proxy.golang.org:443 "
                           "sum.golang.org:443", "max-in-flight": "2",
            "pr-title": "plain"}, []))

    def test_setup_hosts_are_empty_unless_the_file_lists_them(self):
        for text, value in (
                ("", ""), ("[builder]\nsetup_hosts = []\n", ""),
                ('[builder]\nprotected_paths = ["infra/"]\n', ""),
                ('[builder]\nsetup_hosts = ["dl.google.com"]\n',
                 "dl.google.com:443")):
            with self.subTest(text=text):
                settings, warnings = hpol.resolve(
                    "builder", hpol.parse(text), {})
                self.assertEqual(settings["setup-hosts"], value)
                self.assertEqual(warnings, [])

    def test_inspector(self):
        self.assertEqual(hpol.resolve("inspector", hpol.parse(FULL), {}), ({
            "human-merge-paths": "pyproject.toml,src/pkg/commands*.py",
            "dependency-lockfile": "uv.lock",
            "reviewer-login": "hive-inspector[bot]",
            "builder-login": "hive-builder[bot]", "human-prs": "true",
            "dependency-bumps": "true"}, []))

    def test_dependency_bumps_are_off_unless_the_file_sets_them(self):
        for text, value in (("", "false"),
                            ("[review]\ndependency_bumps = false\n", "false"),
                            ("[review]\ndependency_bumps = true\n", "true")):
            with self.subTest(text=text):
                settings, warnings = hpol.resolve(
                    "inspector", hpol.parse(text), {})
                self.assertEqual(settings["dependency-bumps"], value)
                self.assertEqual(warnings, [])

    def test_dependency_bumps_have_no_input(self):
        for policy in (None, hpol.parse(FULL)):
            with self.subTest(policy=policy), self.assertRaises(ValueError):
                hpol.resolve("inspector", policy, {"dependency-bumps": "true"})

    def test_dependency_bumps_must_be_a_boolean(self):
        with self.assertRaises(hpol.PolicyError) as caught:
            hpol.parse('[review]\ndependency_bumps = "true"\n')
        self.assertIn("review.dependency_bumps is not true or false",
                      str(caught.exception))

    def test_human_prs_is_off_unless_the_file_sets_it(self):
        for text, value in (("", "false"),
                            ("[review]\nhuman_prs = false\n", "false"),
                            ("[review]\nhuman_prs = true\n", "true")):
            with self.subTest(text=text):
                settings, warnings = hpol.resolve(
                    "inspector", hpol.parse(text), {})
                self.assertEqual(settings["human-prs"], value)
                self.assertEqual(warnings, [])

    def test_judge(self):
        self.assertEqual(hpol.resolve("judge", hpol.parse(FULL), {}), ({
            "inspector-login": "hive-inspector[bot]",
            "judge-login": "hive-judge[bot]", "auto-merge": "true",
            "dependency-lockfile": "uv.lock"}, []))

    def test_reconciler(self):
        self.assertEqual(hpol.resolve("reconciler", hpol.parse(FULL), {}), (
            {"trusted-apps": "hive-builder,hive-inspector,hive-judge",
             "max-in-flight": "2", "standing-issue": "7"}, []))

    def test_product_owner(self):
        self.assertEqual(hpol.resolve("product-owner", hpol.parse(FULL), {}), (
            {"standing-issue": "7", "max-in-flight": "2",
             "builder-protected-paths": "infra/,Makefile"}, []))

    def test_the_standing_issue_is_none_unless_the_file_names_it(self):
        for text, value in (("", "0"), ("[product_owner]\n", "0"),
                            ("[builder]\nmax_in_flight = 2\n", "0"),
                            ("[product_owner]\nstanding_issue = 7\n", "7")):
            for role in ("product-owner", "reconciler"):
                with self.subTest(text=text, role=role):
                    settings, warnings = hpol.resolve(
                        role, hpol.parse(text), {})
                    self.assertEqual(settings["standing-issue"], value)
                    self.assertEqual(warnings, [])

    def test_the_standing_issue_has_no_input(self):
        for role in ("product-owner", "reconciler"):
            for policy in (None, hpol.parse(FULL)):
                with self.subTest(role=role, policy=policy):
                    with self.assertRaises(ValueError):
                        hpol.resolve(role, policy, {"standing-issue": "7"})

    def test_the_build_limit_has_no_input(self):
        for role in ("builder", "product-owner", "reconciler"):
            for policy in (None, hpol.parse(FULL)):
                with self.subTest(role=role, policy=policy):
                    with self.assertRaises(ValueError):
                        hpol.resolve(role, policy, {"max-in-flight": "1"})

    def test_defaults_are_no_looser_than_today(self):
        policy = hpol.parse("")
        expected = {
            "builder": {"protected-paths": "", "trusted-reviewer-apps": "",
                        "setup-hosts": "", "max-in-flight": "0",
                        "pr-title": "any"},
            "inspector": {"human-merge-paths": "", "dependency-lockfile": "",
                          "reviewer-login": "", "builder-login": "",
                          "human-prs": "false", "dependency-bumps": "false"},
            "judge": {"inspector-login": "", "judge-login": "",
                      "auto-merge": "false", "dependency-lockfile": ""},
            "reconciler": {"trusted-apps": "", "max-in-flight": "0",
                           "standing-issue": "0"},
            "product-owner": {"standing-issue": "0", "max-in-flight": "0",
                              "builder-protected-paths": ""},
        }
        for role, settings in expected.items():
            with self.subTest(role=role):
                self.assertEqual(hpol.resolve(role, policy, {}), (settings, []))
                # The same as a caller that sets no inputs and has no file.
                self.assertEqual(hpol.resolve(role, None, {}), (settings, []))

    def test_empty_slugs_are_left_out(self):
        policy = hpol.parse('[apps]\njudge = "hive-judge"\n')
        self.assertEqual(
            hpol.resolve("builder", policy, {})[0]["trusted-reviewer-apps"],
            "hive-judge")
        self.assertEqual(
            hpol.resolve("reconciler", policy, {})[0]["trusted-apps"],
            "hive-judge")
        judge = hpol.resolve("judge", policy, {})[0]
        self.assertEqual(judge["inspector-login"], "")
        self.assertEqual(judge["judge-login"], "hive-judge[bot]")

    def test_the_builder_app_is_not_a_trusted_reviewer(self):
        policy = hpol.parse('[apps]\nbuilder = "hive-builder"\n')
        self.assertEqual(
            hpol.resolve("builder", policy, {})[0]["trusted-reviewer-apps"], "")

    def test_the_file_wins_and_each_set_input_warns(self):
        policy = hpol.parse(FULL)
        for role, inputs in LEGACY.items():
            with self.subTest(role=role):
                settings, warnings = hpol.resolve(role, policy, inputs)
                self.assertEqual(settings, hpol.resolve(role, policy, {})[0])
                self.assertEqual(len(warnings), len(inputs))
                for name in inputs:
                    self.assertTrue(
                        any(f"`{name}`" in w for w in warnings), name)

    def test_the_file_wins_even_where_it_is_stricter(self):
        settings, warnings = hpol.resolve("judge", hpol.parse(""),
                                          {"auto-merge": "true"})
        self.assertEqual(settings["auto-merge"], "false")
        self.assertEqual(len(warnings), 1)
        self.assertIn("`auto-merge`", warnings[0])

    def test_a_path_list_the_file_would_drop_is_an_error(self):
        # Empty is the loose end for the two path lists, so the file may not
        # win silently over a caller that still lists paths.
        policy = hpol.parse('[apps]\ninspector = "hive-inspector"\n')
        cases = (("builder", "protected-paths", "builder.protected_paths"),
                 ("inspector", "human-merge-paths", "merge.human_merge_paths"))
        for role, name, key in cases:
            with self.subTest(role=role):
                with self.assertRaises(hpol.PolicyError) as caught:
                    hpol.resolve(role, policy, {name: "uv.lock, src/"})
                self.assertIn(f"`{name}`", str(caught.exception))
                self.assertIn(key, str(caught.exception))
                # A blank input lists nothing, so there is nothing to drop.
                self.assertEqual(
                    hpol.resolve(role, policy, {name: " , "})[0][name], "")

    def test_unset_inputs_do_not_warn(self):
        inputs = {"inspector-login": "", "judge-login": "",
                  "auto-merge": "false", "dependency-lockfile": ""}
        self.assertEqual(hpol.resolve("judge", hpol.parse(FULL), inputs)[1], [])

    def test_an_input_of_another_role_is_refused(self):
        with self.assertRaises(ValueError):
            hpol.resolve("builder", None, {"auto-merge": "true"})


class Cli(unittest.TestCase):
    def run_cli(self, api, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = hpol.main(["resolve", "--repo", REPO, *argv], gh_json=api)
        return code, out.getvalue()

    def test_writes_the_settings_and_names_the_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = pathlib.Path(tmp) / "out"
            output.write_text("mode=build\n")
            code, printed = self.run_cli(
                FakeApi({MAIN_SHA: FULL}), "--role", "judge", "--input",
                "auto-merge=false", "--input", "judge-login=old-judge[bot]",
                "--output", str(output))
            self.assertEqual(code, 0)
            self.assertEqual(output.read_text(), (
                "mode=build\ninspector-login=hive-inspector[bot]\n"
                "judge-login=hive-judge[bot]\nauto-merge=true\n"
                "dependency-lockfile=uv.lock\n"))
        self.assertIn(f"policy: read {hpol.POLICY_PATH} at {MAIN_SHA}", printed)
        self.assertEqual(printed.count("::warning::"), 1)
        self.assertIn("`judge-login`", printed)

    def test_no_file_says_so_and_passes_the_inputs_through(self):
        code, printed = self.run_cli(
            FakeApi({}), "--role", "inspector", "--input",
            "human-merge-paths=uv.lock,src/")
        self.assertEqual(code, 0)
        self.assertIn(f"policy: no {hpol.POLICY_PATH}", printed)
        self.assertIn("human-merge-paths=uv.lock,src/\n", printed)
        self.assertNotIn("::warning::", printed)

    def test_an_invalid_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = pathlib.Path(tmp) / "out"
            code, printed = self.run_cli(
                FakeApi({MAIN_SHA: '[merge]\nordinary = "always"\n'}),
                "--role", "judge", "--input", "auto-merge=true",
                "--output", str(output))
            self.assertNotEqual(code, 0)
            self.assertFalse(output.exists())
        self.assertIn(f"::error::{hpol.POLICY_PATH} is invalid", printed)
        self.assertNotIn("auto-merge=", printed)

    def test_an_api_failure_fails_closed(self):
        code, printed = self.run_cli(
            FakeApi({MAIN_SHA: FULL}, fail=f"repos/{REPO}/contents/"),
            "--role", "judge")
        self.assertNotEqual(code, 0)
        self.assertIn("::error::", printed)

    def test_no_file_writes_human_prs_as_false(self):
        code, printed = self.run_cli(FakeApi({}), "--role", "inspector")
        self.assertEqual(code, 0)
        self.assertIn("human-prs=false\n", printed)

    def test_a_human_prs_input_is_refused(self):
        for files in ({}, {MAIN_SHA: FULL}):
            with self.subTest(files=files):
                code, printed = self.run_cli(
                    FakeApi(files), "--role", "inspector", "--input",
                    "human-prs=true")
                self.assertNotEqual(code, 0)
                self.assertIn("::error::", printed)
                self.assertNotIn("human-prs=", printed)

    def test_a_line_break_in_an_input_is_refused(self):
        code, printed = self.run_cli(
            FakeApi({}), "--role", "judge", "--input",
            "judge-login=x\nauto-merge=true")
        self.assertNotEqual(code, 0)
        self.assertIn("::error::", printed)
        self.assertNotIn("auto-merge=true", printed)

    def test_a_folded_list_input_still_works(self):
        # `protected-paths: >` keeps a trailing line break, and the readers
        # have always stripped whitespace around each item.
        code, printed = self.run_cli(
            FakeApi({}), "--role", "builder", "--input",
            "protected-paths=docs/,\ninfra/\n")
        self.assertEqual(code, 0)
        self.assertIn("protected-paths=docs/, infra/\n", printed)

    def test_a_dropped_path_list_fails_closed(self):
        code, printed = self.run_cli(
            FakeApi({MAIN_SHA: LOOSE}), "--role", "inspector", "--input",
            "human-merge-paths=uv.lock")
        self.assertNotEqual(code, 0)
        self.assertIn("::error::the caller's `human-merge-paths`", printed)
        self.assertNotIn("human-merge-paths=", printed)

    def test_an_unreadable_file_names_the_path_once(self):
        api = FakeApi({MAIN_SHA: FULL})
        real = api.__call__

        def directory(*args):
            found = real(*args)
            return [found] if "/contents/" in args[1] else found
        code, printed = self.run_cli(directory, "--role", "judge")
        self.assertNotEqual(code, 0)
        self.assertEqual(printed.count(hpol.POLICY_PATH), 1)


class Workflows(unittest.TestCase):
    """The output names are a contract between ROLES and each workflow's
    Policy step. A name misspelled in YAML is an empty string, not an error."""

    ROOT = pathlib.Path(__file__).resolve().parents[1] / ".github" / "workflows"

    def test_each_policy_step_passes_and_reads_its_roles_names(self):
        for role, outputs in hpol.ROLES.items():
            with self.subTest(role=role):
                text = (self.ROOT / f"{role}.yml").read_text()
                self.assertIn(f"resolve --role {role} ", text)
                # An output with no legacy input is never passed as one.
                self.assertEqual(
                    set(re.findall(r'--input "([a-z-]+)=', text)),
                    set(outputs) - hpol.POLICY_ONLY)
                self.assertEqual(
                    set(re.findall(r"steps\.policy\.outputs\.([a-z-]+)", text)),
                    set(outputs))
                # A job output keeps the name of the step output it carries.
                for name, source in re.findall(
                        r"^ +([a-z-]+): \$\{\{ steps\.policy\.outputs\."
                        r"([a-z-]+) \}\}", text, re.M):
                    self.assertEqual(name, source)
                self.assertLessEqual(
                    set(re.findall(r"needs\.gate\.outputs\.([a-z-]+)", text))
                    & set().union(*hpol.ROLES.values()), set(outputs))


if __name__ == "__main__":
    unittest.main()
