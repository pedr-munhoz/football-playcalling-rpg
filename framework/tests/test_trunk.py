"""Tests of trunk.py against a small stand-in for GitHub. The decisions themselves are tested with trunk_health.py."""

import contextlib
import io
import sys
import unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import trunk  # noqa: E402

BOT, OTHER_APP = 1, 2
OLD, A, B, HEAD = "0" * 40, "a" * 40, "b" * 40, "f" * 40


class FakeGitHub(trunk.GitHub):
    """Answers like GitHub, from plain lists. Keeps every write in self.writes."""

    def __init__(self):
        self.checks, self.runs, self.jobs, self.pulls, self.issues, self.merged = [], [], {}, [], [], {}
        self.writes = []

    def check(self, sha, state, app=BOT, status="completed", title="t", summary="s"):
        self.checks.append({"id": len(self.checks) + 1, "head_sha": sha, "external_id": state, "status": status,
                            "name": trunk.CHECK, "app": {"id": app}, "output": {"title": title, "summary": summary}})

    def call(self, method, path, body=None):
        path, _, query = path.partition("?")
        query = dict(urllib.parse.parse_qsl(query))
        part = path.strip("/").split("/")
        if method != "GET":
            self.writes.append((method, path, body))
            if path == "/check-runs":
                self.check(body["head_sha"], body["external_id"], status=body["status"], **body["output"])
                return self.checks[-1]
            if part[0] == "check-runs":
                check = next(check for check in self.checks if check["id"] == int(part[1]))
                check.update(external_id=body["external_id"], status=body["status"], output=body["output"])
                return check
            return None
        start = (int(query.get("page", 1)) - 1) * 100
        cut = slice(start, start + 100)
        if part[0] == "commits" and part[2] == "check-runs":
            return {"check_runs": [check for check in self.checks if check["head_sha"] == part[1]][cut]}
        if part[0] == "commits" and part[2] == "pulls":
            return self.merged.get(part[1], [])
        if path == "/actions/workflows/ci.yml/runs":
            return {"workflow_runs": [run for run in self.runs if run["head_sha"] == query["head_sha"]][cut]}
        if part[:2] == ["actions", "runs"]:
            return {"jobs": self.jobs[int(part[2]), int(part[4])][cut]}
        return {"/pulls": self.pulls, "/issues": self.issues}[path][cut]


class FakeRepository:
    def __init__(self, *shas):
        self.commits = [{"sha": sha, "tree": f"tree-{sha[0]}", "time": 1000} for sha in shas]   # newest first

    def refresh(self):
        pass

    def main_commits(self):
        return [dict(commit) for commit in self.commits]

    def tree(self, sha):
        return f"tree-{sha[0]}"

    def contains(self, sha, ancestor):
        return ancestor == self.commits[0]["sha"]


def job(name, conclusion="success", status="completed", steps=()):
    return {"name": name, "status": status, "conclusion": conclusion, "steps": list(steps)}


def decision(state, sha=A, run_again=(), culprit=None, pulls=(), reasons=("backend failed twice",)):
    return {
        "commits": [{"sha": sha, "state": state, "run_again": list(run_again), "reasons": list(reasons)}],
        "main": {"state": state, "last_good": OLD, "culprit": culprit, "releases_allowed": state == "healthy"},
        "pull_requests": list(pulls),
    }


class TrunkTest(unittest.TestCase):
    def setUp(self):
        self.github = FakeGitHub()
        self.repository = FakeRepository(A, OLD)
        self.now = 1000
        self.new_trunk()
        self.github.runs.append({"id": 7, "head_sha": A, "status": "completed", "run_attempt": 1, "html_url": "https://run/7"})
        self.github.jobs[7, 1] = [job("backend")]

    def new_trunk(self):
        self.trunk = trunk.Trunk(self.github, self.github, self.repository, BOT, "dev", now=lambda: self.now)

    def step(self, answer):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.trunk.step(decide=lambda state: answer)

    def writes(self, path):
        return [(method, body) for method, written, body in self.github.writes if written.startswith(path)]


