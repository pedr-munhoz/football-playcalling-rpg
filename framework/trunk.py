"""Gives every commit on main a verdict, and says on GitHub what follows from it.

Reads the results of ci.yml, lets trunk_health.py decide, and then:
- sets the check "trunk-health" on the commits of main and on open pull requests
- runs failed checks again
- keeps one open issue while main needs the developer

It reads commits and pull requests as data. It never runs their code.
Usage: python3 -I framework/trunk.py [--dry-run], in a full clone of main.
"""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

CHECK = "trunk-health"
MARKER = "<!-- trunk-health -->"
FINAL = ("healthy", "broken")
WINDOW = 50                 # commits looked at, newest first
NO_RUN_AFTER = 30 * 60      # seconds after which a commit without a ci run counts as finished
POLL = 15
WAIT_FOR_RERUN = 25 * 60
HERE = Path(__file__).resolve().parent


class GitHub:
    """The few calls to GitHub's API that are needed here."""

    def __init__(self, repository, token):
        self._base = f"https://api.github.com/repos/{repository}"
        self._token = token

    def call(self, method, path, body=None):
        request = urllib.request.Request(
            self._base + path,
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self._token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "trunk-health",
            },
        )
        for attempt in range(4):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    text = response.read()
                    return json.loads(text) if text else None
            except urllib.error.HTTPError as error:
                # Only reading is repeated: repeating a write could do it twice.
                if method != "GET" or error.code < 500 or attempt == 3:
                    raise
            except urllib.error.URLError:
                if method != "GET" or attempt == 3:
                    raise
            time.sleep(2 ** attempt)

    def get_all(self, path, key=None):
        """All pages of a list."""
        items, page = [], 1
        while True:
            separator = "&" if "?" in path else "?"
            result = self.call("GET", f"{path}{separator}per_page=100&page={page}")
            result = result[key] if key else result
            items += result
            if len(result) < 100:
                return items
            page += 1


def git(*arguments):
    return subprocess.run(["git", *arguments], check=True, capture_output=True, text=True).stdout.strip()


class Repository:
    """The commits of main and the heads of pull requests, from the local clone."""

    def refresh(self):
        # --force and --prune: a pull request's head can be rewritten.
        git("fetch", "--quiet", "--no-tags", "--force", "--prune", "origin",
            "+refs/heads/main:refs/remotes/origin/main", "+refs/pull/*/head:refs/remotes/origin/pr/*")

    def main_commits(self):
        """Newest first. First parents only: the commits inside a merged branch were never main."""
        lines = git("log", "--first-parent", f"--max-count={WINDOW}", "--format=%H %T %ct", "origin/main").splitlines()
        return [{"sha": sha, "tree": tree, "time": int(when)} for sha, tree, when in (line.split() for line in lines)]

    def tree(self, sha):
        return git("rev-parse", "--verify", f"{sha}^{{tree}}")

    def contains(self, sha, ancestor):
        done = subprocess.run(["git", "merge-base", "--is-ancestor", ancestor, sha], capture_output=True)
        if done.returncode not in (0, 1):
            raise RuntimeError(f"git could not compare {ancestor} and {sha}: {done.stderr.decode()}")
        return done.returncode == 0


def decide(state):
    """Runs trunk_health.py on the collected state."""
    done = subprocess.run(
        [sys.executable, "-I", str(HERE / "trunk_health.py"), "--policy", str(HERE.parent / "policy" / "checks.toml")],
        input=json.dumps(state), capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"trunk_health.py stopped with exit code {done.returncode}: {done.stderr.strip()}")
    return json.loads(done.stdout)


