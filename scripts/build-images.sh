#!/usr/bin/env bash
# Builds the container images playcalling-api:<version> and playcalling-web:<version> from finished builds.
# Usage: scripts/build-images.sh <version>. Needs Docker.

set -euo pipefail

fail() {
  echo "build-images: $1" >&2
  exit 1
}

[[ $# -eq 1 && -n "$1" ]] || fail "usage: scripts/build-images.sh <version>"
version="$1"

cd "$(dirname "${BASH_SOURCE[0]}")/.."

[[ -f out/backend/Playcalling.Api.dll ]] \
  || fail "out/backend has no published backend. Create it with: dotnet publish src/Playcalling.Api -c Release -o out/backend"
[[ -f web/.output/server/index.mjs ]] \
  || fail "web/.output has no built frontend. Create it with: (cd web && npm ci && npm run build)"

revision="$(git rev-parse HEAD)"

# build_image <name> <Dockerfile> <finished build>
build_image() {
  docker build --file "$2" --tag "$1:$version" \
    --build-arg "VERSION=$version" --build-arg "REVISION=$revision" "$3"
}

build_image playcalling-api src/Playcalling.Api/Dockerfile out/backend
build_image playcalling-web web/Dockerfile web/.output

echo "build-images: built playcalling-api:$version and playcalling-web:$version."
