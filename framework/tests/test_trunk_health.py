import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROGRAM = HERE.parent / "trunk_health.py"
POLICY_FILE = HERE / "policy.toml"

sys.path.insert(0, str(PROGRAM.parent))
import trunk_health  # noqa: E402

POLICY = trunk_health.parse_policy(POLICY_FILE.read_bytes())


def attempt(conclusion, step=None, status="completed"):
    steps = [{"name": step, "conclusion": "failure"}] if step else []
    return {"status": status, "conclusion": conclusion, "steps": steps}


PASS = attempt("success")
FAIL = attempt("failure", "Test")
SCAN_FAIL = attempt("failure", "Scan")
ERROR = attempt("cancelled")
SKIP = attempt("skipped")
RUNNING = attempt(None, status="in_progress")


def commit(sha, state=None, finished=True, tree=None, **attempts):
    """A commit whose checks all passed, except for the attempts given. None leaves a check out."""
    checks = {"backend": [PASS], "advisories": [PASS], "publish": [PASS], **attempts}
    return {
        "sha": sha,
        "tree": tree or f"tree-{sha}",
        "state": state,
        "finished": finished,
        "checks": [{"name": name, "attempts": each} for name, each in checks.items() if each is not None],
    }


def broken(sha, **more):
    return commit(sha, backend=[FAIL, FAIL], publish=[SKIP], **more)


def pull_request(tree="other", contains_main=True, number=50):
    return {"number": number, "tree": tree, "contains_main": contains_main}


def decide(*commits, pull_requests=()):
    value = {"commits": list(commits), "pull_requests": list(pull_requests)}
    return trunk_health.decide(trunk_health.parse_input(json.dumps(value).encode()), POLICY)


def decide_one(**more):
    return decide(commit("a", **more))["commits"][0]


class OneAttempt(unittest.TestCase):
    def check(self, value, expected):
        self.assertEqual(trunk_health.attempt_result(value, ["Build", "Test"]), expected)

    def test_not_completed_is_running(self):
        for status in ("queued", "in_progress", "waiting", "requested", "pending"):
            with self.subTest(status):
                self.check(attempt(None, status=status), "running")

    def test_success_is_passed(self):
        self.check(PASS, "passed")

    def test_failure_in_a_verdict_step_is_failed(self):
        self.check(attempt("failure", "Test"), "failed")
        self.check(attempt("failure", "Build"), "failed")

    def test_skipped_is_not_run(self):
        self.check(SKIP, "not run")

    def test_failure_in_another_step_is_an_error(self):
        value = attempt("failure", "Set up job")
        value["steps"].append({"name": "Test", "conclusion": "skipped"})
        self.check(value, "error")

    def test_failure_in_no_step_is_an_error(self):
        self.check(attempt("failure"), "error")

    def test_anything_else_is_an_error(self):
        for conclusion in ("cancelled", "timed_out", "startup_failure", "action_required", "neutral", "stale", None):
            with self.subTest(conclusion):
                self.check(attempt(conclusion, "Test"), "error")