class Trunk:
    def __init__(self, actions, bot, repository, app_id, developer, now=time.time):
        self._actions = actions      # may read, and run checks again
        self._bot = bot              # framework-bot: sets the check, and writes issues
        self._repository = repository
        self._app_id = app_id
        self._developer = developer
        self._now = now
        self._runs = {}              # commit -> its ci run
        self._checks = {}            # commit -> our check on it
        self._asked = set()          # (run, attempt) that was already told to run again

    # --- reading ---------------------------------------------------------------------------------------

    def _our_check(self, sha):
        """The newest check that framework-bot set. Another app's check with the same name doesn't count."""
        found = self._bot.get_all(f"/commits/{sha}/check-runs?check_name={CHECK}&filter=latest&app_id={self._app_id}", "check_runs")
        found = [check for check in found if check["app"]["id"] == self._app_id]
        self._checks[sha] = max(found, key=lambda check: check["id"], default=None)
        return self._checks[sha]

    def _state_of(self, sha):
        check = self._our_check(sha)
        return check["external_id"] if check else None

    def _commits(self):
        """From the last commit known to be healthy up to the tip, oldest first."""
        found = []
        for commit in self._repository.main_commits():
            commit["state"] = self._state_of(commit["sha"])
            found.append(commit)
            if commit["state"] == "healthy":
                return found[::-1]
        # No healthy commit yet. Start at the oldest commit that was looked at before, or at the tip.
        known = [index for index, commit in enumerate(found) if commit["state"]]
        return found[:(max(known) if known else 0) + 1][::-1]

    def _attempts(self, commit):
        """The commit's ci run as (finished, checks)."""
        runs = self._actions.get_all(
            f"/actions/workflows/ci.yml/runs?branch=main&event=push&head_sha={commit['sha']}", "workflow_runs")
        if not runs:
            # Usually ci just hasn't started. A commit message can also have skipped it.
            return self._now() - commit["time"] > NO_RUN_AFTER, []
        run = max(runs, key=lambda run: run["id"])
        self._runs[commit["sha"]] = run
        checks = {}
        for attempt in range(1, run["run_attempt"] + 1):
            for job in self._actions.get_all(f"/actions/runs/{run['id']}/attempts/{attempt}/jobs", "jobs"):
                checks.setdefault(job["name"], []).append({
                    "status": job["status"],
                    "conclusion": job["conclusion"],
                    "steps": [{"name": step["name"], "conclusion": step["conclusion"]} for step in job.get("steps") or []],
                })
        return run["status"] == "completed", [{"name": name, "attempts": checks[name]} for name in checks]

    def collect(self):
        self._repository.refresh()
        commits = []
        for commit in self._commits():
            finished, checks = (True, []) if commit["state"] in FINAL else self._attempts(commit)
            known = commit["state"] if commit["state"] in FINAL else None
            commits.append({"sha": commit["sha"], "tree": commit["tree"], "state": known, "finished": finished, "checks": checks})
        tip = commits[-1]["sha"]
        self._heads = {}
        pull_requests = []
        for pull in self._actions.get_all("/pulls?state=open&base=main"):
            sha = pull["head"]["sha"]
            self._heads[pull["number"]] = sha
            pull_requests.append({
                "number": pull["number"],
                "tree": self._repository.tree(sha),
                "contains_main": self._repository.contains(sha, tip),
            })
        return {"commits": commits, "pull_requests": pull_requests}

    # --- acting ----------------------------------------------------------------------------------------

    def _set_check(self, sha, state, conclusion, title, summary):
        """conclusion None: the check stays yellow."""
        wanted = {
            "name": CHECK,
            "external_id": state,
            "status": "completed" if conclusion else "in_progress",
            "output": {"title": title, "summary": summary},
        }
        if conclusion:
            wanted["conclusion"] = conclusion
        current = self._checks.get(sha) or self._our_check(sha)
        if current and current["external_id"] == state and current["output"]["title"] == title \
                and current["output"]["summary"] == summary:
            return
        # A completed check can't go back to yellow, so that needs a new one. GitHub uses the newest.
        if current and current["status"] != "completed":
            self._checks[sha] = self._bot.call("PATCH", f"/check-runs/{current['id']}", wanted)
        else:
            self._checks[sha] = self._bot.call("POST", "/check-runs", {**wanted, "head_sha": sha})

    def _report_commits(self, decision):
        shown = {
            "healthy": ("success", "main is healthy"),
            "outside": ("neutral", "Merges are allowed, releases are blocked"),
            "broken": ("failure", "main is broken"),
            "no-verdict": (None, "No verdict: a check could not run"),
            "checking": (None, "main is being checked"),
        }
        for commit in decision["commits"]:
            conclusion, title = shown[commit["state"]]
            self._set_check(commit["sha"], commit["state"], conclusion, title, "\n".join(commit["reasons"]) or title)

    def _report_pull_requests(self, decision):
        shown = {
            "pass": ("success", "This can be merged"),
            "wait": (None, "Waiting for main"),
            "fail": ("failure", "main is broken"),
        }
        for pull in decision["pull_requests"]:
            conclusion, title = shown[pull["gate"]]
            self._set_check(self._heads[pull["number"]], pull["gate"], conclusion, title, pull["reason"])

    def _run_again(self, decision):
        """Returns whether anything runs again."""
        started = False
        for commit in decision["commits"]:
            if commit["run_again"]:
                run = self._runs[commit["sha"]]
                started = True
                # GitHub can show the old attempt for a moment longer. Asking twice would be refused.
                if (run["id"], run["run_attempt"]) in self._asked:
                    continue
                self._asked.add((run["id"], run["run_attempt"]))
                print(f"Running again for {commit['sha'][:7]}: {', '.join(commit['run_again'])}")
                self._actions.call("POST", f"/actions/runs/{run['id']}/rerun-failed-jobs")
        return started

    def _pull_request_of(self, sha):
        pulls = self._actions.call("GET", f"/commits/{sha}/pulls")
        return next((pull["number"] for pull in pulls if pull["merge_commit_sha"] == sha), None)

    def _issue_text(self, decision):
        """The title and body of the issue that main needs now, or None."""
        state = decision["main"]["state"]
        if state in ("healthy", "checking"):
            return None
        sha = decision["main"]["culprit"] if state == "broken" else decision["commits"][-1]["sha"]
        commit = next(commit for commit in decision["commits"] if commit["sha"] == sha)
        run = self._runs.get(sha)
        found = "\n".join(f"- {reason}" for reason in commit["reasons"]) or "- See the check on the commit"
        link = f"\n\n[Log of the checks]({run['html_url']})" if run else ""
        if state == "broken":
            number = self._pull_request_of(sha)
            what = f"#{number}" if number else f"commit {sha}"
            title = f"main is broken by {what}"
            step = (f"Open {what} and press **Revert**. Then approve and merge the pull request that this creates."
                    if number else f"Revert {what} with a pull request, then approve and merge it.")
            effect = "Merges and releases are blocked until then. Production keeps the version it has."
        elif state == "outside":
            title = "A check on main fails for an outside reason"
            step = "Look at the result, and open an issue or a pull request for the fix. No commit is to blame, so don't revert."
            effect = "Releases are blocked until the check passes. Merges are not."
        else:
            title = "main has no verdict"
            step = "A check could not run, also after several tries. Open the log, and run the failed jobs again when the cause is gone."
            effect = "Merges and releases wait until then."
        return title, f"{MARKER}\n{step}\n\n{effect}\n\nCommit {sha}:\n{found}{link}\n"

    def _report_issue(self, decision):
        if decision["main"]["state"] == "checking":
            return
        ours = [issue for issue in self._bot.get_all("/issues?state=open")
                if "pull_request" not in issue and MARKER in (issue["body"] or "")
                and (issue.get("performed_via_github_app") or {}).get("id") == self._app_id]
        text = self._issue_text(decision)
        kept = False
        for issue in ours:
            if text and issue["title"] == text[0] and not kept:
                kept = True
                if issue["body"].strip() != text[1].strip():
                    self._bot.call("PATCH", f"/issues/{issue['number']}", {"body": text[1]})
            else:
                self._bot.call("PATCH", f"/issues/{issue['number']}", {"state": "closed", "state_reason": "completed"})
        if text and not kept:
            self._bot.call("POST", "/issues", {"title": text[0], "body": text[1], "assignees": [self._developer]})

    def step(self, decide=decide, dry_run=False):
        """Reads, decides and acts once. Returns the decision, and whether checks were started again."""
        state = self.collect()
        decision = decide(state)
        for commit in decision["commits"]:
            print(f"{commit['sha'][:7]} {commit['state']}: {'; '.join(commit['reasons'])}")
        if dry_run:
            print(json.dumps(state, indent=1))
            return decision, False
        # The checks first: they block merges. Running again comes last, so that a refusal hides nothing.
        self._report_commits(decision)
        self._report_pull_requests(decision)
        self._report_issue(decision)
        return decision, self._run_again(decision)


def main():
    environment = os.environ
    repository = environment["GITHUB_REPOSITORY"]
    trunk = Trunk(
        actions=GitHub(repository, environment["ACTIONS_TOKEN"]),
        bot=GitHub(repository, environment["BOT_TOKEN"]),
        repository=Repository(),
        app_id=int(environment["BOT_APP_ID"]),
        developer=environment["GITHUB_REPOSITORY_OWNER"],
    )
    dry_run = "--dry-run" in sys.argv[1:]
    _, started = trunk.step(dry_run=dry_run)
    # GitHub doesn't promise to start this workflow after a check that it ran again itself. So wait for it here.
    deadline = time.monotonic() + WAIT_FOR_RERUN
    waiting = started
    while waiting:
        if time.monotonic() > deadline:
            sys.exit("::error::The checks that were run again did not finish in time")
        time.sleep(POLL)
        decision, started = trunk.step()
        waiting = started or decision["main"]["state"] == "checking"


if __name__ == "__main__":
    main()
