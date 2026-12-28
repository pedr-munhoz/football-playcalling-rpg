#!/usr/bin/env bash
# Tests scripts/setup-hooks.sh and .githooks/pre-commit in temporary clones, which are removed at the end.
# Needs Linux x64 and network access: the setup script downloads Gitleaks.
# Exits non-zero if any case fails.

set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# Keep the caller's git settings (such as core.hooksPath or commit signing) out of the clones.
# shellcheck disable=SC2046
unset $(git rev-parse --local-env-vars)
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=test GIT_AUTHOR_EMAIL=test@example.invalid
export GIT_COMMITTER_NAME=test GIT_COMMITTER_EMAIL=test@example.invalid

fail() {
  echo "FAILED: $1"
  exit 1
}

# Clones the repository, with the current versions of both scripts, and enters the clone.
enter_clone() {
  git clone -q "$root" "$work/$1"
  cd "$work/$1"
  mkdir -p .githooks scripts
  cp "$root/.githooks/pre-commit" .githooks/pre-commit
  cp "$root/scripts/setup-hooks.sh" scripts/setup-hooks.sh
  git add .githooks/pre-commit scripts/setup-hooks.sh
  git commit -q --allow-empty -m base
}

# Created at run time, so the repository never contains a token.
make_token() {
  local random
  random="$(head -c 4096 /dev/urandom | LC_ALL=C tr -dc 'A-Za-z0-9')"
  token="ghp_${random:0:36}"
}

# expect_setup_stops <message>: the setup script fails with this message.
expect_setup_stops() {
  local output
  if output="$(scripts/setup-hooks.sh 2>&1)"; then fail "the setup succeeded"; fi
  echo "$output"
  [[ "$output" == *"$1"* ]] || fail "the setup did not say: $1"
}

expect_nothing_installed() {
  [[ ! -e .git/gitleaks ]] || fail "Gitleaks was installed"
  [[ -z "$(find .git -maxdepth 1 -name 'setup-hooks.*')" ]] || fail "temporary files were left behind"
}

expect_installed() {
  [[ -x .git/gitleaks/gitleaks ]] || fail "Gitleaks is not installed"
  [[ -x .git/hooks/pre-commit ]] || fail "the hook is not executable"
  cmp .githooks/pre-commit .git/hooks/pre-commit || fail "the installed hook is not the current one"
}

expect_commit_passes() {
  local before
  before="$(git rev-parse HEAD)"
  git commit -m test "$@" || fail "the commit was refused"
  [[ "$(git rev-parse HEAD)" != "$before" ]] || fail "no commit was made"
}

# expect_commit_refused <message> [git commit arguments]: refused with this message, without the token.
expect_commit_refused() {
  local message="$1" before output
  shift
  before="$(git rev-parse HEAD)"
  if output="$(git commit -m test "$@" 2>&1)"; then fail "the commit was not refused"; fi
  [[ "$(git rev-parse HEAD)" == "$before" ]] || fail "a commit was made"
  if [[ -n "${token:-}" && "$output" == *"${token#ghp_}"* ]]; then fail "the token was printed"; fi
  echo "$output"
  [[ "$output" == *"$message"* ]] || fail "the output did not say: $message"
}

test_setup_installs_and_can_run_again() {
  enter_clone "$1"
  scripts/setup-hooks.sh
  expect_installed
  scripts/setup-hooks.sh
  expect_installed
}

test_setup_updates_its_own_hook() {
  enter_clone "$1"
  cp .githooks/pre-commit .git/hooks/pre-commit
  echo "# an older version" >> .git/hooks/pre-commit
  (cd / && "$work/$1/scripts/setup-hooks.sh")
  expect_installed
}

test_wrong_checksum_installs_nothing() {
  enter_clone "$1"
  sed -i "s/^sha256=.*/sha256=$(printf '0%.0s' {1..64})/" scripts/setup-hooks.sh
  expect_setup_stops "wrong checksum"
  expect_nothing_installed
  [[ ! -e .git/hooks/pre-commit ]] || fail "the hook was installed"
}

test_different_hook_is_left_alone() {
  enter_clone "$1"
  printf '#!/bin/sh\necho mine\n' > .git/hooks/pre-commit
  cp .git/hooks/pre-commit "$work/$1.hook"
  expect_setup_stops "a different pre-commit hook"
  expect_nothing_installed
  cmp "$work/$1.hook" .git/hooks/pre-commit || fail "the existing hook was changed"
}

test_hooks_path_stops_the_setup() {
  enter_clone "$1"
  git config core.hooksPath elsewhere
  expect_setup_stops "core.hooksPath is set"
  expect_nothing_installed
  [[ ! -e .git/hooks/pre-commit ]] || fail "the hook was installed"
}

test_normal_commit_passes() {
  enter_clone "$1"
  scripts/setup-hooks.sh
  echo hello > normal.txt
  git add normal.txt
  expect_commit_passes
}

test_staged_token_is_refused() {
  enter_clone "$1"
  scripts/setup-hooks.sh
  make_token
  echo "token = \"$token\"" > leak.txt
  git add leak.txt
  expect_commit_refused "leaks found: 1"
  mkdir subdirectory
  cd subdirectory
  expect_commit_refused "leaks found: 1"
}

test_token_is_refused_with_commit_all() {
  enter_clone "$1"
  scripts/setup-hooks.sh
  make_token
  echo "token = \"$token\"" >> README.md
  expect_commit_refused "leaks found: 1" --all
}

test_linked_worktree() {
  enter_clone "$1"
  scripts/setup-hooks.sh
  git worktree add -q -b linked "$work/$1.linked"
  cd "$work/$1.linked"
  scripts/setup-hooks.sh
  echo hello > normal.txt
  git add normal.txt
  expect_commit_passes
  make_token
  echo "token = \"$token\"" > leak.txt
  git add leak.txt
  expect_commit_refused "leaks found: 1"
}

test_missing_gitleaks_refuses_the_commit() {
  enter_clone "$1"
  scripts/setup-hooks.sh
  rm .git/gitleaks/gitleaks
  echo hello > normal.txt
  git add normal.txt
  expect_commit_refused "Run scripts/setup-hooks.sh"
}

# Each case runs in its own clone and process, all at the same time.
mapfile -t cases < <(compgen -A function test_)
pids=()
for case in "${cases[@]}"; do
  (trap - EXIT; "$case" "$case") > "$work/$case.log" 2>&1 &
  pids+=("$!")
done

failed=0
for i in "${!cases[@]}"; do
  if wait "${pids[$i]}"; then
    echo "ok    ${cases[$i]}"
  else
    echo "FAIL  ${cases[$i]}"
    sed 's/^/      /' "$work/${cases[$i]}.log"
    failed=$((failed + 1))
  fi
done

echo "$((${#cases[@]} - failed)) of ${#cases[@]} cases passed"
[[ "$failed" -eq 0 ]]
