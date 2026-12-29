"""Decides whether main is healthy, which checks to run again, and which pull requests may be merged.

It takes data and returns decisions. It never calls GitHub.

    python3 -I framework/trunk_health.py --policy <file.toml> < input.json > output.json

Malformed input: a message on standard error, exit code 2, and nothing on standard output.
"""

import argparse
import json
import sys
import tomllib

# What one attempt, or one check, came to. A check can also be RUN_AGAIN.
RUNNING = "running"
PASSED = "passed"
FAILED = "failed"
NOT_RUN = "not run"
ERROR = "error"
RUN_AGAIN = "run again"

# The state of a commit, and of main.
HEALTHY = "healthy"
BROKEN = "broken"
CHECKING = "checking"
NO_VERDICT = "no-verdict"
OUTSIDE = "outside"

STATES = (HEALTHY, BROKEN, CHECKING, NO_VERDICT, OUTSIDE)
FINAL_STATES = (HEALTHY, BROKEN)
GOOD_STATES = (HEALTHY, OUTSIDE)

MAX_ERRORS_TO_RUN_AGAIN = 3


class Malformed(ValueError):
    """The input or the policy doesn't have the expected shape."""


# Reading the input


def fields(value, where, **types):
    """Checks that value is an object with exactly these fields, each of its type."""
    if not isinstance(value, dict):
        raise Malformed(f"{where} must be an object")
    for name in value:
        if name not in types:
            raise Malformed(f"{where} has an unknown field: {name}")
    for name, expected in types.items():
        if name not in value:
            raise Malformed(f"{where} has no field: {name}")
        # An exact type, because Python also counts true and false as integers.
        if type(value[name]) not in expected:
            names = " or ".join(TYPE_NAMES[t] for t in expected)
            raise Malformed(f"{where}: {name} must be {names}")


TYPE_NAMES = {
    str: "text",
    int: "a whole number",
    bool: "true or false",
    list: "a list",
    dict: "an object",
    type(None): "null",
}
TEXT = (str,)
TEXT_OR_NULL = (str, type(None))
NUMBER = (int,)
FLAG = (bool,)
LIST = (list,)
OBJECT = (dict,)


def unique(values, where):
    seen = set()
    for value in values:
        if value in seen:
            raise Malformed(f"{where} is listed twice: {value}")
        seen.add(value)


def no_repeated_fields(pairs):
    unique((name for name, _ in pairs), "a field")
    return dict(pairs)


def parse_policy(data):
    policy = tomllib.loads(data.decode("utf-8"))
    fields(policy, "the policy", version=NUMBER, checks=OBJECT)
    if not policy["checks"]:
        raise Malformed("the policy has no checks")
    for name, check in policy["checks"].items():
        where = f"check {name}"
        fields(check, where, **{"class": TEXT, "verdict_steps": LIST})
        if check["class"] not in ("commit", "outside"):
            raise Malformed(f'{where}: class must be "commit" or "outside"')
        if not all(isinstance(step, str) for step in check["verdict_steps"]):
            raise Malformed(f"{where}: verdict_steps must be a list of text")
    return policy


def parse_input(data):
    value = json.loads(data.decode("utf-8"), object_pairs_hook=no_repeated_fields)
    fields(value, "the input", commits=LIST, pull_requests=LIST)

    for number, commit in enumerate(value["commits"], 1):
        where = f"commit {number}"
        fields(commit, where, sha=TEXT, tree=TEXT, state=TEXT_OR_NULL, finished=FLAG, checks=LIST)
        if commit["state"] is not None and commit["state"] not in STATES:
            raise Malformed(f"{where} has an unknown state: {commit['state']}")
        for check in commit["checks"]:
            fields(check, f"{where}, a check", name=TEXT, attempts=LIST)
            for attempt in check["attempts"]:
                inside = f"{where}, an attempt of {check['name']}"
                fields(attempt, inside, status=TEXT, conclusion=TEXT_OR_NULL, steps=LIST)
                for step in attempt["steps"]:
                    fields(step, f"{inside}, a step", name=TEXT, conclusion=TEXT_OR_NULL)
        unique((check["name"] for check in commit["checks"]), f"{where}: a check")
    unique((commit["sha"] for commit in value["commits"]), "a commit")

    for number, pull_request in enumerate(value["pull_requests"], 1):
        fields(pull_request, f"pull request {number} of the list", number=NUMBER, tree=TEXT, contains_main=FLAG)
    unique((pull_request["number"] for pull_request in value["pull_requests"]), "a pull request")
    return value