class OneCheck(unittest.TestCase):
    def check(self, name, attempts, expected, finished=True):
        result, _ = trunk_health.check_result(name, POLICY["checks"].get(name), attempts, finished)
        self.assertEqual(result, expected)

    def test_latest_is_running(self):
        self.check("backend", [RUNNING], "running")
        self.check("backend", [FAIL, RUNNING], "running")
        self.check("advisories", [SCAN_FAIL, SCAN_FAIL, RUNNING], "running")

    def test_latest_passed(self):
        self.check("backend", [FAIL, PASS], "passed")
        self.check("backend", [ERROR, ERROR, ERROR, ERROR, PASS], "passed")

    def test_latest_is_not_run(self):
        self.check("backend", [SKIP], "not run")
        self.check("backend", [FAIL, SKIP], "not run")

    def test_outside_check_failed(self):
        self.check("advisories", [SCAN_FAIL], "failed")

    def test_commit_check_failed_twice(self):
        self.check("backend", [FAIL, FAIL], "failed")
        self.check("backend", [FAIL, ERROR, FAIL], "failed")
        self.check("backend", [FAIL, FAIL, FAIL], "failed")

    def test_commit_check_failed_once(self):
        self.check("backend", [FAIL], "run again")
        self.check("backend", [ERROR, FAIL], "run again")

    def test_three_errors_or_fewer(self):
        for count in (1, 2, 3):
            with self.subTest(count):
                self.check("backend", [ERROR] * count, "run again")
        self.check("backend", [FAIL, ERROR], "run again")
        self.check("advisories", [SCAN_FAIL, ERROR], "run again")

    def test_more_than_three_errors(self):
        self.check("backend", [ERROR] * 4, "error")
        self.check("backend", [ERROR, ERROR, FAIL, ERROR, ERROR], "error")

    def test_two_failures_are_final_unless_a_later_attempt_passed(self):
        for latest in (RUNNING, SKIP, ERROR):
            with self.subTest(latest["conclusion"]):
                self.check("backend", [FAIL, FAIL, latest], "failed")
        self.check("backend", [FAIL, FAIL, PASS], "passed")

    def test_a_pass_clears_the_failures_before_it(self):
        self.check("backend", [FAIL, FAIL, PASS, ERROR], "run again")
        self.check("backend", [FAIL, FAIL, PASS, FAIL], "run again")
        self.check("backend", [FAIL, PASS, FAIL], "run again")
        self.check("backend", [FAIL, PASS, FAIL, FAIL], "failed")

    def test_no_attempts(self):
        self.check("backend", [], "running", finished=False)
        self.check("backend", [], "error", finished=True)
        self.assertEqual(decide_one(finished=False, backend=None)["state"], "checking")
        self.assertEqual(
            decide_one(backend=None),
            {"sha": "a", "state": "no-verdict", "run_again": [], "reasons": ["backend never ran"]},
        )

    def test_a_check_without_verdict_steps_never_fails(self):
        self.check("publish", [attempt("failure", "Push")] * 2, "run again")

    def test_a_check_outside_the_policy_is_an_error_and_never_runs_again(self):
        for latest in (PASS, FAIL, ERROR, SKIP, RUNNING):
            with self.subTest(latest["conclusion"]):
                self.assertEqual(
                    decide_one(lint=[latest]),
                    {"sha": "a", "state": "no-verdict", "run_again": [], "reasons": ["lint is not in the policy"]},
                )

    def test_a_skipped_check_is_ignored_when_another_explains_it(self):
        failed = decide_one(backend=[FAIL, FAIL], publish=[SKIP])
        self.assertEqual((failed["state"], failed["reasons"]), ("broken", ["backend failed twice"]))
        again = decide_one(backend=[FAIL], publish=[SKIP])
        self.assertEqual((again["state"], again["reasons"]), ("checking", ["backend failed once"]))
        error = decide_one(backend=[ERROR] * 4, publish=[SKIP])
        self.assertEqual((error["state"], error["reasons"]), ("no-verdict", ["backend had 4 errors"]))
        outside = decide_one(advisories=[SCAN_FAIL], publish=[SKIP])
        self.assertEqual(outside["state"], "outside")

    def test_a_skipped_check_is_an_error_when_nothing_explains_it(self):
        self.assertEqual(
            decide_one(publish=[SKIP]),
            {
                "sha": "a",
                "state": "no-verdict",
                "run_again": [],
                "reasons": ["publish was skipped without a reason"],
            },
        )


