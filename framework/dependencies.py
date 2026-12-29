"""Finds dependencies with known vulnerabilities, and base images with a newer version.

    python3 -I framework/dependencies.py collect <folder> <found.json>
    python3 -I framework/dependencies.py judge <found.json> [--before <found.json>]
    python3 -I framework/dependencies.py report <found.json>

collect runs the audits that come with npm and .NET. It fails when an audit has no answer: that is never a pass.
judge fails when there are findings. With --before, only findings that are not in that file count.
report keeps one open issue on GitHub while there is a finding or a newer base image. It needs GITHUB_TOKEN.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trunk import GitHub  # noqa: E402

MARKER = "<!-- dependencies -->"
AUTHOR = "github-actions[bot]"
TITLE = "Dependencies need attention"
DOCKERFILES = ("src/Playcalling.Api/Dockerfile", "web/Dockerfile")
MANIFESTS = ", ".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))


class NoAnswer(Exception):
    """An audit could not run, so nothing is known."""


def finding(ecosystem, package, severity, advisory):
    return {"ecosystem": ecosystem, "package": package, "severity": severity.lower(), "advisory": advisory}


def unique(findings):
    by_key = {key(each): each for each in findings}
    return [by_key[each] for each in sorted(by_key)]


def key(each):
    """Two findings with the same key are the same problem. The severity can change later."""
    return each["ecosystem"], each["package"], each["advisory"]


# Collecting


def npm_findings(output):
    """Reads the output of "npm audit --json". Its exit code can't tell a finding from an error, but its content can."""
    try:
        audit = json.loads(output)
    except ValueError:
        raise NoAnswer("npm audit gave no JSON") from None
    if not isinstance(audit, dict) or audit.get("auditReportVersion") != 2 or "error" in audit \
            or "vulnerabilities" not in audit:
        raise NoAnswer(f"npm audit failed: {str(output)[:500]}")
    # An entry in "via" is an advisory, or only the name of another package in this list.
    return [finding("npm", via["dependency"], via["severity"], via["url"])
            for package in audit["vulnerabilities"].values()
            for via in package["via"] if isinstance(via, dict)]


def nuget_findings(output):
    """Reads the output of "dotnet list package --vulnerable --include-transitive --format json"."""
    try:
        audit = json.loads(output)
    except ValueError:
        raise NoAnswer(f"dotnet list package gave no JSON: {output[:500]}") from None
    problems = [each for each in audit.get("problems", []) if each.get("level") != "warning"]
    if audit.get("version") != 1 or problems or not audit.get("projects"):
        raise NoAnswer(f"dotnet list package failed: {output[:500]}")
    return [finding("NuGet", package["id"], vulnerability["severity"], vulnerability["advisoryurl"])
            for project in audit["projects"]
            for framework in project.get("frameworks", [])
            for kind in ("topLevelPackages", "transitivePackages")
            for package in framework.get(kind, [])
            for vulnerability in package.get("vulnerabilities", [])]


def run(command, folder=None):
    try:
        return subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise NoAnswer(f"{command[0]} could not run: {error}") from None


def collect(folder):
    """The current folder decides which .NET SDK runs, so that a changed global.json doesn't need two of them."""
    solution = str(folder / "Playcalling.slnx")
    # Without the first option, one finding would stop the restore. Without --no-restore, the list would restore again.
    restore = run(["dotnet", "restore", solution, "-p:NuGetAudit=false"])
    if restore.returncode != 0:
        raise NoAnswer(f"dotnet restore failed: {restore.stdout[-1000:]}")
    nuget = run(["dotnet", "list", solution, "package", "--vulnerable", "--include-transitive", "--no-restore",
                 "--format", "json"])
    if nuget.returncode != 0:
        raise NoAnswer(f"dotnet list package failed: {(nuget.stdout + nuget.stderr)[:500]}")
    npm = run(["npm", "audit", "--json", "--package-lock-only"], folder / "web")
    return unique(nuget_findings(nuget.stdout) + npm_findings(npm.stdout))


# Base images


def base_image(dockerfile):
    """Returns (registry, repository, tag, digest). The comment above FROM has the tag that the digest came from."""
    match = re.search(r"^# ([\w.-]+)/([\w./-]+):([\w.-]+)\nFROM \1/\2@(sha256:[0-9a-f]{64})$", dockerfile, re.MULTILINE)
    if not match:
        raise NoAnswer("a Dockerfile has no comment with the image's tag right above FROM")
    return match.groups()


