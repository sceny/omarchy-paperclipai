"""dev/counting-review-check: a review that counts on a pull request into develop.

    python3 -m unittest test/test_counting_review.py

Each fixture in test/fixtures/counting-review/ is one pull request as the API
reads it. The check passes only on the one that has a counting review, and names
the reason on every other.
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
SCRIPT = os.path.join(ROOT, "dev", "counting-review-check")
FIXTURES = os.path.join(HERE, "fixtures", "counting-review")

loader = importlib.machinery.SourceFileLoader("counting_review_check", SCRIPT)
spec = importlib.util.spec_from_loader("counting_review_check", loader)
module = importlib.util.module_from_spec(spec)
loader.exec_module(module)

CASES = {
    "no-review": (1, "there is no review"),
    "older-head": (1, "not the head"),
    "review-before-head": (1, "submitted before the head's last commit"),
    "same-session": (1, "from the pull request's own session"),
    "no-session-line": (1, "has no session line as its first line"),
    "body-no-session": (1, "the pull request has no session line"),
    "dismissed": (1, "is DISMISSED, which does not count"),
    "changes-requested": (1, "says changes requested, which does not count"),
    "no-verdict-line": (1, "has no verdict line after its session line"),
    "counting": (0, "counts on head"),
}


def run_fixture(name):
    return subprocess.run(
        [sys.executable, SCRIPT, "--fixture", os.path.join(FIXTURES, name + ".json")],
        capture_output=True, text=True, timeout=30)


class Fixtures(unittest.TestCase):
    def test_every_fixture_has_its_verdict(self):
        on_disk = sorted(f[:-5] for f in os.listdir(FIXTURES) if f.endswith(".json"))
        self.assertEqual(on_disk, sorted(CASES))

    def test_each_case(self):
        for name, (code, reason) in sorted(CASES.items()):
            with self.subTest(case=name):
                result = run_fixture(name)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                self.assertIn(reason, result.stdout)


class SessionLine(unittest.TestCase):
    def test_first_line_only(self):
        self.assertEqual(module.session_of("<!-- session:panel-qa -->\n\nText"), "panel-qa")
        self.assertIsNone(module.session_of("Text\n<!-- session:panel-qa -->"))
        self.assertIsNone(module.session_of("<!-- session: panel-qa -->"))
        self.assertIsNone(module.session_of(""))
        self.assertIsNone(module.session_of(None))

    def test_crlf_first_line(self):
        self.assertEqual(module.session_of("<!-- session:plugin-devops -->\r\nText"), "plugin-devops")


class VerdictLine(unittest.TestCase):
    def test_first_non_blank_line_after_the_session_line(self):
        self.assertEqual(module.verdict_of("<!-- session:panel-qa -->\n**Approved.**\nText"), "**Approved.**")
        self.assertEqual(module.verdict_of("<!-- session:panel-qa -->\r\n\r\n**Approved.**\r\n"), "**Approved.**")

    def test_the_session_line_is_not_a_verdict(self):
        self.assertIsNone(module.verdict_of("<!-- session:panel-qa -->"))
        self.assertIsNone(module.verdict_of("<!-- session:panel-qa -->\n\n"))
        self.assertIsNone(module.verdict_of(None))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


class Workflows(unittest.TestCase):
    def test_pull_request_runs_on_the_types_the_docs_name(self):
        workflow = read(".github", "workflows", "counting-review.yml")
        self.assertIn("  pull_request:\n    branches: [develop]\n"
                      "    types: [opened, edited, synchronize, reopened]\n", workflow)
        self.assertIn("opened, edited, synchronized or reopened",
                      " ".join(read("docs", "internals", "releasing.md").split()))

    def test_the_check_comes_from_the_base_not_the_pull_request(self):
        workflow = read(".github", "workflows", "counting-review.yml")
        self.assertIn("ref: ${{ github.event.pull_request.base.sha || github.event.merge_group.base_sha }}",
                      workflow)

    def test_the_release_run_takes_the_check_from_develop(self):
        release = read(".github", "workflows", "release.yml")
        checkout = release.index("path: develop-tree")
        self.assertIn("ref: develop\n          path: develop-tree", release)
        self.assertGreater(release.index("python3 develop-tree/dev/counting-review-check --commit"), checkout)


class CommitBase(unittest.TestCase):
    PULL = {"number": 9, "merged_at": "2026-01-01T00:00:00Z", "base": {"ref": "develop"}}

    def check(self, base):
        saved = module.api, module.read_pull_request
        module.api = lambda path, token: [self.PULL]
        module.read_pull_request = lambda repo, number, token: (
            {"html_url": "https://example.invalid/pull/9", "head": {"sha": "a" * 40}}, [],
            {"commit": {"committer": {"date": "2026-01-01T00:00:00Z"}}})
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                status = module.check_commit("sceny/omarchy-paperclipai", "b" * 40, base, "token")
        finally:
            module.api, module.read_pull_request = saved
        return status, out.getvalue()

    def test_a_develop_commit_is_not_judged_against_main(self):
        status, out = self.check("main")
        self.assertEqual(status, 1)
        self.assertIn("no pull request into main brought this commit", out)

    def test_a_develop_commit_is_judged_on_its_develop_pull_request(self):
        status, out = self.check("develop")
        self.assertEqual(status, 1)
        self.assertNotIn("no pull request into", out)
        self.assertIn("https://example.invalid/pull/9", out)


class QueueBranch(unittest.TestCase):
    def test_pull_request_number_from_the_group_ref(self):
        event = {"merge_group": {
            "head_ref": "refs/heads/gh-readonly-queue/develop/pr-160-" + "a" * 40}}
        self.assertEqual(module.event_pull_request(event), 160)

    def test_pull_request_event(self):
        self.assertEqual(module.event_pull_request({"pull_request": {"number": 7}}), 7)

    def test_no_pull_request_named(self):
        self.assertIsNone(module.event_pull_request({"merge_group": {
            "head_ref": "refs/heads/gh-readonly-queue/develop/other"}}))


class ChecksProcedure(unittest.TestCase):
    def test_red_pull_request_runs_are_rerun_before_the_queue(self):
        checks = " ".join(read("AGENTS.md").split())
        self.assertIn("for workflow in counting-review.yml public-text.yml; do", checks)
        self.assertIn('run="$(gh run list -R sceny/omarchy-paperclipai --workflow "$workflow" --commit "$head" '
                      "--event pull_request --status failure --limit 1 --json databaseId "
                      "--jq '.[0].databaseId // empty')\"", checks)
        self.assertIn('[ -z "$run" ] && continue', checks)
        self.assertIn('gh run rerun "$run" -R sceny/omarchy-paperclipai', checks)
        self.assertIn('timeout 600 gh run watch "$run" -R sceny/omarchy-paperclipai', checks)
        self.assertNotIn("while read -r run", checks)
        for workflow in ("counting-review.yml", "public-text.yml"):
            self.assertTrue(os.path.exists(os.path.join(ROOT, ".github", "workflows", workflow)))

    def test_releasing_names_the_rerun(self):
        self.assertIn("A review does not clear a `pull_request` run that failed",
                      " ".join(read("docs", "internals", "releasing.md").split()))


if __name__ == "__main__":
    unittest.main()