class OneCommit(unittest.TestCase):
    def test_broken(self):
        self.assertEqual(decide_one(backend=[FAIL, FAIL])["state"], "broken")

    def test_broken_comes_before_every_other_state(self):
        value = decide_one(finished=False, backend=[FAIL, FAIL], advisories=[RUNNING], publish=[ERROR] * 4)
        self.assertEqual(value["state"], "broken")

    def test_checking_when_a_check_is_running(self):
        value = decide_one(finished=False, backend=[RUNNING], advisories=[SCAN_FAIL], publish=[ERROR] * 4)
        self.assertEqual((value["state"], value["reasons"]), ("checking", ["backend is running"]))

    def test_checking_when_a_check_runs_again(self):
        value = decide_one(backend=[FAIL], publish=[ERROR] * 4)
        self.assertEqual((value["state"], value["run_again"]), ("checking", ["backend"]))

    def test_checking_when_the_commit_is_not_finished(self):
        value = decide_one(finished=False)
        self.assertEqual((value["state"], value["reasons"]), ("checking", ["the checks have not finished"]))

    def test_no_verdict_comes_before_outside(self):
        self.assertEqual(decide_one(advisories=[SCAN_FAIL], backend=[ERROR] * 4)["state"], "no-verdict")

    def test_outside(self):
        value = decide_one(advisories=[SCAN_FAIL])
        self.assertEqual(
            value,
            {
                "sha": "a",
                "state": "outside",
                "run_again": [],
                "reasons": ["advisories failed for an outside reason"],
            },
        )

    def test_healthy(self):
        self.assertEqual(decide_one(), {"sha": "a", "state": "healthy", "run_again": [], "reasons": []})

    def test_healthy_and_broken_are_kept(self):
        self.assertEqual(decide(broken("a", state="healthy"))["commits"][0]["state"], "healthy")
        kept = decide(commit("a", state="broken", advisories=[ERROR]))["commits"][0]
        self.assertEqual(
            kept,
            {"sha": "a", "state": "broken", "run_again": [], "reasons": ["a was found broken earlier"]},
        )

    def test_the_other_states_are_decided_again(self):
        for state in ("checking", "no-verdict", "outside"):
            with self.subTest(state):
                self.assertEqual(decide_one(state=state)["state"], "healthy")

    def test_a_commit_waits_for_an_older_one(self):
        for newer in (commit("b"), broken("b"), commit("b", advisories=[SCAN_FAIL])):
            value = decide(commit("a", backend=[FAIL]), newer, commit("c"))
            self.assertEqual([each["state"] for each in value["commits"]], ["checking"] * 3)
            self.assertEqual(value["commits"][1]["reasons"], ["a is still being checked"])

    def test_a_waiting_commit_can_still_run_its_checks_again(self):
        value = decide(commit("a", backend=[FAIL]), commit("b", backend=[ERROR]))["commits"][1]
        self.assertEqual(value["run_again"], ["backend"])
        self.assertEqual(value["reasons"], ["backend had an error", "a is still being checked"])

    def test_a_final_state_is_kept_behind_an_older_commit_that_is_checked(self):
        value = decide(commit("a", backend=[FAIL]), commit("b", state="healthy"))
        self.assertEqual(value["commits"][1]["state"], "healthy")

    def test_only_checking_holds_newer_commits(self):
        for older in (broken("a"), commit("a", backend=None), commit("a", advisories=[SCAN_FAIL])):
            self.assertEqual(decide(older, commit("b"))["commits"][1]["state"], "healthy")

    def test_checks_run_again_only_when_the_commit_is_finished(self):
        value = decide_one(finished=False, backend=[FAIL], advisories=[RUNNING])
        self.assertEqual((value["state"], value["run_again"]), ("checking", []))
        value = decide_one(backend=[FAIL], advisories=[ERROR])
        self.assertEqual(value["run_again"], ["backend", "advisories"])

    def test_a_broken_commit_runs_nothing_again(self):
        self.assertEqual(decide_one(backend=[FAIL, FAIL], advisories=[ERROR])["run_again"], [])


