# Football Playcalling RPG

A play caller practices calling plays through drives, against a countdown. The first version is 5v5 flag football, offense only.

**Status:** an empty backend and frontend that build and test; no features yet. The commands are in `CLAUDE.md`.

- Work is tracked as issues labelled `story`. Each story has an example map in `maps/`.
- Every merge to `main` needs the `ai-review`, `developer-approval` and `review-calibration` checks, from the [framework kit](https://github.com/pedr-munhoz/framework-kit).
- Real team playbooks and game plans don't belong in this repository.

## Setup

Run this once per clone, on Linux x64:

```bash
scripts/setup-hooks.sh
```

It installs a pre-commit hook that refuses a commit when Gitleaks finds a secret in the staged changes. Run it again to update the hook after `.githooks/pre-commit` or the Gitleaks version changes.