class Collecting(TrunkTest):
    def shas(self):
        return [commit["sha"] for commit in self.trunk.collect()["commits"]]

    def test_starts_at_the_last_healthy_commit_oldest_first(self):
        self.repository = FakeRepository(B, A, OLD, "9" * 40)
        self.new_trunk()
        self.github.check(OLD, "healthy")
        self.github.check(A, "broken")
        state = self.trunk.collect()
        self.assertEqual([(c["sha"], c["state"]) for c in state["commits"]], [(OLD, "healthy"), (A, "broken"), (B, None)])

    def test_the_first_run_ever_looks_only_at_the_tip(self):
        self.assertEqual(self.shas(), [A])

    def test_without_a_healthy_commit_it_starts_at_the_oldest_known_one(self):
        self.repository = FakeRepository(B, A, OLD)
        self.new_trunk()
        self.github.check(A, "broken")
        self.assertEqual(self.shas(), [A, B])

    def test_a_state_that_is_not_final_is_decided_again(self):
        self.github.check(A, "outside")
        self.assertIsNone(self.trunk.collect()["commits"][0]["state"])

    def test_a_check_with_our_name_from_another_app_does_not_count(self):
        self.github.check(A, "healthy", app=OTHER_APP)
        self.assertIsNone(self.trunk.collect()["commits"][0]["state"])

    def test_every_attempt_is_read_in_order(self):
        self.github.runs[0].update(run_attempt=2, status="in_progress")
        step = {"name": "Test", "conclusion": "failure", "number": 4}
        self.github.jobs[7, 1] = [job("backend", "failure", steps=[step]), job("specs")]
        self.github.jobs[7, 2] = [job("backend", None, "in_progress"), job("specs")]
        commit = self.trunk.collect()["commits"][0]
        self.assertFalse(commit["finished"])
        self.assertEqual(commit["checks"][0], {"name": "backend", "attempts": [
            {"status": "completed", "conclusion": "failure", "steps": [{"name": "Test", "conclusion": "failure"}]},
            {"status": "in_progress", "conclusion": None, "steps": []}]})

    def test_more_than_one_page_of_jobs_is_read(self):
        self.github.jobs[7, 1] = [job(f"check-{number}") for number in range(150)]
        self.assertEqual(len(self.trunk.collect()["commits"][0]["checks"]), 150)

    def test_a_commit_whose_ci_never_starts_is_finished_after_a_while(self):
        self.github.runs.clear()
        self.assertFalse(self.trunk.collect()["commits"][0]["finished"])
        self.now += trunk.NO_RUN_AFTER + 1
        self.assertTrue(self.trunk.collect()["commits"][0]["finished"])

    def test_pull_requests_are_described_by_their_content(self):
        self.github.pulls.append({"number": 5, "head": {"sha": HEAD}})
        self.assertEqual(self.trunk.collect()["pull_requests"], [{"number": 5, "tree": "tree-f", "contains_main": True}])


