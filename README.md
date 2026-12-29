# Football Playcalling RPG

A play caller practices calling plays through drives, against a countdown. The first version is 5v5 flag football, offense only.

**Status:** the page shows the backend's version, and the Nuxt server can send failure records to Grafana Cloud. Nothing is deployed, and there is no play calling yet. The commands are in `CLAUDE.md`.

- Work is tracked as issues labelled `story`. Each story has an example map in `maps/`.
- Every merge to `main` needs nine checks: `ai-review`, `developer-approval` and `review-calibration` from the [framework kit](https://github.com/pedr-munhoz/framework-kit), and `backend`, `frontend`, `images`, `scripts`, `secrets` and `specs` from this repository's CI.
- Real team playbooks and game plans don't belong in this repository.

## Setup

Run this once per clone, on Linux x64:

```bash
scripts/setup-hooks.sh
```

It installs a pre-commit hook that refuses a commit when Gitleaks finds a secret in the staged changes. Run it again to update the hook after `.githooks/pre-commit` or the Gitleaks version changes.

## Environment variables

| Variable | Read by | Value |
|---|---|---|
| `Playcalling__Version` | Backend | The backend's version |
| `NUXT_BACKEND_URL` | Nuxt server | The backend's address |
| `NUXT_FRONTEND_VERSION` | Nuxt server | The frontend's version |
| `NUXT_GRAFANA_LOGS_URL` | Nuxt server | The full address that receives failure records: Grafana Cloud's OTLP endpoint followed by `/v1/logs` |
| `NUXT_GRAFANA_INSTANCE_ID` | Nuxt server | The instance ID on Grafana Cloud's OpenTelemetry page |
| `NUXT_GRAFANA_TOKEN` | Nuxt server | A Grafana Cloud access policy token with the `logs:write` scope. A secret: never commit it |

Without `NUXT_GRAFANA_LOGS_URL`, or when sending fails, the Nuxt server writes failure records to its own log.

## Health addresses

A hosting service can ask each app how it is. The addresses answer 200 for yes; no answer, or any other status, means no.

| App | Address | 200 means | Otherwise |
|---|---|---|---|
| Backend | `/health/live` | The backend runs. It checks nothing else | Restart it |
| Backend | `/health/ready` | The backend can take requests. It has no checks of its own yet; the database will be the first | Send it no requests, but don't restart it |
| Nuxt server | `/health/live` | The Nuxt server runs | Restart it |
| Nuxt server | `/health/ready` | The Nuxt server can take requests. It says nothing about the backend: without the backend, the page must still show "System unavailable" | Send it no requests, but don't restart it |

## Container images

Each app has an image that only holds its finished build. Building the images needs Docker:

```bash
dotnet publish src/Playcalling.Api -c Release -o out/backend
(cd web && npm ci && npm run build)
scripts/build-images.sh 0.0.0
```

This makes `playcalling-api:0.0.0` and `playcalling-web:0.0.0`. The argument is the version that the apps report. Both images listen on port 8080.

`scripts/tests/images.test.sh 0.0.0` starts both images and tests them together.

## Acceptance tests

The tests in `tests/Playcalling.Specs` open the built frontend in Chrome. Before `dotnet test`, install Google Chrome, and run `npm ci` and `npm run build` in `web/`. Build again after each frontend change.

`PLAYCALLING_CHROME_NO_SANDBOX=1` turns Chrome's own sandbox off. It is only for the agent's sandbox, where Chrome can't start its own; don't set it anywhere else.

## Health of `main`

After every merge, `framework-bot` sets a check called `trunk-health` on `main` and on open pull requests. It only reports: it doesn't block merges yet.

| On `main` | Meaning |
|---|---|
| Yellow | The checks are running, or one of them could not run |
| Green | `main` is healthy |
| Grey | A check fails for a reason outside the commit |
| Red | A commit broke `main` |

When `main` is red or grey, or stays yellow because a check could not run, the bot opens an issue that says what to do. It closes the issue when `main` is healthy again.

- `.github/workflows/trunk.yml` runs it: after CI, when `main` moves, and once an hour.
- `framework/trunk.py` reads from and writes to GitHub, and `framework/trunk_health.py` decides.
- `policy/checks.toml` says which failures count as broken by the commit. Change it together with the jobs in `ci.yml`.

The programs need Python 3.12 or later, and nothing else. Run their tests with:

```bash
python3 -m unittest discover -s framework/tests
```

## Dependency overrides

`web/package.json` has two `overrides`, because the versions that Nuxt 4.7.1 brings in have known vulnerabilities:
- `tar`, under `@mapbox/node-pre-gyp`: it makes `node-pre-gyp install` fail with `dest.on is not a function`. Remove it when `node-pre-gyp` asks for `tar` 8.0.2 or later, or is no longer installed.
- `minimatch`, under `readdir-glob`: remove it when `readdir-glob` asks for `minimatch` 11.0.8 or later, or is no longer installed.