class Main(unittest.TestCase):
    def test_has_the_state_of_its_last_commit(self):
        for last, state in (
            (commit("b"), "healthy"),
            (broken("b"), "broken"),
            (commit("b", backend=[RUNNING]), "checking"),
            (commit("b", backend=None), "no-verdict"),
            (commit("b", advisories=[SCAN_FAIL]), "outside"),
        ):
            with self.subTest(state):
                main = decide(commit("a"), last)["main"]
                self.assertEqual(main["state"], state)
                self.assertEqual(main["releases_allowed"], state == "healthy")

    def test_last_good_is_the_newest_healthy_or_outside_commit(self):
        self.assertEqual(decide(commit("a"), commit("b"), broken("c"))["main"]["last_good"], "b")
        value = decide(commit("a"), commit("b", advisories=[SCAN_FAIL]), broken("c"))
        self.assertEqual(value["main"]["last_good"], "b")

    def test_culprit_is_the_oldest_broken_commit_after_last_good(self):
        value = decide(broken("a"), commit("b"), commit("c", backend=None), broken("d"), broken("e"))
        self.assertEqual(value["main"]["culprit"], "d")

    def test_no_culprit_unless_main_is_broken(self):
        value = decide(commit("a"), broken("b"), commit("c", backend=None))
        self.assertEqual((value["main"]["state"], value["main"]["culprit"]), ("no-verdict", None))

    def test_two_merges_a_few_seconds_apart(self):
        first = decide(commit("a", state="healthy"), broken("b"), commit("c", finished=False, backend=[FAIL, RUNNING]))
        self.assertEqual([each["state"] for each in first["commits"]], ["healthy", "broken", "checking"])
        second = decide(commit("a", state="healthy"), broken("b", state="broken"), broken("c"))
        self.assertEqual([each["state"] for each in second["commits"]], ["healthy", "broken", "broken"])
        self.assertEqual(second["main"]["culprit"], "b")

    def test_healthy_again_after_the_revert(self):
        value = decide(commit("a", state="healthy", tree="good"), broken("b", state="broken"), commit("c", tree="good"))
        self.assertEqual(
            value["main"], {"state": "healthy", "last_good": "c", "culprit": None, "releases_allowed": True}
        )

    def test_the_first_run_ever(self):
        value = decide(broken("a"), broken("b"), pull_requests=[pull_request()])
        self.assertEqual(
            value["main"], {"state": "broken", "last_good": None, "culprit": "a", "releases_allowed": False}
        )
        self.assertEqual(value["pull_requests"][0]["gate"], "fail")
        self.assertEqual(decide(commit("a"))["main"]["last_good"], "a")

    def test_no_commits(self):
        value = decide(pull_requests=[pull_request()])
        self.assertEqual(
            value,
            {
                "commits": [],
                "main": {"state": "no-verdict", "last_good": None, "culprit": None, "releases_allowed": False},
                "pull_requests": [{"number": 50, "gate": "wait", "reason": "main has no verdict"}],
            },
        )


class PullRequests(unittest.TestCase):
    def check(self, commits, value, gate, reason):
        decided = decide(*commits, pull_requests=[value])["pull_requests"]
        self.assertEqual(decided, [{"number": 50, "gate": gate, "reason": reason}])

    def test_pass_when_main_is_healthy_or_outside(self):
        self.check([commit("a")], pull_request(contains_main=False), "pass", "main is healthy")
        outside = commit("a", advisories=[SCAN_FAIL])
        self.check([outside], pull_request(), "pass", "main fails only for an outside reason")

    def test_wait_when_main_is_checking_or_has_no_verdict(self):
        self.check([commit("a", finished=False)], pull_request(), "wait", "main is being checked")
        self.check([commit("a", backend=None)], pull_request(), "wait", "main has no verdict")

    def test_pass_when_it_reverts_a_broken_main(self):
        self.check(
            [commit("a", tree="good"), broken("b")], pull_request("good"), "pass", "this brings main back to a"
        )

    def test_fail_when_the_right_tree_does_not_contain_the_tip(self):
        self.check(
            [commit("a", tree="good"), broken("b")],
            pull_request("good", contains_main=False),
            "fail",
            "main is broken, and this revert does not contain its latest commit",
        )

    def test_fail_when_the_tree_is_another(self):
        self.check(
            [commit("a"), broken("b"), broken("c")], pull_request(), "fail", "main is broken: revert b first"
        )

    def test_fail_when_there_is_no_last_good(self):
        self.check(
            [broken("a")], pull_request("tree-a"), "fail", "main is broken by a, and no earlier commit is good"
        )