class Acting(TrunkTest):
    def test_every_state_of_a_commit_has_its_check(self):
        for state, conclusion in {"healthy": "success", "outside": "neutral", "broken": "failure",
                                  "no-verdict": None, "checking": None}.items():
            with self.subTest(state):
                self.setUp()
                self.step(decision(state, culprit=A))
                (method, check), = self.writes("/check-runs")
                self.assertEqual((method, check["head_sha"], check["external_id"], check.get("conclusion")),
                                 ("POST", A, state, conclusion))
                self.assertEqual(check["status"], "completed" if conclusion else "in_progress")

    def test_every_gate_of_a_pull_request_has_its_check(self):
        self.github.pulls.append({"number": 5, "head": {"sha": HEAD}})
        for gate, conclusion in {"pass": "success", "wait": None, "fail": "failure"}.items():
            with self.subTest(gate):
                self.github.writes.clear()
                self.step(decision("checking", pulls=[{"number": 5, "gate": gate, "reason": "why"}]))
                check = self.writes("/check-runs")[-1][1]
                self.assertEqual((check["external_id"], check.get("conclusion")), (gate, conclusion))
                self.assertEqual(self.github.checks[-1]["head_sha"], HEAD)

    def test_nothing_is_written_again_when_nothing_changed(self):
        self.step(decision("healthy"))
        self.github.writes.clear()
        self.new_trunk()
        self.step(decision("healthy"))
        self.assertEqual(self.github.writes, [])

    def test_a_yellow_check_is_changed_and_a_finished_one_is_replaced(self):
        self.step(decision("checking"))
        self.step(decision("healthy"))
        self.step(decision("checking"))
        self.assertEqual([method for method, _ in self.writes("/check-runs")], ["POST", "PATCH", "POST"])

    def test_failed_checks_run_again_once_per_attempt(self):
        again = decision("checking", run_again=["backend"])
        self.assertTrue(self.step(again)[1])
        self.assertTrue(self.step(again)[1])      # GitHub still shows the old attempt
        self.assertEqual(len(self.writes("/actions/runs/7/rerun-failed-jobs")), 1)
        self.github.runs[0]["run_attempt"] = 2
        self.github.jobs[7, 2] = [job("backend")]
        self.step(again)
        self.assertEqual(len(self.writes("/actions/runs/7/rerun-failed-jobs")), 2)
        self.assertFalse(self.step(decision("healthy"))[1])

    def test_a_dry_run_writes_nothing(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.trunk.step(decide=lambda state: decision("broken", culprit=A, run_again=["backend"]), dry_run=True)
        self.assertEqual(self.github.writes, [])


class Telling(TrunkTest):
    def existing(self, title, number=3, app=BOT, body=trunk.MARKER):
        self.github.issues.append({"number": number, "title": title, "body": body, "performed_via_github_app": {"id": app}})

    def test_a_broken_main_names_the_pull_request_to_revert(self):
        self.github.merged[A] = [{"number": 8, "merge_commit_sha": "x"}, {"number": 9, "merge_commit_sha": A}]
        self.step(decision("broken", culprit=A))
        (method, issue), = self.writes("/issues")
        self.assertEqual((method, issue["title"], issue["assignees"]), ("POST", "main is broken by #9", ["dev"]))
        for text in ("Open #9 and press **Revert**", "backend failed twice", "https://run/7", trunk.MARKER):
            self.assertIn(text, issue["body"])

    def test_a_broken_commit_without_a_pull_request(self):
        self.step(decision("broken", culprit=A))
        self.assertEqual(self.writes("/issues")[0][1]["title"], f"main is broken by commit {A}")

    def test_an_outside_reason_says_not_to_revert(self):
        self.step(decision("outside"))
        self.assertIn("don't revert", self.writes("/issues")[0][1]["body"])

    def test_no_verdict_is_reported(self):
        self.step(decision("no-verdict"))
        self.assertEqual(self.writes("/issues")[0][1]["title"], "main has no verdict")

    def test_the_same_problem_has_one_issue(self):
        self.step(decision("no-verdict"))
        issue = self.writes("/issues")[0][1]
        self.existing(issue["title"], body=issue["body"])
        self.github.writes.clear()
        self.step(decision("no-verdict"))
        self.assertEqual(self.writes("/issues"), [])

    def test_another_problem_replaces_the_issue(self):
        self.existing("main has no verdict")
        self.step(decision("broken", culprit=A))
        self.assertEqual([(method, body.get("state")) for method, body in self.writes("/issues")], [("PATCH", "closed"), ("POST", None)])

    def test_a_healthy_main_closes_only_our_issue(self):
        self.existing("main has no verdict", number=3)
        self.existing("someone's copy", number=4, app=OTHER_APP)
        self.existing("another issue of the bot", number=5, body="text")
        self.step(decision("healthy"))
        self.assertEqual([path for _, path, _ in self.github.writes if path.startswith("/issues")], ["/issues/3"])

    def test_nothing_is_said_while_main_is_being_checked(self):
        self.existing("main has no verdict")
        self.step(decision("checking"))
        self.assertEqual(self.writes("/issues"), [])


if __name__ == "__main__":
    unittest.main()