# Deciding


def attempt_result(attempt, verdict_steps):
    if attempt["status"] != "completed":
        return RUNNING
    if attempt["conclusion"] == "success":
        return PASSED
    if attempt["conclusion"] == "skipped":
        return NOT_RUN
    if attempt["conclusion"] == "failure" and any(
        step["name"] in verdict_steps and step["conclusion"] == "failure" for step in attempt["steps"]
    ):
        return FAILED
    return ERROR


def check_result(name, rule, attempts, finished):
    """Returns the check's result and the reason for it. rule is None when the policy doesn't have the check."""
    if rule is None:
        return ERROR, f"{name} is not in the policy"
    if not attempts:
        return (ERROR, f"{name} never ran") if finished else (RUNNING, f"{name} has not started")

    results = [attempt_result(attempt, rule["verdict_steps"]) for attempt in attempts]
    latest = results[-1]

    if rule["class"] == "commit":
        # A pass clears the failures before it. Two failures are final, even if a later attempt is running,
        # was skipped or has an error.
        passes = [index for index, result in enumerate(results) if result == PASSED]
        failures = results[passes[-1] + 1 if passes else 0 :].count(FAILED)
        if failures >= 2:
            return FAILED, f"{name} failed " + ("twice" if failures == 2 else f"{failures} times")

    if latest == RUNNING:
        return RUNNING, f"{name} is running"
    if latest == PASSED:
        return PASSED, f"{name} passed"
    if latest == NOT_RUN:
        return NOT_RUN, f"{name} was skipped without a reason"
    if latest == FAILED:
        if rule["class"] == "outside":
            return FAILED, f"{name} failed for an outside reason"
        return RUN_AGAIN, f"{name} failed once"

    errors = results.count(ERROR)
    count = "an error" if errors == 1 else f"{errors} errors"
    return (RUN_AGAIN if errors <= MAX_ERRORS_TO_RUN_AGAIN else ERROR), f"{name} had {count}"


def check_results(commit, policy):
    """Returns {check name: (result, reason)} for the policy's checks and any others that the commit has."""
    rules = policy["checks"]
    attempts = {check["name"]: check["attempts"] for check in commit["checks"]}
    results = {
        name: check_result(name, rules.get(name), attempts.get(name, []), commit["finished"])
        for name in [*rules, *(name for name in attempts if name not in rules)]
    }

    # A check is skipped when one that it needs didn't pass. Without such a check, the skip has no explanation.
    explained = any(result in (FAILED, ERROR, RUN_AGAIN) for result, _ in results.values())
    decided = {}
    for name, (result, reason) in results.items():
        if result == NOT_RUN:
            if explained:
                continue
            result = ERROR
        decided[name] = (result, reason)
    return decided