class CommandLine(unittest.TestCase):
    def run_program(self, data, policy=POLICY_FILE):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        return subprocess.run(
            [sys.executable, "-I", str(PROGRAM), "--policy", str(policy)], input=data, capture_output=True
        )

    def assert_refused(self, result, message):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertIn(message, result.stderr.decode())
        self.assertNotIn("Traceback", result.stderr.decode())

    def test_the_example_of_the_issue(self):
        sha = "0123456789abcdef"
        result = self.run_program(
            {
                "commits": [commit(sha, backend=[FAIL], publish=[SKIP])],
                "pull_requests": [pull_request()],
            }
        )
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(
            json.loads(result.stdout),
            {
                "commits": [
                    {"sha": sha, "state": "checking", "run_again": ["backend"], "reasons": ["backend failed once"]}
                ],
                "main": {"state": "checking", "last_good": None, "culprit": None, "releases_allowed": False},
                "pull_requests": [{"number": 50, "gate": "wait", "reason": "main is being checked"}],
            },
        )

    def test_malformed_input_is_refused(self):
        def one(**changes):
            return {"commits": [{**commit("a"), **changes}], "pull_requests": []}

        def one_attempt(**changes):
            return one(checks=[{"name": "backend", "attempts": [{**PASS, **changes}]}])

        no_tree = commit("a")
        del no_tree["tree"]
        cases = {
            "not JSON": (b"{", "Expecting"),
            "not UTF-8": (b"\xff", "utf-8"),
            "nested too deep": (b"[" * 200_000, "the input can't be used"),
            "not an object": ([], "the input must be an object"),
            "repeated field": (b'{"commits": [], "commits": [], "pull_requests": []}', "listed twice: commits"),
            "unknown field": ({"commits": [], "pull_requests": [], "x": 1}, "unknown field: x"),
            "unknown commit field": (one(x=1), "unknown field: x"),
            "unknown attempt field": (one_attempt(x=1), "unknown field: x"),
            "unknown step field": (
                one_attempt(steps=[{"name": "Test", "conclusion": None, "x": 1}]),
                "unknown field: x",
            ),
            "missing field": ({"commits": [no_tree], "pull_requests": []}, "no field: tree"),
            "wrong type": (one(finished="yes"), "finished must be true or false"),
            "unknown state": (one(state="fine"), "unknown state: fine"),
            "repeated commit": ({"commits": [commit("a")] * 2, "pull_requests": []}, "listed twice: a"),
            "repeated check": (one(checks=[{"name": "backend", "attempts": []}] * 2), "listed twice: backend"),
            "number is a flag": (
                {"commits": [], "pull_requests": [pull_request(number=True)]},
                "number must be a whole number",
            ),
            "repeated pull request": ({"commits": [], "pull_requests": [pull_request()] * 2}, "listed twice: 50"),
        }
        for name, (data, message) in cases.items():
            with self.subTest(name):
                self.assert_refused(self.run_program(data), message)

    def test_a_malformed_policy_is_refused(self):
        check = '[checks.a]\nclass = "commit"\nverdict_steps = []\n'
        cases = {
            "not TOML": ("version", "the policy"),
            "no version": (check, "no field: version"),
            "no checks": ("version = 1\n[checks]\n", "the policy has no checks"),
            "unknown field": ("version = 1\n" + check + "x = 1\n", "unknown field: x"),
            "unknown class": ("version = 1\n" + check.replace("commit", "other"), "class must be"),
            "steps that are not text": ("version = 1\n" + check.replace("[]", "[1]"), "verdict_steps must be"),
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "policy.toml"
            for name, (text, message) in cases.items():
                with self.subTest(name):
                    path.write_text(text, encoding="utf-8")
                    self.assert_refused(self.run_program({"commits": [], "pull_requests": []}, path), message)
            self.assert_refused(self.run_program({}, Path(folder) / "missing.toml"), "missing.toml")


if __name__ == "__main__":
    unittest.main()
