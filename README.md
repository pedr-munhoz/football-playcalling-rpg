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

## Acceptance tests

The tests in `tests/Playcalling.Specs` open the built frontend in Chrome. Before `dotnet test`, install Google Chrome, and run `npm ci` and `npm run build` in `web/`. Build again after each frontend change.

`PLAYCALLING_CHROME_NO_SANDBOX=1` turns Chrome's own sandbox off. It is only for the agent's sandbox, where Chrome can't start its own; don't set it anywhere else.

## Dependency overrides

`web/package.json` has two `overrides`, because the versions that Nuxt 4.7.1 brings in have known vulnerabilities:
- `tar`, under `@mapbox/node-pre-gyp`: it makes `node-pre-gyp install` fail with `dest.on is not a function`. Remove it when `node-pre-gyp` asks for `tar` 8.0.2 or later, or is no longer installed.
- `minimatch`, under `readdir-glob`: remove it when `readdir-glob` asks for `minimatch` 11.0.8 or later, or is no longer installed.
