"""Tests of dependencies.py. The audits' answers below are shortened copies of real ones. None needs the network."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import dependencies as d  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
OLD, NEW = "sha256:" + "0" * 64, "sha256:" + "1" * 64
MINIMIST = d.finding("npm", "minimist", "critical", "https://github.com/advisories/GHSA-xvch-5gv4-984h")
NEWTONSOFT = d.finding("NuGet", "Newtonsoft.Json", "high", "https://github.com/advisories/GHSA-5crp-9r3c-p9vr")

NPM = {"auditReportVersion": 2, "vulnerabilities": {
    "minimist": {"name": "minimist", "severity": "critical", "via": [
        {"source": 1, "name": "minimist", "dependency": "minimist", "severity": "critical", "url": MINIMIST["advisory"]}]},
    "mkdirp": {"name": "mkdirp", "severity": "critical", "via": ["minimist"]}}}
VULNERABLE = {"id": "Newtonsoft.Json", "resolvedVersion": "12.0.1",
              "vulnerabilities": [{"severity": "High", "advisoryurl": NEWTONSOFT["advisory"]}]}
NUGET = {"version": 1, "projects": [
    {"path": "a.csproj", "frameworks": [{"framework": "net10.0", "topLevelPackages": [VULNERABLE]}]},
    {"path": "b.csproj", "frameworks": [{"framework": "net10.0", "transitivePackages": [VULNERABLE]}]},
    {"path": "c.csproj"}]}


class Reading(unittest.TestCase):
    def test_npm_advisories_are_read_once(self):
        self.assertEqual(d.npm_findings(json.dumps(NPM)), [MINIMIST])
        self.assertEqual(d.npm_findings('{"auditReportVersion": 2, "vulnerabilities": {}}'), [])

    def test_nuget_direct_and_transitive_packages_are_read(self):
        self.assertEqual(d.nuget_findings(json.dumps(NUGET)), [NEWTONSOFT, NEWTONSOFT])
        self.assertEqual(d.unique([NEWTONSOFT, MINIMIST, NEWTONSOFT]), [NEWTONSOFT, MINIMIST])

    def test_an_npm_audit_without_an_answer_is_never_a_pass(self):
        for output in ("", "[]", "{}", '{"message": "ECONNREFUSED", "error": {"summary": ""}}', '{"auditReportVersion": 2}'):
            with self.subTest(output), self.assertRaises(d.NoAnswer):
                d.npm_findings(output)

    def test_a_nuget_audit_without_an_answer_is_never_a_pass(self):
        for output in ("error: Unable to load the service index", "{}", '{"version": 1, "projects": []}',
                       '{"version": 1, "projects": [{"path": "a"}], "problems": [{"level": "error", "text": "x"}]}'):
            with self.subTest(output), self.assertRaises(d.NoAnswer):
                d.nuget_findings(output)

    def test_a_command_that_fails_is_never_a_pass(self):
        failed = mock.Mock(returncode=1, stdout="", stderr="")
        with mock.patch.object(d.subprocess, "run", return_value=failed), self.assertRaises(d.NoAnswer):
            d.collect(Path("."))
        with self.assertRaises(d.NoAnswer):
            d.run(["a-program-that-does-not-exist"])


    def test_a_finding_does_not_stop_the_audit_itself(self):
        answers = {"restore": "", "list": json.dumps(NUGET), "audit": json.dumps(NPM)}
        commands = []

        def run(command, folder=None):
            commands.append(command)
            return mock.Mock(returncode=0, stdout=answers[command[1]], stderr="")

        with mock.patch.object(d, "run", run):
            self.assertEqual(d.collect(Path(".")), [NEWTONSOFT, MINIMIST])
        self.assertIn("-p:NuGetAudit=false", commands[0])
        self.assertIn("--no-restore", commands[1])


class Judging(unittest.TestCase):
    def test_every_finding_counts_without_a_comparison(self):
        self.assertEqual(d.judge([MINIMIST]), [MINIMIST])

    def test_only_added_findings_count_in_a_comparison(self):
        self.assertEqual(d.judge([MINIMIST, NEWTONSOFT], [MINIMIST]), [NEWTONSOFT])
        self.assertEqual(d.judge([{**MINIMIST, "severity": "low"}], [MINIMIST]), [])

    def exit_code(self, *arguments):
        with mock.patch.object(sys, "argv", ["dependencies.py", *map(str, arguments)]), \
                mock.patch.dict(d.os.environ), contextlib.redirect_stdout(io.StringIO()):
            d.os.environ.pop("GITHUB_STEP_SUMMARY", None)
            return d.main()

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            one, none = Path(folder, "one.json"), Path(folder, "none.json")
            one.write_text(json.dumps([MINIMIST]))
            none.write_text("[]")
            self.assertEqual(self.exit_code("judge", none), 0)
            self.assertEqual(self.exit_code("judge", one), 1)
            self.assertEqual(self.exit_code("judge", one, "--before", one), 0)
            self.assertEqual(self.exit_code("judge", one, "--before", none), 1)
            with mock.patch.object(d, "collect", side_effect=d.NoAnswer("down")):
                out = Path(folder, "out.json")
                self.assertEqual(self.exit_code("collect", folder, out), 2)
                self.assertFalse(out.exists())


class Images(unittest.TestCase):
    def test_the_dockerfiles_name_their_tag_and_digest(self):
        for path in d.DOCKERFILES:
            registry, _, tag, digest = d.base_image((ROOT / path).read_text())
            self.assertTrue(registry and tag and digest.startswith("sha256:"))

    def test_every_dockerfile_is_checked(self):
        found = {str(path.relative_to(ROOT)) for folder in ("src", "web") for path in (ROOT / folder).rglob("Dockerfile*")
                 if "node_modules" not in path.parts}
        self.assertEqual(found, set(d.DOCKERFILES))

    def test_a_tag_that_does_not_belong_to_the_image_is_refused(self):
        for text in (f"FROM r.io/a@{OLD}", f"# r.io/b:1\nFROM r.io/a@{OLD}", "# r.io/a:1\nFROM r.io/a:1"):
            with self.subTest(text), self.assertRaises(d.NoAnswer):
                d.base_image(text)

    def test_only_a_changed_digest_is_reported(self):
        self.assertEqual(len(d.newer_images(ROOT, lambda *image: NEW)), 2)
        pinned = {d.base_image((ROOT / path).read_text())[1]: d.base_image((ROOT / path).read_text())[3] for path in d.DOCKERFILES}
        self.assertEqual(d.newer_images(ROOT, lambda registry, repository, tag: pinned[repository]), [])


class Reporting(unittest.TestCase):
    IMAGE = {"file": "web/Dockerfile", "image": "r.io/a:1", "digest": NEW}

    def report(self, issues, findings=(), images=()):
        github = mock.Mock()
        github.get_all.return_value = issues
        d.report(github, list(findings), list(images), "dev")
        return [call.args for call in github.call.call_args_list]

    def issue(self, body=d.MARKER, login=d.AUTHOR, **more):
        return {"number": 3, "body": body, "user": {"login": login}, **more}

    def test_a_finding_opens_an_issue_for_the_developer(self):
        (method, path, issue), = self.report([], [MINIMIST], [self.IMAGE])
        self.assertEqual((method, path, issue["title"], issue["assignees"]), ("POST", "/issues", d.TITLE, ["dev"]))
        for text in (d.MARKER, "minimist", MINIMIST["advisory"], "web/Dockerfile", NEW):
            self.assertIn(text, issue["body"])

    def test_the_open_issue_is_updated_only_when_something_changed(self):
        self.assertEqual(self.report([self.issue()], [MINIMIST])[0][:2], ("PATCH", "/issues/3"))
        self.assertEqual(self.report([self.issue(d.issue_body([MINIMIST], []))], [MINIMIST]), [])

    def test_it_is_closed_when_nothing_is_left(self):
        self.assertEqual(self.report([self.issue()])[0][2]["state"], "closed")
        self.assertEqual(self.report([]), [])

    def test_other_issues_are_left_alone(self):
        self.assertEqual(self.report([self.issue(login="someone"), self.issue("text"), self.issue(None),
                                      self.issue(pull_request={})]), [])


if __name__ == "__main__":
    unittest.main()