def digest_of(registry, repository, tag):
    """The digest that the tag has now. Both registries answer without a login."""
    request = urllib.request.Request(f"https://{registry}/v2/{repository}/manifests/{tag}", method="HEAD",
                                     headers={"Accept": MANIFESTS})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                digest = response.headers.get("Docker-Content-Digest")
            if digest:
                return digest
            problem = "no digest in the answer"
        except (urllib.error.URLError, TimeoutError) as error:
            problem = error
        time.sleep(2 ** attempt)
    raise NoAnswer(f"{registry} did not say what {repository}:{tag} is: {problem}")


def newer_images(folder, digest_of=digest_of):
    newer = []
    for path in DOCKERFILES:
        registry, repository, tag, digest = base_image((folder / path).read_text(encoding="utf-8"))
        now = digest_of(registry, repository, tag)
        if now != digest:
            newer.append({"file": path, "image": f"{registry}/{repository}:{tag}", "digest": now})
    return newer


# Telling


def table(findings):
    rows = [f"| {each['ecosystem']} | `{each['package']}` | {each['severity']} | {each['advisory']} |" for each in findings]
    return "\n".join(["| From | Package | Severity | Advisory |", "|---|---|---|---|", *rows])


def judge(found, before=None):
    """Returns the findings that count."""
    known = {key(each) for each in before or []}
    return [each for each in found if key(each) not in known]


def issue_body(findings, images):
    parts = [MARKER]
    if findings:
        parts.append("## Known vulnerabilities\n\nThe versions on `main` have these. Update each package, or the package "
                     f"that brings it in.\n\n{table(findings)}")
    if images:
        rows = "\n".join(f"| `{each['file']}` | `{each['image']}` | `{each['digest']}` |" for each in images)
        parts.append("## Newer base images\n\nThe tag now points to another version, usually with security fixes. Put the "
                     f"new digest in the file.\n\n| File | Image | New digest |\n|---|---|---|\n{rows}")
    parts.append("The weekly scan updates this issue, and closes it when nothing is left.")
    return "\n\n".join(parts) + "\n"


def report(github, findings, images, developer):
    ours = [issue for issue in github.get_all("/issues?state=open")
            if "pull_request" not in issue and issue["user"]["login"] == AUTHOR and MARKER in (issue["body"] or "")]
    if not findings and not images:
        for issue in ours:
            github.call("PATCH", f"/issues/{issue['number']}", {"state": "closed", "state_reason": "completed"})
        return
    body = issue_body(findings, images)
    if not ours:
        github.call("POST", "/issues", {"title": TITLE, "body": body, "assignees": [developer]})
    elif ours[0]["body"].strip() != body.strip():
        github.call("PATCH", f"/issues/{ours[0]['number']}", {"body": body})


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("collect")
    command.add_argument("folder", type=Path)
    command.add_argument("out", type=Path)
    command = commands.add_parser("judge")
    command.add_argument("found", type=Path)
    command.add_argument("--before", type=Path)
    command = commands.add_parser("report")
    command.add_argument("found", type=Path)
    options = parser.parse_args()

    try:
        if options.command == "collect":
            findings = collect(options.folder.resolve())
            options.out.write_text(json.dumps(findings, indent=2), encoding="utf-8")
            print(f"{len(findings)} known vulnerabilities in {options.folder}")
            return 0

        found = json.loads(options.found.read_text(encoding="utf-8"))
        if options.command == "report":
            github = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])
            images = newer_images(Path.cwd())
            report(github, found, images, os.environ["GITHUB_REPOSITORY_OWNER"])
            print(f"{len(found)} known vulnerabilities, {len(images)} newer base images")
            return 0
    except NoAnswer as error:
        print(f"::error::{' '.join(str(error).split())}")
        return 2

    before = json.loads(options.before.read_text(encoding="utf-8")) if options.before else None
    counted = judge(found, before)
    if not counted:
        print("No known vulnerabilities" if before is None else "No new known vulnerabilities")
        return 0
    print(table(counted))
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(table(counted) + "\n")
    print(f"::error::{len(counted)} known vulnerabilities" + ("" if before is None else " that this change adds"))
    return 1


if __name__ == "__main__":
    sys.exit(main())
