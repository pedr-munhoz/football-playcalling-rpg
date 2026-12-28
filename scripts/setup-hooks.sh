#!/usr/bin/env bash
# Installs the pre-commit secret scan in this clone. Run it once per clone; running it again is safe.
# Everything goes inside the clone's git directory, so nothing is tracked or installed system-wide.
#
# The hook is copied. Don't point core.hooksPath at .githooks instead: checking out a branch would then
# be enough to run that branch's version of the hook.

set -euo pipefail

# Keep both values the same as in .github/workflows/ci.yml.
version=8.30.1
sha256=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb

fail() {
  echo "setup-hooks: $1" >&2
  exit 1
}

cd "$(dirname "${BASH_SOURCE[0]}")/.."

source_hook=.githooks/pre-commit
marker="# Playcalling pre-commit hook, installed by scripts/setup-hooks.sh."
git_dir="$(git rev-parse --git-common-dir)"
hook="$git_dir/hooks/pre-commit"

# With core.hooksPath set, git would ignore the hook installed here.
if hooks_path="$(git config --get core.hooksPath)"; then
  fail "core.hooksPath is set to '$hooks_path', so git would not run this hook. Nothing was installed."
fi

if [[ -e "$hook" || -L "$hook" ]] && ! grep -qxF -- "$marker" "$hook"; then
  fail "a different pre-commit hook is already at $hook. It was left alone, and nothing was installed."
fi

# Inside the git directory, so the moves below stay on one filesystem and replace files in one step.
tmp="$(mktemp -d "$git_dir/setup-hooks.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT

curl -fsSL --retry 3 -o "$tmp/gitleaks.tar.gz" \
  "https://github.com/gitleaks/gitleaks/releases/download/v$version/gitleaks_${version}_linux_x64.tar.gz"
echo "$sha256  $tmp/gitleaks.tar.gz" | sha256sum --check --quiet \
  || fail "the Gitleaks download has the wrong checksum. Nothing was installed."
tar -xzf "$tmp/gitleaks.tar.gz" -C "$tmp" gitleaks
cp "$source_hook" "$tmp/pre-commit"
chmod 755 "$tmp/gitleaks" "$tmp/pre-commit"

mkdir -p "$git_dir/gitleaks" "$git_dir/hooks"
mv -f "$tmp/gitleaks" "$git_dir/gitleaks/gitleaks"
mv -f "$tmp/pre-commit" "$hook"

echo "setup-hooks: installed Gitleaks $version and the pre-commit hook."