def decide_commit(commit, policy, older_checking):
    """older_checking is the sha of an older commit that is still being checked, or None."""
    results = check_results(commit, policy)

    def reasons(*wanted):
        return [reason for result, reason in results.values() if result in wanted]

    broken = [
        reason
        for name, (result, reason) in results.items()
        if result == FAILED and policy["checks"][name]["class"] == "commit"
    ]
    run_again = []

    if commit["state"] in FINAL_STATES:
        state = commit["state"]
        why = [] if state == HEALTHY else broken or [f"{short(commit['sha'])} was found broken earlier"]
    elif broken:
        state, why = BROKEN, broken
    elif reasons(RUNNING, RUN_AGAIN) or not commit["finished"]:
        state, why = CHECKING, reasons(RUNNING, RUN_AGAIN) or ["the checks have not finished"]
        if commit["finished"]:
            run_again = [name for name, (result, _) in results.items() if result == RUN_AGAIN]
    elif reasons(ERROR):
        state, why = NO_VERDICT, reasons(ERROR)
    elif reasons(FAILED):
        state, why = OUTSIDE, reasons(FAILED)
    else:
        state, why = HEALTHY, []

    # Verdicts are given in order.
    if older_checking is not None and commit["state"] not in FINAL_STATES:
        if state != CHECKING:
            why = []
        state = CHECKING
        why = [*why, f"{short(older_checking)} is still being checked"]

    return {"sha": commit["sha"], "state": state, "run_again": run_again, "reasons": why}


def decide_main(commits):
    """commits are decided commits, oldest first."""
    state = commits[-1]["state"] if commits else NO_VERDICT
    good = [index for index, commit in enumerate(commits) if commit["state"] in GOOD_STATES]
    culprit = None
    if state == BROKEN:
        after_good = commits[good[-1] + 1 if good else 0 :]
        culprit = next(commit["sha"] for commit in after_good if commit["state"] == BROKEN)
    return {
        "state": state,
        "last_good": commits[good[-1]]["sha"] if good else None,
        "culprit": culprit,
        "releases_allowed": state == HEALTHY,
    }


def decide_pull_request(pull_request, main, last_good_tree):
    if main["state"] == HEALTHY:
        gate, reason = "pass", "main is healthy"
    elif main["state"] == OUTSIDE:
        gate, reason = "pass", "main fails only for an outside reason"
    elif main["state"] == CHECKING:
        gate, reason = "wait", "main is being checked"
    elif main["state"] == NO_VERDICT:
        gate, reason = "wait", "main has no verdict"
    elif main["last_good"] is None:
        gate, reason = "fail", f"main is broken by {short(main['culprit'])}, and no earlier commit is good"
    elif pull_request["tree"] != last_good_tree:
        gate, reason = "fail", f"main is broken: revert {short(main['culprit'])} first"
    elif not pull_request["contains_main"]:
        gate, reason = "fail", "main is broken, and this revert does not contain its latest commit"
    else:
        gate, reason = "pass", f"this brings main back to {short(main['last_good'])}"
    return {"number": pull_request["number"], "gate": gate, "reason": reason}


def decide(value, policy):
    commits = []
    older_checking = None
    for commit in value["commits"]:
        decided = decide_commit(commit, policy, older_checking)
        commits.append(decided)
        if older_checking is None and decided["state"] == CHECKING:
            older_checking = decided["sha"]

    main = decide_main(commits)
    trees = {commit["sha"]: commit["tree"] for commit in value["commits"]}
    last_good_tree = trees.get(main["last_good"])
    return {
        "commits": commits,
        "main": main,
        "pull_requests": [decide_pull_request(each, main, last_good_tree) for each in value["pull_requests"]],
    }


def short(sha):
    return sha[:7]


def run():
    parser = argparse.ArgumentParser(description="Decides whether main is healthy.", allow_abbrev=False)
    parser.add_argument("--policy", required=True, metavar="FILE", help="the policy, a TOML file")
    path = parser.parse_args().policy
    try:
        with open(path, "rb") as file:
            policy = parse_policy(file.read())
    except (OSError, ValueError, RecursionError) as error:
        return refuse(f"the policy {path} can't be used: {error}")
    try:
        value = parse_input(sys.stdin.buffer.read())
    except (ValueError, RecursionError) as error:
        return refuse(f"the input can't be used: {error}")
    print(json.dumps(decide(value, policy), indent=2))
    return 0


def refuse(message):
    print(f"trunk_health: {message}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(run())
